"""Condense streaming transform wrappers for Charger Truth.

Thin wrappers that call pure Python core logic in src/ct/core and nothing else.
Implements Fallback Ladder Rung (c) (multiplexed ct.events) and Rung (a) (dual-topic).
Handles event-time lateness up to config.late_event_tolerance_sec (~60s) without crashing.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional, Set

from ct.config import Config
from ct.core.belief import HMMBeliefEstimator
from ct.core.pooling import GroupPooler
from ct.core.router import ExpectedTimeRouter
from ct.core.scan import KulldorffClusterScanner
from ct.core.tickets import TicketManager
from ct.schemas import (
    ChargerStatusEvent,
    ClusterAlertEvent,
    ConnectorBeliefEvent,
    OpsTicketEvent,
    RouteDecisionEvent,
    StreamEventEnvelope,
    VehicleRequestEvent,
    VehicleSessionEvent,
)

logger = logging.getLogger(__name__)


class BeliefTransformWrapper:
    """Thin streaming wrapper around HMMBeliefEstimator + GroupPooler.

    Accepts ChargerStatusEvent, VehicleSessionEvent, or StreamEventEnvelope (Rung c).
    Enforces ~60s late-event tolerance relative to max observed event_ts watermark.
    """

    def __init__(
        self,
        config: Config,
        connectors_meta: Optional[Dict[str, Any]] = None,
    ):
        self.config = config
        self.pooler = GroupPooler(config)
        self.estimator = HMMBeliefEstimator(
            config,
            connectors_meta=connectors_meta or {},
            pooler=self.pooler,
        )
        self.watermark_ts: int = 0
        self.late_tolerance_ms: int = int(config.late_event_tolerance_sec * 1000)
        self.dropped_late_count: int = 0

    def _deserialize(self, raw_json: str) -> Any:
        data = json.loads(raw_json)
        if "kind" in data and "payload" in data:
            env = StreamEventEnvelope.model_validate(data)
            payload = env.payload
            if env.kind == "charger_status":
                ev = ChargerStatusEvent.model_validate(payload)
            elif env.kind == "vehicle_session":
                ev = VehicleSessionEvent.model_validate(payload)
            else:
                raise ValueError(f"Unknown envelope kind: {env.kind}")
            # Propagate ingest_ts from envelope if missing on inner payload
            if ev.ingest_ts is None and env.ingest_ts is not None:
                ev = ev.model_copy(update={"ingest_ts": env.ingest_ts})
            return ev
        elif "reported_status" in data:
            return ChargerStatusEvent.model_validate(data)
        elif "session_id" in data and "outcome" in data:
            return VehicleSessionEvent.model_validate(data)
        else:
            raise ValueError("Unrecognized telemetry JSON for belief transform")

    def process_event(self, event: Any) -> Optional[ConnectorBeliefEvent]:
        """Update belief from typed event, enforce lateness watermark, stamp emit_ts."""
        if event.event_ts > self.watermark_ts:
            self.watermark_ts = event.event_ts
        elif event.event_ts < (self.watermark_ts - self.late_tolerance_ms):
            self.dropped_late_count += 1
            logger.warning(
                "Dropping late event for connector %s: event_ts=%d < watermark(%d) - tolerance(%d)",
                getattr(event, "connector_id", "unknown"),
                event.event_ts,
                self.watermark_ts,
                self.late_tolerance_ms,
            )
            return None

        self.estimator.update(event)
        belief = self.estimator.to_belief_event(event.connector_id, event.event_ts)

        now_ms = int(time.time() * 1000)
        return belief.model_copy(
            update={
                "ingest_ts": getattr(event, "ingest_ts", None),
                "emit_ts": now_ms,
            }
        )

    def process_raw(self, raw_json: str) -> Optional[ConnectorBeliefEvent]:
        """Parse JSON string and run belief transform."""
        try:
            event = self._deserialize(raw_json)
            return self.process_event(event)
        except Exception as exc:
            logger.error("Failed to process raw belief event: %s", exc)
            return None


class ScanTransformWrapper:
    """Thin streaming wrapper around KulldorffClusterScanner."""

    def __init__(
        self,
        config: Config,
        connectors_meta: Optional[Dict[str, Any]] = None,
    ):
        self.config = config
        self.scanner = KulldorffClusterScanner(config, connectors_meta=connectors_meta or {})
        self.last_eval_min: int = -1
        self.watermark_ts: int = 0
        self.late_tolerance_ms: int = int(config.late_event_tolerance_sec * 1000)

    def process_session(self, event: VehicleSessionEvent, force_eval: bool = False) -> List[ClusterAlertEvent]:
        """Record session and evaluate cluster scan at 1-minute boundaries."""
        if event.event_ts > self.watermark_ts:
            self.watermark_ts = event.event_ts
        elif event.event_ts < (self.watermark_ts - self.late_tolerance_ms):
            logger.warning("Dropping late session event in scan transform: %s", event.session_id)
            return []

        self.scanner.record_session(event)
        curr_min = event.event_ts // 60000

        if not force_eval and curr_min <= self.last_eval_min:
            return []

        self.last_eval_min = curr_min
        alerts = self.scanner.evaluate(event.event_ts)
        now_ms = int(time.time() * 1000)

        return [
            a.model_copy(update={"ingest_ts": event.ingest_ts, "emit_ts": now_ms})
            for a in alerts
        ]


class RouteTransformWrapper:
    """Thin streaming wrapper around ExpectedTimeRouter."""

    def __init__(
        self,
        config: Config,
        estimator: HMMBeliefEstimator,
        view: Any,
    ):
        self.config = config
        self.router = ExpectedTimeRouter(config, belief_estimator=estimator)
        self.view = view

    def process_request(
        self,
        request: VehicleRequestEvent,
        active_alert_keys: Optional[Set[str]] = None,
    ) -> RouteDecisionEvent:
        """Compute route decision from request + latest beliefs + active alerts."""
        self.router.active_alert_group_keys = active_alert_keys or set()
        _, decision = self.router.plan_route(request, self.view)
        now_ms = int(time.time() * 1000)
        return decision.model_copy(
            update={
                "ingest_ts": request.ingest_ts,
                "emit_ts": now_ms,
            }
        )


class TicketTransformWrapper:
    """Thin streaming wrapper around TicketManager."""

    def __init__(
        self,
        config: Config,
        connectors_meta: Optional[Dict[str, Any]] = None,
        p_ticket_threshold: float = 0.50,
    ):
        self.config = config
        self.connectors_meta = connectors_meta or {}
        self.manager = TicketManager(config)
        self.p_ticket_threshold = p_ticket_threshold

    def process_belief(
        self,
        belief: ConnectorBeliefEvent,
        demand_rate: float = 4.0,
    ) -> Optional[OpsTicketEvent]:
        """Generate or update connector repair ticket if p_start falls below threshold."""
        if belief.p_start >= self.p_ticket_threshold:
            return None

        meta = self.connectors_meta.get(belief.connector_id)
        site_id = getattr(meta, "site_id", "unknown_site") if meta else "unknown_site"
        symptom = "power" if belief.p_degraded > belief.p_deadend else "timeout"
        if belief.p_offline > max(belief.p_degraded, belief.p_deadend):
            symptom = "offline"

        ticket = self.manager.create_connector_ticket(
            connector_id=belief.connector_id,
            site_id=site_id,
            p_start=belief.p_start,
            local_demand_rate=demand_rate,
            event_ts=belief.event_ts,
            primary_symptom=symptom,
        )
        now_ms = int(time.time() * 1000)
        return ticket.model_copy(
            update={"ingest_ts": belief.ingest_ts, "emit_ts": now_ms}
        )

    def process_alert(self, alert: ClusterAlertEvent) -> OpsTicketEvent:
        """Generate ONE grouped ticket for a cluster alert."""
        ticket = self.manager.create_cluster_ticket(alert)
        now_ms = int(time.time() * 1000)
        return ticket.model_copy(
            update={"ingest_ts": alert.ingest_ts, "emit_ts": now_ms}
        )
