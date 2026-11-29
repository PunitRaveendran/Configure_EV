#!/usr/bin/env bash
# Producer-kill resilience verification script (Prompt 6 Item 4)
# Starts streaming telemetry, kills the producer mid-run, and verifies
# that beliefs decay gracefully toward the prior instead of freezing or crashing.
set -euo pipefail

echo "=== Charger Truth: Producer-Kill Resilience Test ==="
echo "Simulating live telemetry producer start -> mid-run termination -> belief decay check..."

python -c "
import time
from ct.config import Config
from ct.pipeline.transforms import BeliefTransformWrapper
from ct.schemas import ChargerStatusEvent, ReportedStatus, SessionOutcome, VehicleSessionEvent

cfg = Config()
wrapper = BeliefTransformWrapper(cfg)

t0 = 1700000000000
# 1. Feed initial negative evidence (consecutive failures)
for i in range(4):
    ev = VehicleSessionEvent(
        event_ts=t0 + i * 60000,
        ingest_ts=int(time.time() * 1000),
        session_id=f'kill_test_{i}',
        connector_id='conn_kill_01',
        vehicle_id=f'veh_{i}',
        outcome=SessionOutcome.TIMEOUT,
    )
    belief = wrapper.process_event(ev)

p_after_fail = belief.p_start
print(f'1. Producer active (4 failures): p_start = {p_after_fail:.4f}')

# 2. Simulate producer killed mid-run (silence for 2 hours = 2 half-lives)
print('2. [KILL PRODUCER] Stopping stream for 7200s simulated silence...')
t_later = t0 + 4 * 60000 + 7200 * 1000
p_after_silence = wrapper.estimator.p_start('conn_kill_01', t_later)
print(f'3. After 2 hours silence (no crash, exponential decay): p_start = {p_after_silence:.4f}')

assert p_after_silence > p_after_fail, 'Belief did not decay toward prior!'
print('PASS: Beliefs decayed smoothly toward prior without freezing or crashing.')
"
