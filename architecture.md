# SolarSkies: architecture

![SolarSkies architecture](docs/architecture.png)

Editable source: [docs/architecture.excalidraw](docs/architecture.excalidraw). To edit it, open it at excalidraw.com, then use Menu → Open.

## 1. In one line

Live PV data from the iSolarCloud API and 8 monthly history files land in a **Delta Lake** on **SeaweedFS**. They are cleaned through **Bronze → Silver → Gold**, then queried with **DuckDB** and shown in **Superset** dashboards.

## 2. Data flow

```mermaid
flowchart LR
    api["iSolarCloud OpenAPI<br/>REST, HTTPS"] -->|poll every 5 min| poll["Poller<br/>Python requests"]
    poll -->|produce| rp[["Redpanda<br/>topic pv.raw"]]
    rp -->|consume| mb["Micro-batch writer<br/>Python"]
    files["Monthly files<br/>2026-01..08"] -->|read| bl["Batch loader<br/>PyArrow"]
    mb -->|APPEND| bronze[("Bronze")]
    bl -->|APPEND| bronze
    bronze -->|MERGE on id| silver[("Silver")]
    silver -->|rule fails| q[("Quarantine")]
    silver -->|overwrite by partition| gold[("Gold")]
    gold --> duck["DuckDB SQL"]
    duck --> sup["Superset<br/>dashboards"]
```

## 3. Components

| Layer | Tool | Role |
|---|---|---|
| Live source | iSolarCloud OpenAPI (REST) | Real-time PV inverter data |
| History source | `merged_2026-01` … `2026-08` (after AYS) | 8 monthly batches with hourly PV, weather and air quality |
| Stream: pull | Python `requests` | Login, get a token, poll real-time data |
| Stream: buffer | Redpanda | Kafka-compatible topic `pv.raw`, needs no JVM |
| Stream: write | Python micro-batch writer | Flushes to Bronze every N minutes |
| Batch | Python + PyArrow | 1 file = 1 batch → Bronze |
| Storage | SeaweedFS 4.48 (Docker) | S3-compatible object store |
| Table format | Delta Lake (`deltalake` 1.6.6) | ACID, history, MERGE, VACUUM, OPTIMIZE |
| Transform | Python + deltalake, DuckDB 2.0.0 | Bronze→Silver (Python), Silver→Gold (DuckDB SQL) |
| Analysis | DuckDB 2.0.0 | 6–8 business questions on Gold |
| Dashboards | Apache Superset + `duckdb-engine` | Charts for the PV decisions |

## 4. Live API sequence (stream path)

```mermaid
sequenceDiagram
    participant P as Poller
    participant A as iSolarCloud API
    participant R as Redpanda
    P->>A: POST /openapi/login (appkey, account)
    A-->>P: token
    P->>A: getPowerStationList → ps_id
    P->>A: getDeviceList(ps_id) → ps_key
    loop every 5 min
        P->>A: getPVInverterRealTimeData(ps_key, point ids)
        A-->>P: readings
        P->>R: publish to pv.raw
    end
    Note over P,A: when the token expires: log in again
```

Credentials (appkey, access key, account, password) are read from `.env` only. See `.env.example`.

## 5. Medallion layers

| Layer | Content | Write mode | Key columns |
|---|---|---|---|
| Bronze | Raw rows, as received | APPEND | `_batch_id`, `_source_file`, `_ingested_at` |
| Silver | Typed, deduplicated, 5+ quality rules | MERGE on technical id (new rows only) | technical id, timestamp |
| Quarantine | Rows that fail a rule + the reason | APPEND | rule, `_batch_id` |
| Gold | 3+ marts: daily yield, weather vs production, performance ratio | overwrite by partition | date / month |

## 6. Governance

| Log | Fed by | Holds |
|---|---|---|
| Lineage log | Bronze | table, Delta version, batch |
| Quality log | Silver / Quarantine | rule, row count, batch |
| Auto catalog | all layers | every table + schema |

## 7. The six Delta Lake demos

| # | Demo | Data used |
|---|---|---|
| 1 | Schema evolution | `PV_imputed` column added by the after-AYS files |
| 2 | MERGE correction + audit | fix a bad reading, then show it in history |
| 3 | GDPR erasure + VACUUM | delete a row, then VACUUM the old files |
| 4 | CHECK constraint | reject negative PV power |
| 5 | History / time travel | read an older version of a table |
| 6 | OPTIMIZE + Z-order | compact Silver, Z-order by time |

## 8. Why these choices

| Choice | Reason |
|---|---|
| No Spark, no Kafka | The brief rules out Java and Spark. Kafka runs on the JVM. |
| Redpanda | Keeps a real stream with a Kafka API and no Java (to confirm, see `plan.md`) |
| REST API, not MQTT | `script.py` uses the REST OpenAPI, which needs no RSA key or decryption |
| Superset | Open source and Python-based, reads DuckDB through `duckdb-engine` |
| SeaweedFS + Delta | Required by the brief, runs on an 8 GB laptop |
