# Charger Truth: Condense Deployment Guide (`docs/DEPLOY.md`)

> **Notice:** All telemetry is strictly **SIMULATED**.  
> **Target Environment:** Condense Core Release v3.0.0 (`app.condense.io`, Workspace `AUniqueteamname`, Cluster `Hackathon`).

---

## 1. Prerequisites & Cluster Credentials

1. Set the Kafka password environment variable (never commit credentials to git):
   ```powershell
   $env:CT_KAFKA_PASSWORD="<your-condense-scram-password>"
   ```
2. Install dependencies including `confluent-kafka`:
   ```powershell
   pip install -e ".[dev]"
   pip install confluent-kafka
   ```

---

## 2. Mandatory Cluster ACL Prefix (`auniqueteamname_`)

The `Hackathon` Kafka cluster (`20.219.168.118:9093`) enforces strict `PREFIXED` ACLs:
- **Security Protocol:** `SASL_PLAINTEXT`
- **SASL Mechanism:** `SCRAM-SHA-512`
- **Username:** `auniqueteamname`
- **Required Prefix:** Every topic and consumer group **must** begin with `auniqueteamname_`:
  - `auniqueteamname_charger.status`
  - `auniqueteamname_vehicle.session`
  - `auniqueteamname_vehicle.request`
  - `auniqueteamname_ct.events` (Fallback Ladder Rung (c) multiplexed stream)
  - `auniqueteamname_connector.belief`
  - `auniqueteamname_cluster.alert`
  - `auniqueteamname_route.decision`
  - `auniqueteamname_ops.ticket`

---

## 3. Deploying on Condense Applications

1. **Create Topics:**  
   In Condense *Kafka Management -> Topics*, click `+ Create Topic` (or run `ensure_topics_exist(Config())` from inside the Condense environment) for the prefixed topics above.
2. **Deploy Python Transform Application:**  
   In *Applications -> + Create Application -> Python*:
   - Use `src/ct/pipeline/transforms.py` (`BeliefTransformWrapper`, `ScanTransformWrapper`, `RouteTransformWrapper`, `TicketTransformWrapper`).
   - Subscribe to `auniqueteamname_ct.events` (Rung c) or both `auniqueteamname_charger.status` and `auniqueteamname_vehicle.session` (Rung a).
   - Emit to `auniqueteamname_connector.belief`, `auniqueteamname_cluster.alert`, `auniqueteamname_route.decision`, and `auniqueteamname_ops.ticket`.
3. **Verify Producer-Kill Resilience:**
   ```bash
   bash scripts/kill_producer.sh
   ```

---

## 4. Local Development Only (Docker Redpanda)

For offline development and CI when Condense cluster access is unavailable:
```bash
docker compose up -d
# Connect using local_bootstrap="localhost:19092", use_prefix=False
```
*Note: Local Redpanda is strictly for development and CI, not the submission pipeline.*
