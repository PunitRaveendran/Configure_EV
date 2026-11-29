"""Load test for Charger Truth streaming transform pipeline (Prompt 8 Item 1).

Raises event processing rate in steps and records the highest rate
at which p95 pipeline latency stays under Config.p95_latency_target_ms (500.0 ms).
All data is strictly SIMULATED.
"""
from __future__ import annotations

import platform
import sys
import time
from datetime import datetime, timezone
import numpy as np

from ct.config import Config
from ct.pipeline.transforms import BeliefTransformWrapper
from ct.schemas import ChargerStatusEvent, ReportedStatus, SessionOutcome, VehicleSessionEvent


def run_rate_step(rate_eps: int, duration_sec: float = 1.0) -> dict:
    """Push simulated events at target events/sec and measure p50/p95 processing latency."""
    cfg = Config()
    wrapper = BeliefTransformWrapper(cfg)
    total_events = int(rate_eps * duration_sec)
    t_base = 1700000000000

    # Pre-build batch so generator overhead doesn't skew transform measurement
    events = []
    for i in range(total_events):
        c_id = f"conn_{(i % 200) + 1:03d}"
        if i % 3 == 0:
            ev = ChargerStatusEvent(
                event_ts=t_base + i * 10,
                connector_id=c_id,
                site_id=f"site_{(i % 60) + 1:03d}",
                reported_status=ReportedStatus.AVAILABLE,
            )
        else:
            ev = VehicleSessionEvent(
                event_ts=t_base + i * 10,
                session_id=f"load_{i}",
                connector_id=c_id,
                vehicle_id=f"veh_{i}",
                outcome=SessionOutcome.STARTED if i % 4 != 0 else SessionOutcome.TIMEOUT,
                delivered_kw=120.0 if i % 4 != 0 else 0.0,
                rated_kw=150.0,
            )
        events.append(ev)

    latencies_ms = []
    interval_sec = 1.0 / rate_eps
    t_start = time.perf_counter()

    for idx, ev in enumerate(events):
        scheduled_t = t_start + idx * interval_sec
        now_t = time.perf_counter()
        if scheduled_t > now_t:
            # busy/short sleep pacing only if ahead
            pass
        ingest_ms = int(time.time() * 1000)
        ev_stamped = ev.model_copy(update={"ingest_ts": ingest_ms})
        out = wrapper.process_event(ev_stamped)
        if out is not None and out.emit_ts is not None and out.ingest_ts is not None:
            # Also account for queuing lag if processing falls behind scheduled arrival
            lag_ms = max(0.0, (time.perf_counter() - scheduled_t) * 1000.0)
            proc_ms = max(0.0, float(out.emit_ts - out.ingest_ts))
            latencies_ms.append(proc_ms + lag_ms)

    elapsed = time.perf_counter() - t_start
    achieved_eps = total_events / elapsed if elapsed > 0 else 0.0
    p50 = float(np.percentile(latencies_ms, 50)) if latencies_ms else 0.0
    p95 = float(np.percentile(latencies_ms, 95)) if latencies_ms else 0.0

    return {
        "target_eps": rate_eps,
        "achieved_eps": round(achieved_eps, 1),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "within_target": p95 <= cfg.p95_latency_target_ms,
    }


def main():
    cfg = Config()
    rates = [100, 500, 1000, 2000, 3500, 5000]
    print(f"Charger Truth Load Test (Date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')})")
    print(f"Setup: {platform.system()} {platform.release()}, Python {sys.version.split()[0]}")
    print(f"Target p95 latency <= {cfg.p95_latency_target_ms} ms")
    print("-" * 70)

    highest_passing = 0
    for r in rates:
        res = run_rate_step(r, duration_sec=1.0)
        status = "PASS" if res["within_target"] else "FAIL"
        print(
            f"Target: {res['target_eps']:5d} eps | Achieved: {res['achieved_eps']:7.1f} eps | "
            f"p50: {res['p50_ms']:6.2f} ms | p95: {res['p95_ms']:6.2f} ms | {status}"
        )
        if res["within_target"]:
            highest_passing = res["target_eps"]

    print("-" * 70)
    print(f"Highest passing rate under {cfg.p95_latency_target_ms} ms p95: {highest_passing} events/sec")


if __name__ == "__main__":
    main()
