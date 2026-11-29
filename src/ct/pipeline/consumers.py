"""Condense / Kafka topic consumers and end-to-end latency monitor."""
from __future__ import annotations

import json
import logging
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple
import numpy as np

from ct.config import Config
from ct.pipeline.producers import build_kafka_client_config, get_topic_name
from ct.schemas import (
    ClusterAlertEvent,
    ConnectorBeliefEvent,
    EventBase,
    OpsTicketEvent,
    RouteDecisionEvent,
    TOPIC_CLUSTER_ALERT,
    TOPIC_CONNECTOR_BELIEF,
    TOPIC_OPS_TICKET,
    TOPIC_ROUTE_DECISION,
)

logger = logging.getLogger(__name__)


class LatencyTracker:
    """Computes rolling pipeline latency (emit_ts - ingest_ts) p50 and p95 in ms."""

    def __init__(self, max_samples: int = 1000):
        self.samples_ms: Deque[float] = deque(maxlen=max_samples)

    def record(self, event: EventBase) -> Optional[float]:
        """Record latency from an emitted event if timestamps are present."""
        if event.ingest_ts is not None and event.emit_ts is not None:
            lat = max(0.0, float(event.emit_ts - event.ingest_ts))
            self.samples_ms.append(lat)
            return lat
        return None

    def p50_ms(self) -> float:
        """50th percentile latency in milliseconds."""
        if not self.samples_ms:
            return 0.0
        return round(float(np.percentile(self.samples_ms, 50)), 2)

    def p95_ms(self) -> float:
        """95th percentile latency in milliseconds."""
        if not self.samples_ms:
            return 0.0
        return round(float(np.percentile(self.samples_ms, 95)), 2)

    def summary(self) -> Dict[str, float]:
        """Return latency summary dictionary."""
        if not self.samples_ms:
            return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
        return {
            "count": len(self.samples_ms),
            "p50_ms": self.p50_ms(),
            "p95_ms": self.p95_ms(),
            "max_ms": round(float(max(self.samples_ms)), 2),
        }


def make_kafka_consumer(
    config: Config,
    group_id_suffix: str = "backend_consumer",
    local_bootstrap: Optional[str] = None,
    use_prefix: bool = True,
) -> Any:
    """Create authenticated confluent_kafka.Consumer respecting ACL group prefix."""
    from confluent_kafka import Consumer

    conf = build_kafka_client_config(config, local_bootstrap=local_bootstrap)
    group_id = (
        f"{config.kafka_topic_prefix}{group_id_suffix}"
        if (use_prefix and config.kafka_topic_prefix)
        else group_id_suffix
    )
    conf.update({
        "group.id": group_id,
        "auto.offset.reset": "earliest",
    })
    return Consumer(conf)


class OutputConsumer:
    """Consumes processed output topics and tracks pipeline latency."""

    def __init__(
        self,
        config: Config,
        group_id_suffix: str = "backend_consumer",
        local_bootstrap: Optional[str] = None,
        use_prefix: bool = True,
        consumer: Optional[Any] = None,
    ):
        self.config = config
        self.use_prefix = use_prefix
        self.latency = LatencyTracker()
        self._consumer = consumer or make_kafka_consumer(
            config,
            group_id_suffix=group_id_suffix,
            local_bootstrap=local_bootstrap,
            use_prefix=use_prefix,
        )

        self.topic_map = {
            get_topic_name(TOPIC_CONNECTOR_BELIEF, config, use_prefix): ConnectorBeliefEvent,
            get_topic_name(TOPIC_CLUSTER_ALERT, config, use_prefix): ClusterAlertEvent,
            get_topic_name(TOPIC_ROUTE_DECISION, config, use_prefix): RouteDecisionEvent,
            get_topic_name(TOPIC_OPS_TICKET, config, use_prefix): OpsTicketEvent,
        }

        if consumer is None:
            self._consumer.subscribe(list(self.topic_map.keys()))

    def parse_message(self, topic: str, raw_value: bytes) -> Optional[EventBase]:
        """Deserialize message payload according to topic schema and record latency."""
        model_cls = self.topic_map.get(topic)
        if model_cls is None:
            return None
        ev = model_cls.from_json(raw_value.decode("utf-8"))
        self.latency.record(ev)
        return ev

    def poll_batch(self, timeout_sec: float = 0.2, max_messages: int = 50) -> List[Tuple[str, EventBase]]:
        """Poll a batch of output events from subscribed topics."""
        results: List[Tuple[str, EventBase]] = []
        for _ in range(max_messages):
            msg = self._consumer.poll(timeout_sec)
            if msg is None:
                break
            if msg.error():
                logger.warning("Kafka consumer error: %s", msg.error())
                continue
            topic = msg.topic()
            val = msg.value()
            if val:
                ev = self.parse_message(topic, val)
                if ev is not None:
                    results.append((topic, ev))
        return results

    def close(self) -> None:
        """Close underlying Kafka consumer."""
        self._consumer.close()
