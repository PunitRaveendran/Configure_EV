"""Unit tests for Condense pipeline adapters (Prompt 6)."""
import json
import pytest

from ct.config import Config
from ct.core.belief import HMMBeliefEstimator
from ct.core.pooling import GroupPooler
from ct.pipeline.consumers import LatencyTracker, OutputConsumer
from ct.pipeline.producers import EventProducer, get_topic_name
from ct.pipeline.transforms import (
    BeliefTransformWrapper,
    ScanTransformWrapper,
    TicketTransformWrapper,
)
from ct.schemas import (
    ChargerStatusEvent,
    ClusterAlertEvent,
    ConnectorBeliefEvent,
    GroupType,
    ReportedStatus,
    SessionOutcome,
    StreamEventEnvelope,
    TOPIC_CHARGER_STATUS,
    TOPIC_CONNECTOR_BELIEF,
    TOPIC_CT_EVENTS,
    TOPIC_VEHICLE_REQUEST,
    TOPIC_VEHICLE_SESSION,
    VehicleRequestEvent,
    VehicleSessionEvent,
)


class MockKafkaProducer:
    """In-memory mock for confluent_kafka.Producer."""
    def __init__(self):
        self.messages = []

    def produce(self, topic: str, key: bytes, value: bytes):
        self.messages.append((topic, key, value))

    def poll(self, timeout: float):
        return 0

    def flush(self, timeout: float = 10.0):
        pass


def test_transform_wrapper_matches_core_belief_directly():
    """Verify BeliefTransformWrapper produces identical beliefs to calling core directly."""
    cfg = Config()
    direct_pooler = GroupPooler(cfg)
    direct_est = HMMBeliefEstimator(cfg, pooler=direct_pooler)
    wrapper = BeliefTransformWrapper(cfg)

    t0 = 1700000000000
    events = [
        ChargerStatusEvent(
            event_ts=t0,
            connector_id="conn_01",
            site_id="site_01",
            reported_status=ReportedStatus.AVAILABLE,
        ),
        VehicleSessionEvent(
            event_ts=t0 + 10000,
            session_id="sess_1",
            connector_id="conn_01",
            vehicle_id="veh_1",
            outcome=SessionOutcome.TIMEOUT,
        ),
        VehicleSessionEvent(
            event_ts=t0 + 20000,
            session_id="sess_2",
            connector_id="conn_01",
            vehicle_id="veh_2",
            outcome=SessionOutcome.FAILED,
        ),
    ]

    for ev in events:
        direct_est.update(ev)
        direct_belief = direct_est.to_belief_event("conn_01", ev.event_ts)

        wrapped_belief = wrapper.process_event(ev)
        assert wrapped_belief is not None
        assert wrapped_belief.p_start == pytest.approx(direct_belief.p_start, abs=1e-9)
        assert wrapped_belief.p_healthy == pytest.approx(direct_belief.p_healthy, abs=1e-9)
        assert wrapped_belief.p_deadend == pytest.approx(direct_belief.p_deadend, abs=1e-9)
        assert wrapped_belief.emit_ts is not None


def test_rung_c_multiplexed_envelope_and_keys():
    """Verify producer key/partition correctness and Rung (c) ct.events deserialization."""
    cfg = Config()
    mock_prod = MockKafkaProducer()
    ep = EventProducer(cfg, use_prefix=True, multiplex_ct_events=True, producer=mock_prod)

    t0 = 1700000000000
    sess = VehicleSessionEvent(
        event_ts=t0,
        session_id="s_key_1",
        connector_id="conn_42",
        vehicle_id="veh_99",
        outcome=SessionOutcome.STARTED,
        delivered_kw=120.0,
        rated_kw=150.0,
    )
    req = VehicleRequestEvent(
        event_ts=t0 + 5000,
        request_id="req_99",
        vehicle_id="veh_99",
        current_lat=13.0,
        current_lon=80.2,
        current_soc=0.35,
        battery_kwh=60.0,
    )

    ep.publish_event(sess, TOPIC_VEHICLE_SESSION)
    ep.publish_event(req, TOPIC_VEHICLE_REQUEST)

    # Should have produced 3 messages: vehicle.session, ct.events (multiplexed), vehicle.request
    assert len(mock_prod.messages) == 3

    topic0, key0, val0 = mock_prod.messages[0]
    assert topic0 == "auniqueteamname_vehicle.session"
    assert key0 == b"conn_42"

    topic1, key1, val1 = mock_prod.messages[1]
    assert topic1 == "auniqueteamname_ct.events"
    assert key1 == b"conn_42"

    topic2, key2, _ = mock_prod.messages[2]
    assert topic2 == "auniqueteamname_vehicle.request"
    assert key2 == b"veh_99"

    # Feed Rung (c) envelope to BeliefTransformWrapper
    wrapper = BeliefTransformWrapper(cfg)
    belief = wrapper.process_raw(val1.decode("utf-8"))
    assert belief is not None
    assert belief.connector_id == "conn_42"
    assert belief.ingest_ts is not None
    assert belief.emit_ts is not None


def test_late_event_handling_does_not_crash():
    """Verify events older than watermark - 60s are logged and dropped gracefully."""
    cfg = Config()
    wrapper = BeliefTransformWrapper(cfg)
    t0 = 1700000100000

    # Advance watermark to t0
    ev_on_time = ChargerStatusEvent(
        event_ts=t0,
        connector_id="conn_01",
        site_id="site_01",
        reported_status=ReportedStatus.AVAILABLE,
    )
    res1 = wrapper.process_event(ev_on_time)
    assert res1 is not None

    # Late event: 90 seconds behind watermark (> 60s tolerance)
    ev_late = VehicleSessionEvent(
        event_ts=t0 - 90000,
        session_id="sess_late",
        connector_id="conn_01",
        vehicle_id="veh_late",
        outcome=SessionOutcome.FAILED,
    )
    res_late = wrapper.process_event(ev_late)
    assert res_late is None
    assert wrapper.dropped_late_count == 1


def test_latency_tracker_p50_p95():
    """Verify pipeline latency calculation (emit_ts - ingest_ts)."""
    tracker = LatencyTracker()
    for lat in [10, 20, 30, 40, 100]:
        ev = ConnectorBeliefEvent(
            event_ts=1700000000000,
            ingest_ts=1000,
            emit_ts=1000 + lat,
            connector_id="conn_01",
            p_healthy=0.9,
            p_degraded=0.05,
            p_deadend=0.04,
            p_offline=0.01,
            p_start=0.92,
            uncertainty=0.2,
        )
        tracker.record(ev)

    summary = tracker.summary()
    assert summary["count"] == 5
    assert summary["p50_ms"] == 30.0
    assert summary["p95_ms"] >= 80.0
