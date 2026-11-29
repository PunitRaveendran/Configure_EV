"""Side-by-side A/B World Runner for live dashboard and WebSocket streaming.

Runs Arm A (ReportedStatusPolicy) and Arm D (BeliefPolicy + Transform Wrappers)
on IDENTICAL seeds, request streams, and fault schedules under Common Random Numbers.
"""
from __future__ import annotations

import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional
import numpy as np

from ct.baselines.reported import ReportedStatusPolicy
from ct.config import Config
from ct.core.router import BeliefPolicy
from ct.eval.metrics import compute_wasted_minutes, compute_wasted_trip_rate
from ct.pipeline.consumers import LatencyTracker
from ct.pipeline.transforms import TicketTransformWrapper
from ct.schemas import (
    ChargerStatusEvent,
    ClusterAlertEvent,
    OpsTicketEvent,
    ReportedStatus,
    RouteDecisionEvent,
    SessionOutcome,
    VehicleRequestEvent,
    VehicleSessionEvent,
)
from ct.sim.engine import SimEngine, build_scenario_schedule
from ct.sim.failures import FirmwareBug, OperatorOutage, SiteOutage


class ABWorldRunner:
    """Runs Arm A and Arm D side-by-side on identical worlds."""

    def __init__(
        self,
        config: Optional[Config] = None,
        scenario: str = "baseline",
        seed: int = 0,
        duration_sec: int = 7200,
        mode: str = "REPLAY (DEV ONLY)",
    ):
        self.config = config or Config()
        self.scenario = scenario
        self.seed = seed
        self.duration_sec = duration_sec
        self.mode = mode
        self.acceleration: float = 10.0
        self.paused: bool = False
        self.current_sim_sec: float = 0.0

        self.latency = LatencyTracker()
        self._init_worlds()

    def _init_worlds(self) -> None:
        self.current_sim_sec = 0.0
        self.engine_a = SimEngine(self.config, seed=self.seed, duration_sec=self.duration_sec)
        self.engine_d = SimEngine(self.config, seed=self.seed, duration_sec=self.duration_sec)

        sched_a = build_scenario_schedule(
            self.scenario,
            self.engine_a.connectors,
            self.engine_a.sites,
            self.engine_a.start_ts,
            seed=self.seed,
            config=self.config,
        )
        sched_d = build_scenario_schedule(
            self.scenario,
            self.engine_d.connectors,
            self.engine_d.sites,
            self.engine_d.start_ts,
            seed=self.seed,
            config=self.config,
        )
        self.engine_a.schedule = sched_a
        self.engine_d.schedule = sched_d

        self.policy_a = ReportedStatusPolicy()
        self.policy_d = BeliefPolicy(self.config)

        self.engine_a.init_stepper()
        self.engine_d.init_stepper()
        self.policy_d._init_components_if_needed(self.engine_d.view)

        # Ingest initial heartbeats into Arm D estimator
        for c_id, st in self.engine_d.view.latest_statuses.items():
            self.policy_d.estimator.update(st)
            self.policy_d._last_processed_status_ts[c_id] = st.event_ts

        self.ticket_wrapper = TicketTransformWrapper(
            self.config, connectors_meta=self.engine_d.view.connectors
        )

        # Per-connector evidence timeline and route decision reasons
        self.evidence_timelines: Dict[str, Deque[Dict[str, Any]]] = {
            c_id: deque(maxlen=15) for c_id in self.engine_d.connectors
        }
        self.latest_reasons: Dict[str, str] = {}
        self.recent_decisions: Deque[RouteDecisionEvent] = deque(maxlen=25)
        self.active_alerts: Dict[str, ClusterAlertEvent] = {}

        # Record initial heartbeats in timeline
        for c_id, st in self.engine_d.view.latest_statuses.items():
            self.evidence_timelines[c_id].append({
                "ts": st.event_ts,
                "kind": "heartbeat",
                "status": st.reported_status.value,
            })

    def reset(
        self,
        scenario: Optional[str] = None,
        seed: Optional[int] = None,
    ) -> None:
        """Reset both Arm A and Arm D worlds cleanly."""
        if scenario is not None:
            self.scenario = scenario
        if seed is not None:
            self.seed = seed
        self.latency = LatencyTracker()
        self._init_worlds()

    def inject_fault(
        self,
        fault_type: str,
        target_id: Optional[str] = None,
        duration_sec: int = 1800,
    ) -> Dict[str, Any]:
        """Inject a correlated fault at current simulation time into BOTH A & D worlds."""
        now_ts = self.engine_a.start_ts + int(self.current_sim_sec * 1000)

        if fault_type == "site_outage":
            site_id = target_id or sorted(self.engine_a.sites.keys())[0]
            fault_a = SiteOutage(start_ts=now_ts, duration_sec=duration_sec, name=f"injected_site_{site_id}", site_id=site_id)
            fault_d = SiteOutage(start_ts=now_ts, duration_sec=duration_sec, name=f"injected_site_{site_id}", site_id=site_id)
            target_label = site_id

        elif fault_type == "operator_outage":
            op_id = target_id or "op_1"
            op_conns = sorted([c_id for c_id, c in self.engine_a.connectors.items() if c.operator_id == op_id])
            n_aff = max(1, int(len(op_conns) * 0.30))
            affected = set(op_conns[:n_aff])
            fault_a = OperatorOutage(
                start_ts=now_ts, duration_sec=duration_sec, name=f"injected_op_{op_id}",
                operator_id=op_id, affected_connector_ids=set(affected),
            )
            fault_d = OperatorOutage(
                start_ts=now_ts, duration_sec=duration_sec, name=f"injected_op_{op_id}",
                operator_id=op_id, affected_connector_ids=set(affected),
            )
            target_label = op_id

        elif fault_type == "firmware_bug":
            fw_ver = target_id or "fw_v1"
            fault_a = FirmwareBug(start_ts=now_ts, duration_sec=duration_sec, name=f"injected_fw_{fw_ver}", firmware_version=fw_ver)
            fault_d = FirmwareBug(start_ts=now_ts, duration_sec=duration_sec, name=f"injected_fw_{fw_ver}", firmware_version=fw_ver)
            target_label = fw_ver

        else:
            raise ValueError(f"Unknown fault_type: {fault_type}")

        self.engine_a.schedule.faults.append(fault_a)
        self.engine_d.schedule.faults.append(fault_d)
        return {"status": "injected", "fault_type": fault_type, "target": target_label, "start_ts": now_ts}

    def step(self, dt_sec: float = 30.0) -> None:
        """Advance both A and D worlds by dt_sec and update beliefs, alerts, tickets, and latency."""
        if self.current_sim_sec >= self.duration_sec:
            return

        t0_ms = int(time.time() * 1000)
        target_sec = min(float(self.duration_sec), self.current_sim_sec + dt_sec)
        self.current_sim_sec = target_sec

        events_a = self.engine_a.step_until(target_sec, self.policy_a)
        events_d = self.engine_d.step_until(target_sec, self.policy_d)

        now_ms = int(time.time() * 1000)

        # Process Arm D outputs for UI timelines, alerts, tickets, and route decisions
        for ev in events_d:
            if isinstance(ev, ChargerStatusEvent):
                self.evidence_timelines[ev.connector_id].append({
                    "ts": ev.event_ts,
                    "kind": "heartbeat",
                    "status": ev.reported_status.value,
                })
            elif isinstance(ev, VehicleSessionEvent):
                self.evidence_timelines[ev.connector_id].append({
                    "ts": ev.event_ts,
                    "kind": "session",
                    "outcome": ev.outcome.value,
                    "delivered_kw": ev.delivered_kw,
                    "rated_kw": ev.rated_kw,
                })
                # Generate belief event & latency record
                belief_ev = self.policy_d.estimator.to_belief_event(ev.connector_id, ev.event_ts)
                belief_ev = belief_ev.model_copy(update={"ingest_ts": t0_ms, "emit_ts": now_ms})
                self.latency.record(belief_ev)
                self.ticket_wrapper.process_belief(belief_ev)

            elif isinstance(ev, VehicleRequestEvent):
                _, decision = self.policy_d.router.plan_route(ev, self.engine_d.view)
                decision = decision.model_copy(update={"ingest_ts": t0_ms, "emit_ts": now_ms})
                self.recent_decisions.appendleft(decision)
                if decision.selected_connector_id:
                    self.latest_reasons[decision.selected_connector_id] = decision.reason

        # Sync active cluster alerts and grouped repair tickets
        if self.policy_d.scanner:
            for key, alert in self.policy_d.scanner.active_alerts.items():
                if key not in self.active_alerts:
                    self.active_alerts[key] = alert
                    self.ticket_wrapper.process_alert(alert)

    def get_snapshot(self) -> Dict[str, Any]:
        """Build complete JSON snapshot for WebSocket broadcast and REST GET /api/state."""
        now_ts = self.engine_d.start_ts + int(self.current_sim_sec * 1000)

        # Counters: Arm A vs Arm D
        sess_a = self.engine_a.session_events
        sess_d = self.engine_d.session_events
        first_a = [s for s in sess_a if s.session_id.endswith("_1")]
        first_d = [s for s in sess_d if s.session_id.endswith("_1")]

        wasted_trips_a = sum(1 for s in first_a if s.outcome != SessionOutcome.STARTED)
        wasted_trips_d = sum(1 for s in first_d if s.outcome != SessionOutcome.STARTED)

        counters = {
            "arm_a": {
                "wasted_trips": wasted_trips_a,
                "wasted_trip_rate": round(compute_wasted_trip_rate(sess_a), 4),
                "wasted_minutes": compute_wasted_minutes(sess_a, config=self.config),
                "total_attempts": len(first_a),
            },
            "arm_d": {
                "wasted_trips": wasted_trips_d,
                "wasted_trip_rate": round(compute_wasted_trip_rate(sess_d), 4),
                "wasted_minutes": compute_wasted_minutes(sess_d, config=self.config),
                "total_attempts": len(first_d),
            },
        }

        # Connectors list
        connectors_out: List[Dict[str, Any]] = []
        for c_id, meta in self.engine_d.view.connectors.items():
            st = self.engine_d.view.get_latest_status(c_id)
            rep_status = st.reported_status.value if st else ReportedStatus.AVAILABLE.value
            probs = self.policy_d.estimator.state_probs(c_id, now_ts)
            p_start = self.policy_d.estimator.p_start(c_id, now_ts)
            uncertainty = self.policy_d.estimator.uncertainty(c_id, now_ts)

            connectors_out.append({
                "connector_id": c_id,
                "site_id": meta.site_id,
                "operator_id": meta.operator_id,
                "firmware_version": meta.firmware_version,
                "rated_kw": meta.rated_kw,
                "lat": meta.site_lat,
                "lon": meta.site_lon,
                "reported_status": rep_status,
                "p_start": round(p_start, 3),
                "p_healthy": round(probs["healthy"], 3),
                "p_degraded": round(probs["degraded"], 3),
                "p_deadend": round(probs["deadend"], 3),
                "p_offline": round(probs["offline"], 3),
                "uncertainty": round(uncertainty, 3),
                "evidence_timeline": list(self.evidence_timelines[c_id]),
                "latest_reason": self.latest_reasons.get(
                    c_id, f"p={p_start:.2f} (prior/monitoring); no recent route warning"
                ),
            })

        # Ranked repair queue
        ranked_tickets = sorted(
            self.ticket_wrapper.manager.tickets.values(),
            key=lambda t: t.priority,
            reverse=True,
        )[:30]

        alerts_list = [a.model_dump() for a in list(self.active_alerts.values())[-20:]]
        tickets_list = [t.model_dump() for t in ranked_tickets]
        decisions_list = [d.model_dump() for d in list(self.recent_decisions)[:10]]

        return {
            "type": "state_update",
            "mode": self.mode,
            "banner": "SIMULATED DATA",
            "sim_time_sec": round(self.current_sim_sec, 1),
            "scenario": self.scenario,
            "seed": self.seed,
            "acceleration": self.acceleration,
            "paused": self.paused,
            "counters": counters,
            "connectors": connectors_out,
            "alerts": alerts_list,
            "tickets": tickets_list,
            "route_decisions": decisions_list,
            "latency": self.latency.summary(),
        }
