"""Condense Cloud Application Runner for Charger Truth.

Runs inside Condense Python Application (App1) with direct access to the
Hackathon Kafka cluster (20.219.168.118:9093).

Usage inside Condense terminal:
    export CT_KAFKA_PASSWORD="<password>"
    PYTHONPATH=src python scripts/condense_runner.py --with-sim --acceleration 15
"""
from __future__ import annotations

import argparse
import logging
import os
import threading
import time
from typing import Any, Dict

from ct.config import Config
from ct.pipeline.consumers import LatencyTracker, make_kafka_consumer
from ct.pipeline.producers import (
    EventProducer,
    ensure_topics_exist,
    get_topic_name,
    make_kafka_producer,
)
from ct.pipeline.transforms import (
    BeliefTransformWrapper,
    RouteTransformWrapper,
    ScanTransformWrapper,
    TicketTransformWrapper,
)
from ct.schemas import (
    TOPIC_CLUSTER_ALERT,
    TOPIC_CONNECTOR_BELIEF,
    TOPIC_CT_EVENTS,
    TOPIC_OPS_TICKET,
    TOPIC_ROUTE_DECISION,
    TOPIC_VEHICLE_REQUEST,
    VehicleRequestEvent,
    VehicleSessionEvent,
)
from ct.sim.engine import SimEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("condense_runner")


def _producer_thread_fn(config: Config, scenario: str, seed: int, acceleration: float) -> None:
    """Background thread streaming simulated telemetry into Condense Kafka topics."""
    time.sleep(2.0)  # let consumer subscribe first
    producer = EventProducer(config, use_prefix=True, multiplex_ct_events=True)
    logger.info("Starting simulated telemetry producer (scenario=%s, accel=%.1fx)", scenario, acceleration)
    count = producer.run_live_simulation(
        scenario=scenario,
        seed=seed,
        duration_sec=3600,
        acceleration=acceleration,
    )
    logger.info("Producer finished streaming %d events.", count)


def main() -> None:
    parser = argparse.ArgumentParser(description="Charger Truth Condense Runner")
    parser.add_argument("--with-sim", action="store_true", help="Also run simulated telemetry producer")
    parser.add_argument("--scenario", default="firmware_bug", help="Simulator scenario preset")
    parser.add_argument("--seed", type=int, default=0, help="Simulator seed")
    parser.add_argument("--acceleration", type=float, default=15.0, help="Replay acceleration factor")
    args = parser.parse_args()

    if not os.environ.get("CT_KAFKA_PASSWORD"):
        raise RuntimeError("CT_KAFKA_PASSWORD environment variable is required! Set it in Condense '+ Add Variables'.")

    config = Config()
    logger.info("Connecting to Condense Kafka on %s...", config.kafka_bootstrap_servers)
    try:
        created = ensure_topics_exist(config, num_partitions=4, replication_factor=1, use_prefix=True)
        if created:
            logger.info("Created topics: %s", created)
    except Exception as exc:
        logger.info("Topic metadata check skipped (topics must be pre-created in Kafka portal): %s", exc)

    # Build reference network metadata for transforms
    ref_engine = SimEngine(config, seed=args.seed, duration_sec=60)
    connectors_meta = ref_engine.view.connectors

    belief_tx = BeliefTransformWrapper(config, connectors_meta=connectors_meta)
    scan_tx = ScanTransformWrapper(config, connectors_meta=connectors_meta)
    route_tx = RouteTransformWrapper(config, estimator=belief_tx.estimator, view=ref_engine.view)
    ticket_tx = TicketTransformWrapper(config, connectors_meta=connectors_meta)
    latency = LatencyTracker()

    out_producer = make_kafka_producer(config)
    consumer = make_kafka_consumer(config, group_id_suffix="condense_transform", use_prefix=True)

    in_topics = [
        get_topic_name(TOPIC_CT_EVENTS, config, use_prefix=True),
        get_topic_name(TOPIC_VEHICLE_REQUEST, config, use_prefix=True),
    ]
    consumer.subscribe(in_topics)
    logger.info("Subscribed to Condense topics: %s", in_topics)

    if args.with_sim:
        t = threading.Thread(
            target=_producer_thread_fn,
            args=(config, args.scenario, args.seed, args.acceleration),
            daemon=True,
        )
        t.start()

    processed = 0
    try:
        while True:
            msg = consumer.poll(0.5)
            if msg is None:
                continue
            if msg.error():
                logger.warning("Kafka poll error: %s", msg.error())
                continue

            topic = msg.topic()
            raw_val = msg.value().decode("utf-8")

            if topic.endswith(TOPIC_CT_EVENTS):
                belief_ev = belief_tx.process_raw(raw_val)
                if belief_ev is not None:
                    out_producer.produce(
                        topic=get_topic_name(TOPIC_CONNECTOR_BELIEF, config, use_prefix=True),
                        key=belief_ev.key.encode("utf-8"),
                        value=belief_ev.to_json().encode("utf-8"),
                    )
                    latency.record(belief_ev)

                    # Check repair ticket
                    tkt = ticket_tx.process_belief(belief_ev)
                    if tkt is not None:
                        out_producer.produce(
                            topic=get_topic_name(TOPIC_OPS_TICKET, config, use_prefix=True),
                            key=tkt.key.encode("utf-8"),
                            value=tkt.to_json().encode("utf-8"),
                        )

                # If inner payload is vehicle_session, also feed cluster scanner
                inner = belief_tx._deserialize(raw_val)
                if isinstance(inner, VehicleSessionEvent):
                    alerts = scan_tx.process_session(inner)
                    for al in alerts:
                        out_producer.produce(
                            topic=get_topic_name(TOPIC_CLUSTER_ALERT, config, use_prefix=True),
                            key=al.key.encode("utf-8"),
                            value=al.to_json().encode("utf-8"),
                        )
                        grp_tkt = ticket_tx.process_alert(al)
                        out_producer.produce(
                            topic=get_topic_name(TOPIC_OPS_TICKET, config, use_prefix=True),
                            key=grp_tkt.key.encode("utf-8"),
                            value=grp_tkt.to_json().encode("utf-8"),
                        )

            elif topic.endswith(TOPIC_VEHICLE_REQUEST):
                req = VehicleRequestEvent.from_json(raw_val)
                active_keys = {a.group_key for a in scan_tx.scanner.active_alerts.values()}
                decision = route_tx.process_request(req, active_alert_keys=active_keys)
                out_producer.produce(
                    topic=get_topic_name(TOPIC_ROUTE_DECISION, config, use_prefix=True),
                    key=decision.key.encode("utf-8"),
                    value=decision.to_json().encode("utf-8"),
                )
                latency.record(decision)

            out_producer.poll(0)
            processed += 1
            if processed % 50 == 0:
                logger.info(
                    "Processed %d events | Latency summary: %s",
                    processed,
                    latency.summary(),
                )
    except KeyboardInterrupt:
        logger.info("Shutting down Condense runner...")
    finally:
        out_producer.flush()
        consumer.close()


if __name__ == "__main__":
    main()
