# Charger Truth: 3-Minute Demo Script (`docs/DEMO.md`)

> **Mandatory Reminder:** State clearly at the start that **all data shown is SIMULATED**.

---

### 0:00 – 0:30 | The Problem (Silent Dead-Ends)
- **Say:** "EV drivers check an app, see a charger marked `AVAILABLE`, drive 10 minutes, plug in, and hit a handshake timeout. The charger keeps broadcasting `AVAILABLE` to the next driver."
- **Show:** Point to the permanent **`SIMULATED DATA`** banner at the top of the UI and the **Dual-Ring Map** of Chennai.
- **Explain:** "Each site has two rings: the **outer ring** is what the charger *claims* (reported status + stroke pattern), and the **inner core** is what our streaming HMM *believes* from vehicle session outcomes."

### 0:30 – 1:15 | Live Disagreement & Fault Injection
- **Action:** Click **`Inject Firmware Bug`** (or **`Inject Site Outage`**) in the top control bar. Set acceleration to `20x`.
- **Show:**
  1. Watch affected sites keep a **green solid outer ring** (`AVAILABLE`), while their **inner core flips to a red X** (`p_start < 0.40`).
  2. Click one of the disagreeing sites to open the **Connector Inspector**: show the evidence timeline (heartbeats saying `AVAILABLE` right alongside `SESSION: TIMEOUT`) and the plain-English route decision reason string.

### 1:15 – 2:00 | Cluster Alert, Grouped Ticket & Live A vs D Counters
- **Show:**
  1. Point to the **Cluster Alert Feed**: the Kulldorff space-time scan catches the correlated firmware burst across multiple sites and raises a single **Cluster Alert** (`[FIRMWARE] fw_v1`, LLR, window).
  2. Point to the **Ranked Repair Queue**: instead of spamming 50 separate alerts, it emits **one grouped repair ticket** prioritized by `(1 - p) * demand`, complete with a `[Heuristic]` first-check hint.
  3. Point to the **A vs D Live Counters** and **Pipeline Latency Gauge**: Arm A (Reported) keeps sending drivers into the dead-end, accumulating wasted trips and wasted minutes, while Arm D (Belief) detours around the fault in real time with sub-10ms transform latency.

### 2:00 – 2:45 | Quantitative Results & Honest Losses
- **Show:** Switch briefly to `docs/results/dev_seed_summary.md` and `docs/results/losses.md`.
- **Say:** "Across 10 simulated dev seeds under Common Random Numbers, Arm D reduces wasted trips on 9 out of 10 seeds (mean 21.41% vs 28.80% for Reported). We also report our losses honestly: Arm D's mean time-to-charge is 0.6 minutes higher because it detours drivers away from closer suspicious chargers, and on 10 seeds our bootstrap CI crosses zero due to Seed 4."

### 2:45 – 3:00 | Limits & Condense Integration
- **Say:** "All data is simulated, our priors are starting assumptions rather than field measurements, and Baselines B and C are simplified reimplementations. Our pipeline adapters run in pure Python on Condense topics with `auniqueteamname_` ACL isolation. Thank you!"
