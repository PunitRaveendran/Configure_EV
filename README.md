# Charger Truth

> **Notice:** All telemetry, network topologies, and evaluation benchmarks in this repository are strictly **SIMULATED**.  
> Built for the **Configure 2026 Mobility Hackathon (Condense x Bosch MPS)** by Team `AUniqueteamname`.

---

## 1. The Problem

EV drivers frequently arrive at public DC fast chargers whose apps and OCPP heartbeats report `AVAILABLE`, only to encounter **silent dead-ends** (handshake timeouts, broken contactors, or power derating to 20–60% of nameplate rating). Trusting charger-reported status alone leads to wasted trips, stranded range, and unprioritized maintenance queues.

## 2. The Claim (What We Test)

At an equal false-flag rate, streaming **belief-based routing** (combining unreliable charger heartbeats with independent vehicle-side session outcomes) achieves a **lower wasted-trip rate** and **shorter failure-detection latency** than:
- **A) Reported Status:** Routing purely on charger heartbeat status + travel time.
- **B) Failure-Count Rule:** Flagging a connector after $k$ consecutive session failures.
- **C) Usage-Gap Detector:** Flagging a connector idle longer than $M \times$ expected inter-usage time.

We claim only: streaming vehicle-side evidence independent of charger firmware, hierarchical group pooling + prospective space-time cluster scan, closed-loop routing, and honest baselines.

---

## 3. Architecture

```mermaid
flowchart LR
  subgraph Sim["Simulator / Telemetry Producers (Simulated)"]
    CS["charger.status"]
    VS["vehicle.session"]
    VR["vehicle.request"]
  end

  subgraph Condense["Condense Streaming Pipeline (src/ct/pipeline)"]
    MUX["auniqueteamname_ct.events (Rung c)"]
    BT["BeliefTransformWrapper (4-state HMM + Pooling)"]
    SC["ScanTransformWrapper (Kulldorff Scan)"]
    RT["RouteTransformWrapper (1-Step Lookahead)"]
    TK["TicketTransformWrapper (Repair Queue)"]
  end

  subgraph UI["FastAPI + React MapLibre Dashboard"]
    WS["WebSocket /ws (A vs D Worlds)"]
    MAP["Dual-Ring Map + Alerts + Queue"]
  end

  CS & VS --> MUX --> BT --> SC --> TK
  BT & SC & VR --> RT
  BT & SC & RT & TK --> WS --> MAP
```

- **Pure Python Core (`src/ct/core`):** Zero Kafka or Condense dependencies.
- **Independent Simulator (`src/ct/sim`):** Never imports `src/ct/core`; exposes only observable events under Common Random Numbers keyed by `(seed, vehicle_id, attempt_no)`.
- **Condense Adapters (`src/ct/pipeline`):** Uses Fallback Ladder **Rung (c)** (`ct.events` multiplexed stream with `auniqueteamname_` ACL prefix).
- *Note: `docker-compose.yml` provides local Redpanda strictly for offline development and CI, **not** the submission pipeline.*

---

## 4. Quickstart & Run Steps

### Prerequisites
- Python 3.11+ (`pip install -e ".[dev]"`, `pip install confluent-kafka`)
- Node.js 20+ (for the `web/` dashboard)

### Run Tests & Offline Evaluation
```powershell
# Run full Python unit test suite (44 tests)
python -m pytest tests/ -v

# Run comparative evaluation suite (Dev Seeds 0-9)
$env:PYTHONPATH="src"; python src/ct/eval/harness.py
```

### Run Live Backend & Map UI (Dev Replay Mode)
Terminal 1 (FastAPI + WebSocket backend):
```powershell
$env:PYTHONPATH="src"
uvicorn ct.api.server:app --reload --port 8000
```

Terminal 2 (React + Vite + MapLibre GL frontend):
```powershell
cd web
npm install
npm run test
npm run dev
```
Open `http://localhost:5173`.

---

## 5. Measured Benchmark Results (Dev Seeds 0–9, Simulated)

> **PREREG Commit Hash:** `da38da9` | Detailed reports in [`docs/results/`](docs/results/).

### Comparative Baseline Performance (10 Dev Seeds Mean)

