# Condense Reconnaissance & Architecture Notes (Prompt 0)

**Date:** 2026-11-29  
**Workspace:** `AUniqueteamname` (`app.condense.io/pipelines`)  
**Platform Release:** Condense Core Release v3.0.0 (Build Nov 2026, `centralindia`)  
**Kafka Cluster:** `Hackathon` (`20.219.168.118:9093`)

---

## 1. Questions & Empirical Reconnaissance

### 1. Which languages or tools can a Condense transform use?
- **Evidence:** Condense Applications Wizard (`app.condense.io/pipelines` -> *Applications* -> `+ Create Application`).
- **Supported Runtimes:** **Python**, JavaScript, C, C++, Java, Go, Rust, Plain.
- **Selection for Charger Truth:** **Python** (allows direct invocation of `src/ct/core` pure Python logic).

### 2. Can a transform keep per-key state (keyed by `connector_id`)? How is it stored, and does it survive redeploys?
- **Evidence:** Condense Application templates / Vapr runner specifications.
- **Status:** **unknown** whether Condense provides managed durable RocksDB state per key or if Python application instances maintain in-process memory state.
- **Design Strategy:** The Python transform maintains in-memory state in the `HMMBeliefEstimator` dictionary keyed by `connector_id`. For persistence across restarts, state can be snapshot to a compacted topic `auniqueteamname_connector.belief.state`.

### 3. How are topics created, and how are partitions and message keys set?
- **Evidence:** Condense Kafka Management UI (`Kafka Topics` tab) & ACL table.
- **Creation Mechanism:** Topics can be created via the web UI (`+ Create Topic` / `Bulk create`) or via Kafka AdminClient (`CreateTopicsRequest`).
- **MANDATORY ACL CONSTRAINT:**
  - The cluster enforces strict prefix-pattern ACLs:
  - **Allowed Topic Resource:** `auniqueteamname_` (Pattern: `PREFIXED`, Permissions: `ALL`, `READ`, `WRITE`, `DELETE`, `DESCRIBE`, `DESCRIBE_CONFIGS`).
  - **Allowed Consumer Group Resource:** `auniqueteamname_` (Pattern: `PREFIXED`, Permissions: `ALL`).
  - *Any topic or group name lacking `auniqueteamname_` will be rejected by Kafka with `TopicAuthorizationException`.*
- **Keys & Partitioning:** Standard Kafka record keys are used. Messages are keyed by `connector_id` (or `vehicle_id` for routing requests) to guarantee per-connector strict partition ordering.

### 4. How do external programs produce to and consume from Condense topics? Which auth is used? Where do credentials come from?
- **Evidence:** Condense Kafka Management -> `Connection details`.
- **Bootstrap URL:** `20.219.168.118:9093`
- **Security Protocol:** `SASL_PLAINTEXT`
- **SASL Mechanism:** `SCRAM-SHA-512`
- **Username:** `auniqueteamname`
- **Password:** `<set via CT_KAFKA_PASSWORD env var; see Condense UI Connection Details>`
- **Client Configuration:**
  ```python
  import os
  kafka_config = {
      'bootstrap.servers': '20.219.168.118:9093',
      'security.protocol': 'SASL_PLAINTEXT',
      'sasl.mechanism': 'SCRAM-SHA-512',
      'sasl.username': 'auniqueteamname',
      'sasl.password': os.environ.get('CT_KAFKA_PASSWORD', ''),
      'group.id': 'auniqueteamname_pipeline_group',
      'auto.offset.reset': 'earliest',
  }
  ```

### 5. Throughput or rate limits on the shared cluster.
- **Evidence:** Dashboard metrics / monitoring.
- **Status:** **unknown** (no quota visible on connection card; cluster replication is reported "Healthy").

### 6. Windowing and event-time support. How is late data handled?
- **Evidence:** Condense Core specs.
- **Status:** **unknown** at platform native level; our core logic in `src/ct/core/scan.py` implements event-time sliding windows ($15, 30, 60, 120\,\text{min}$) and discards events older than $120\,\text{min}$ ($60\,\text{s}$ tolerance).

### 7. Can one transform read two topics and join them?
- **Evidence:** Multi-topic subscription support in Python Kafka consumers vs. single-stream transform contract.
- **Status:** **unknown** whether Condense's visual pipeline editor allows 2-input transforms.
- **Resolution:** If 2-stream joins are not supported in the UI, we fall back to Rung **(c)** (merging both streams into `auniqueteamname_ct.events`).

