# Discord / Social Post Draft

We built **Charger Truth** for Configure 2026 (Condense x Bosch MPS)!

Public EV chargers often report `AVAILABLE` on heartbeats while silently failing when drivers plug in. Instead of trusting charger firmware alone, Charger Truth fuses unreliable heartbeats with independent vehicle-side session outcomes using:
- A streaming 4-state HMM belief filter with exponential forgetting & group pooling
- A prospective Kulldorff space-time scan that catches correlated site, operator, and firmware outages and emits grouped repair tickets
- Closed-loop 1-step lookahead routing + a live side-by-side A/B MapLibre dashboard

On 10 simulated dev seeds under Common Random Numbers, belief-based routing cut mean wasted-trip rate from **28.80%** (reported status) to **21.41%** (winning 9/10 seeds; 95% bootstrap CI crosses zero due to Seed 4), while processing up to **5,000 events/sec** under 500ms p95 transform latency.

*All telemetry and benchmarks are strictly simulated.* Check out the code and honest results/losses log: https://github.com/PunitRaveendran/Configure_EV