| Arm | Description | Wasted-Trip Rate | Wasted Minutes | Mean Time-to-Charge (min) | p90 Time-to-Charge (min) | False-Flag Rate |
|---|---|---|---|---|---|---|
| **A_reported** | Reported Status Baseline | 28.80% | 35.7 | 7.5 | 13.8 | 1.91% |
| **B_failcount** | Consecutive Fail Count ($k=2$) | 28.08% | 35.0 | 7.4 | 13.8 | 0.00% |
| **C_usagegap** | Usage Gap Anomaly ($M=1.5$) | 15.03% | 17.5 | 21.7 | 41.6 | 97.87% |
| **D_belief** | **Charger Truth (Proposed)** | **21.41%** | **24.5** | **8.1** | **14.9** | **0.00%** |

- **Paired Bootstrap 95% CI (D vs A Wasted-Trip Rate):** Mean $\Delta = -7.39\%$ ([-17.52%, +4.12%]); Arm D beats Arm A on **9 / 10 dev seeds**, with Seed 4 as a variance outlier where Arm A had 0 failures.

### Honest Losses (`docs/results/losses.md`)
- **Mean & p90 Time-to-Charge:** Arm A (7.5m / 13.8m) and Arm B (7.4m / 13.8m) beat Arm D (8.1m / 14.9m) because Arm D intentionally detours drivers around nearby suspicious chargers to farther verified units.
- **Wasted-Trip Rate vs Arm C:** Arm C ($M=1.5$) achieved 15.03% wasted trips only by falsely flagging **97.87%** of healthy connectors and funneling drivers into long queues (21.7m mean time-to-charge).

### Streaming Load & Resilience Measurements
- **Load Test (`scripts/load_test.py`):** Measured on `2026-11-29` (Windows 11, Python 3.13.15, single-process `BeliefTransformWrapper`). Highest tested rate staying under the `500.0 ms` p95 latency target: **5,000 events/sec** (`p50: 0.00 ms`, `p95: 1.00 ms`).
- **Producer-Kill Test (`scripts/kill_producer.sh`):** Stopping the producer mid-run after 4 consecutive failures (`p_start = 0.0388`) caused beliefs to decay smoothly toward the prior (`p_start = 0.5839` after 2h silence) without freezing or crashing.

---

## 6. Limitations

1. **Simulated Data:** All telemetry, vehicle arrivals, road graph travel times, and failure schedules are synthetic.
2. **Simplified Baselines:** Arms B and C are simplified reimplementations of failure-count and usage-gap heuristics, not proprietary commercial systems.
3. **Assumed Target:** The simulator's 71% first-attempt success calibration target is an empirical assumption adopted from US public charging studies.
4. **Unmeasured Priors:** HMM emission tables and transition rates in `src/ct/config.py` are starting priors from `docs/SPEC.md`, not fitted on real hardware logs.
5. **Statistical Power on Dev Seeds:** On $N=10$ dev seeds, the 95% paired bootstrap CI crosses zero due to Seed 4; evaluation seeds `100-119` remain frozen per `docs/PREREG.md`.

---

## 7. Prior Art

Charger reliability estimation and silent-failure detection have established prior art, which we acknowledge plainly:
- **Caltrans / UC Davis Silent-Failure Detection:** Usage-gap and anomaly detection for identifying non-reporting or silently broken public chargers.
- **Failed-Charge Scoring Patents:** Prior art scoring EVSE reliability from historical authorization and session telemetry.
- **TUM / BMW EV Infrastructure Studies:** Research on empirical charger uptime, derating, and driver routing behavior.
- **ChargerHelp Taxonomy:** Standardized fault classification distinguishing communication, hardware, and vehicle-side handshake failures.

---

## 8. Pre-Existing Work Disclosure & Licenses

- **Pre-existing work:** Offline schemas, simulator, estimator, baselines, and evaluation harness were prepared prior to the live build window; see [`docs/ORGANIZER_REPLY.md`](docs/ORGANIZER_REPLY.md) (or pending organizer confirmation). Condense pipeline adapters (`src/ct/pipeline/`), FastAPI backend (`src/ct/api/`), and React MapLibre UI (`web/`) were built during the hackathon window.
- **License:** MIT License.