### 8. How is a pipeline deployed and redeployed? How are logs and metrics viewed?
- **Evidence:** `app.condense.io/pipelines` -> *Applications* -> `In Drafts` / `Published`.
- **Deployment:** Applications are configured and deployed through the Applications interface. Logs and stream health are monitored under the *Monitoring* and *Messaging* tabs.

### 9. Formats and fields of the starter-kit sample telemetry.
- **Evidence:** `src/ct/schemas.py` and `docs/SPEC.md`.
- **Topics & Schemas:**
  - `auniqueteamname_charger.status` -> `ChargerStatusEvent` (JSON)
  - `auniqueteamname_vehicle.session` -> `VehicleSessionEvent` (JSON)
  - `auniqueteamname_vehicle.request` -> `VehicleRequestEvent` (JSON)
  - `auniqueteamname_connector.belief` -> `ConnectorBeliefEvent` (JSON)
  - `auniqueteamname_cluster.alert` -> `ClusterAlertEvent` (JSON)
  - `auniqueteamname_route.decision` -> `RouteDecisionEvent` (JSON)
  - `auniqueteamname_ops.ticket` -> `OpsTicketEvent` (JSON)

---

## 2. Riskiest Assumptions (Ranked)

1. **Risk 1: External Broker Network Reachability (`20.219.168.118:9093`) [HIGH]**
   - *Assumption:* External dev machines can directly dial `20.219.168.118:9093` over the internet via `SASL_PLAINTEXT`.
   - *Risk:* Azure NSG / firewall may block external inbound connections unless our IP is allowlisted or traffic runs inside Condense Applications.
   - *Test (<30 min):* Verify whether Condense UI has an "IP Allowlist" setting, or run a test consumer inside a Condense Python Application.
2. **Risk 2: Multi-Stream Join in a Single Transform [MEDIUM]**
   - *Assumption:* One transform can consume both `charger.status` and `vehicle.session` to update connector belief.
   - *Risk:* If a transform only takes 1 input topic, belief cannot update on both streams without an intermediate multiplexer.
   - *Test (<30 min):* Check Condense Application input topic selection: does it allow multiple input topics? If not, employ Fallback Ladder Rung (c).
3. **Risk 3: Per-Key State Retention across Transform Redeploys [LOW]**
   - *Assumption:* In-memory HMM state is sufficient for live streaming, and replaying recent logs restores state on redeploy.
   - *Test (<30 min):* Run producer kill test (`scripts/kill_producer.sh`) and verify belief decay towards prior rather than crash.

---

## 3. Proposed Adapter Interface (`src/ct/pipeline/`)

```python
def make_kafka_producer(config: Config) -> confluent_kafka.Producer:
    """Create authenticated Kafka producer respecting auniqueteamname_ prefix."""
    ...

def make_kafka_consumer(topics: List[str], group_id: str, config: Config) -> confluent_kafka.Consumer:
    """Create authenticated Kafka consumer with SCRAM-SHA-512."""
    ...

def process_belief_event(raw_json: str, estimator: HMMBeliefEstimator) -> Optional[ConnectorBeliefEvent]:
    """Pure transform wrapper: maps JSON payload to schema, updates estimator, returns belief."""
    ...

def process_scan_event(raw_json: str, scanner: KulldorffClusterScanner) -> List[ClusterAlertEvent]:
    """Pure transform wrapper: records session in scanner, evaluates alerts."""
    ...

def process_route_request(raw_json: str, router: ExpectedTimeRouter) -> RouteDecisionEvent:
    """Pure transform wrapper: calculates optimal connector from request + active beliefs."""
    ...
```

---

## 4. Fallback Ladder Rung Selection

We adopt **Rung (c)** as our primary design, with clean upward compatibility to **Rung (a)**:
- **Rung (c):** Both `charger.status` and `vehicle.session` are produced with their topic prefixes and can also be merged into `auniqueteamname_ct.events` (keyed by `connector_id` with a `kind` field). A single stateful Python transform processes `ct.events` and emits `auniqueteamname_connector.belief`.
- If the Condense Python Application runtime allows subscribing to multiple topics (`[auniqueteamname_charger.status, auniqueteamname_vehicle.session]`), we run **Rung (a)** directly without needing the multiplexed topic.
