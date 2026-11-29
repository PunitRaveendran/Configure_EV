"""Tests for FastAPI + WebSocket backend and side-by-side A/B worlds (Prompt 7)."""
from fastapi.testclient import TestClient

from ct.api.ab_world import ABWorldRunner
from ct.api.server import app


def test_ab_worlds_share_identical_request_stream():
    """Verify Arm A and Arm D in ABWorldRunner face identical vehicle requests."""
    runner = ABWorldRunner(scenario="baseline", seed=42)
    reqs_a = runner.engine_a._requests
    reqs_d = runner.engine_d._requests

    assert len(reqs_a) > 0
    assert len(reqs_a) == len(reqs_d)
    for ra, rd in zip(reqs_a, reqs_d):
        assert ra.request_id == rd.request_id
        assert ra.event_ts == rd.event_ts
        assert ra.vehicle_id == rd.vehicle_id
        assert ra.current_lat == rd.current_lat
        assert ra.current_lon == rd.current_lon


def test_websocket_message_schema():
    """Verify WebSocket connection sends valid state_update schema."""
    with TestClient(app) as client:
        client.post("/api/control/pause", json={"paused": True})
        with client.websocket_connect("/ws") as ws:
            data = ws.receive_json()
            assert data["type"] == "state_update"
            assert data["banner"] == "SIMULATED DATA"
            assert "mode" in data
            assert "counters" in data
            assert "arm_a" in data["counters"]
            assert "arm_d" in data["counters"]
            assert "connectors" in data
            assert len(data["connectors"]) == 200
            assert "alerts" in data
            assert "tickets" in data
            assert "latency" in data

            # Verify connector fields
            c0 = data["connectors"][0]
            for field in (
                "connector_id",
                "site_id",
                "operator_id",
                "firmware_version",
                "lat",
                "lon",
                "reported_status",
                "p_start",
                "uncertainty",
                "evidence_timeline",
                "latest_reason",
            ):
                assert field in c0


def test_control_endpoints_and_fault_injection():
    """Verify REST control endpoints step simulation and inject faults."""
    with TestClient(app) as client:
        client.post("/api/control/pause", json={"paused": True})
        r_reset = client.post("/api/control/reset")
        assert r_reset.status_code == 200

        r_inj = client.post("/api/control/inject", json={"fault_type": "firmware_bug", "target_id": "fw_v1"})
        assert r_inj.status_code == 200
        assert r_inj.json()["status"] == "injected"

        r_step = client.post("/api/control/step", json={"dt_sec": 300.0})
        assert r_step.status_code == 200
        assert r_step.json()["sim_time_sec"] >= 300.0

        r_state = client.get("/api/state")
        assert r_state.status_code == 200
        assert r_state.json()["sim_time_sec"] >= 300.0
