"""Condense / Kafka topic producers for Charger Truth.

Handles topic prefixing (auniqueteamname_), SCRAM-SHA-512 SASL_PLAINTEXT auth,
ingest_ts stamping, JSONL replay, and live simulation streaming.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ct.config import Config
from ct.schemas import (
    ALL_TOPICS,
    ChargerStatusEvent,
    EventBase,
    StreamEventEnvelope,
    TOPIC_CHARGER_STATUS,
    TOPIC_CT_EVENTS,
    TOPIC_VEHICLE_REQUEST,
    TOPIC_VEHICLE_SESSION,
    VehicleRequestEvent,
    VehicleSessionEvent,
)
from ct.sim.engine import SimEngine, build_scenario_schedule
from ct.baselines.reported import ReportedStatusPolicy

logger = logging.getLogger(__name__)


def get_topic_name(base_topic: str, config: Config, use_prefix: bool = True) -> str:
    """Resolve physical Kafka topic name respecting mandatory cluster ACL prefix."""
    if use_prefix and config.kafka_topic_prefix:
        return f"{config.kafka_topic_prefix}{base_topic}"
    return base_topic


def build_kafka_client_config(
    config: Config,
    local_bootstrap: Optional[str] = None,
) -> Dict[str, Any]:
    """Build confluent-kafka configuration dict.

    If local_bootstrap is provided (e.g. 'localhost:19092' for local Redpanda),
    uses PLAINTEXT without SASL. Otherwise uses Condense SASL_PLAINTEXT + SCRAM-SHA-512.
    """
    if local_bootstrap:
        return {"bootstrap.servers": local_bootstrap}

    password = os.environ.get("CT_KAFKA_PASSWORD", "").strip()
    return {
        "bootstrap.servers": config.kafka_bootstrap_servers,
        "security.protocol": config.kafka_security_protocol,
        "sasl.mechanism": config.kafka_sasl_mechanism,
        "sasl.username": config.kafka_username,
        "sasl.password": password,
    }


def make_kafka_producer(
    config: Config,
    local_bootstrap: Optional[str] = None,
) -> Any:
    """Instantiate an authenticated confluent_kafka.Producer."""
    from confluent_kafka import Producer

    conf = build_kafka_client_config(config, local_bootstrap=local_bootstrap)
    return Producer(conf)


def ensure_topics_exist(
    config: Config,
    num_partitions: int = 4,
    replication_factor: int = 1,
    local_bootstrap: Optional[str] = None,
    use_prefix: bool = True,
) -> List[str]:
    """Ensure all required Charger Truth topics exist on the Kafka cluster."""
    from confluent_kafka.admin import AdminClient, NewTopic

    conf = build_kafka_client_config(config, local_bootstrap=local_bootstrap)
    admin = AdminClient(conf)

    existing = set(admin.list_topics(timeout=10).topics.keys())
    to_create = []
    created_names = []

    for base_topic in (*ALL_TOPICS, TOPIC_CT_EVENTS):
        phys_topic = get_topic_name(base_topic, config, use_prefix=use_prefix)
        if phys_topic not in existing:
            to_create.append(
                NewTopic(
                    phys_topic,
                    num_partitions=num_partitions,
                    replication_factor=replication_factor,
                )
            )
            created_names.append(phys_topic)

    if to_create:
        futures = admin.create_topics(to_create)
        for topic_name, fut in futures.items():
            try:
                fut.result(timeout=10)
                logger.info("Created topic %s", topic_name)
            except Exception as exc:
                logger.warning("Topic creation note for %s: %s", topic_name, exc)

    return created_names


class EventProducer:
    """Produces simulated telemetry events to Condense / Kafka topics."""

    def __init__(
        self,
        config: Config,
        local_bootstrap: Optional[str] = None,
        use_prefix: bool = True,
        multiplex_ct_events: bool = True,
        producer: Optional[Any] = None,
    ):
        self.config = config
        self.use_prefix = use_prefix
        self.multiplex_ct_events = multiplex_ct_events
        self._producer = producer or make_kafka_producer(config, local_bootstrap=local_bootstrap)

    def publish_event(self, event: EventBase, base_topic: str) -> EventBase:
        """Stamp ingest_ts and produce event keyed by stable partition key."""
        now_ms = int(time.time() * 1000)
        stamped = (
            event
            if event.ingest_ts is not None
            else event.model_copy(update={"ingest_ts": now_ms})
        )

        phys_topic = get_topic_name(base_topic, self.config, use_prefix=self.use_prefix)
        key_bytes = stamped.key.encode("utf-8")
        val_bytes = stamped.to_json().encode("utf-8")

        self._producer.produce(topic=phys_topic, key=key_bytes, value=val_bytes)

        # Fallback Ladder Rung (c): also multiplex charger.status and vehicle.session to ct.events
        if self.multiplex_ct_events and base_topic in (TOPIC_CHARGER_STATUS, TOPIC_VEHICLE_SESSION):
            kind = "charger_status" if base_topic == TOPIC_CHARGER_STATUS else "vehicle_session"
            envelope = StreamEventEnvelope(
                event_ts=stamped.event_ts,
                ingest_ts=stamped.ingest_ts,
                kind=kind,
                connector_id=stamped.connector_id,  # type: ignore[attr-defined]
                payload=stamped.model_dump(),
            )
            ct_topic = get_topic_name(TOPIC_CT_EVENTS, self.config, use_prefix=self.use_prefix)
            self._producer.produce(
                topic=ct_topic,
                key=envelope.key.encode("utf-8"),
                value=envelope.to_json().encode("utf-8"),
            )

        self._producer.poll(0)
        return stamped

    def flush(self, timeout_sec: float = 10.0) -> None:
        """Flush buffered messages to Kafka."""
        self._producer.flush(timeout_sec)

    @staticmethod
    def _parse_event_line(raw_line: str) -> Optional[tuple[str, EventBase]]:
        """Infer event type from JSONL record."""
        data = json.loads(raw_line)
        if "reported_status" in data:
            return TOPIC_CHARGER_STATUS, ChargerStatusEvent.model_validate(data)
        if "session_id" in data and "outcome" in data:
            return TOPIC_VEHICLE_SESSION, VehicleSessionEvent.model_validate(data)
        if "request_id" in data and "current_soc" in data:
            return TOPIC_VEHICLE_REQUEST, VehicleRequestEvent.model_validate(data)
        return None

    def replay_jsonl(
        self,
        jsonl_path: Path,
        acceleration: float = 10.0,
        max_events: Optional[int] = None,
    ) -> int:
        """Replay a simulator JSONL log into Kafka topics with configurable acceleration."""
        count = 0
        prev_ts: Optional[int] = None

        with open(jsonl_path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                parsed = self._parse_event_line(line)
                if parsed is None:
                    continue

                topic, event = parsed
                if prev_ts is not None and acceleration > 0:
                    delta_sec = max(0.0, (event.event_ts - prev_ts) / 1000.0)
                    sleep_sec = delta_sec / acceleration
                    if sleep_sec > 0.001:
                        time.sleep(min(sleep_sec, 1.0))

                self.publish_event(event, topic)
                prev_ts = event.event_ts
                count += 1
                if max_events is not None and count >= max_events:
                    break

        self.flush()
        return count

    def run_live_simulation(
        self,
        scenario: str = "baseline",
        seed: int = 0,
        duration_sec: int = 3600,
        acceleration: float = 20.0,
    ) -> int:
        """Run simulator live and stream generated events into Kafka."""
        engine = SimEngine(self.config, seed=seed, duration_sec=duration_sec)
        engine.schedule = build_scenario_schedule(
            scenario, engine.connectors, engine.sites, engine.start_ts, seed=seed, config=self.config
        )
        events = engine.run(ReportedStatusPolicy())
        count = 0
        prev_ts: Optional[int] = None

        for ev in events:
            if isinstance(ev, ChargerStatusEvent):
                topic = TOPIC_CHARGER_STATUS
            elif isinstance(ev, VehicleSessionEvent):
                topic = TOPIC_VEHICLE_SESSION
            elif isinstance(ev, VehicleRequestEvent):
                topic = TOPIC_VEHICLE_REQUEST
            else:
                continue

            if prev_ts is not None and acceleration > 0:
                delta_sec = max(0.0, (ev.event_ts - prev_ts) / 1000.0)
                sleep_sec = delta_sec / acceleration
                if sleep_sec > 0.001:
                    time.sleep(min(sleep_sec, 0.5))

            self.publish_event(ev, topic)
            prev_ts = ev.event_ts
            count += 1

        self.flush()
        return count
