<p align="center">
  <img src="assets/solarskies-logo.svg" alt="SolarSkies logo: a sun rising over three lake layers in bronze, silver and gold" width="168">
</p>

<h1 align="center">SolarSkies</h1>

<p align="center">
  A PV data lakehouse, batch and stream:<br>
  live solar data and monthly history in Delta Lake, from bronze to gold.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white" alt="Python 3.13">
  <img src="https://img.shields.io/badge/Delta%20Lake-deltalake%201.6.6-00ADD4" alt="Delta Lake">
  <img src="https://img.shields.io/badge/DuckDB-2.0.0-FFF000?logo=duckdb&logoColor=black" alt="DuckDB 2.0.0">
  <img src="https://img.shields.io/badge/Redpanda-Kafka%20API-E2401B" alt="Redpanda">
  <img src="https://img.shields.io/badge/SeaweedFS-S3-2F855A" alt="SeaweedFS S3">
  <img src="https://img.shields.io/badge/Superset-dashboards-20A6C9?logo=apachesuperset&logoColor=white" alt="Apache Superset">
  <a href="https://github.com/ahmad-bensalah/SolarSkies/actions/workflows/ci.yml"><img src="https://github.com/ahmad-bensalah/SolarSkies/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/tests-130-2F855A?logo=pytest&logoColor=white" alt="130 tests">
</p>

<p align="center">
  <a href="#what-it-does">What it does</a>
  ·
  <a href="#architecture">Architecture</a>
  ·
  <a href="#medallion-layers">Layers</a>
  ·
  <a href="#the-six-delta-lake-demos">Demos</a>
  ·
  <a href="#business-questions">Questions</a>
  ·
  <a href="#local-setup">Local setup</a>
  ·
  <a href="#deliverables">Deliverables</a>
</p>

<br>

A small solar installation in Sfax, Tunisia reports its production every few
minutes. Eight months of hourly history sit in monthly files, next to the
weather. SolarSkies brings both into one Delta Lake, cleans them through
bronze, silver and gold, and answers one question: how much did the panels
produce, and how much should they have produced given the weather?

## What it does

1. **Stream:** a Python poller calls the Sungrow iSolarCloud OpenAPI every 5 minutes and publishes readings to Redpanda (topic `pv.raw`). A micro-batch writer appends them to `bronze/pv_live`; a message it cannot parse goes to the dead-letter topic `pv.dead`. Live readings then pass the same quality rules into `silver/pv_live` and reach Gold and the dashboard.
2. **Batch:** the monthly files `2026-01` to `2026-08` (hourly PV, weather and air quality) load into `bronze/pv_hourly`, one file per batch.
3. **Clean:** silver deduplicates, types and checks every row against 7 quality rules. Failed rows go to a quarantine table with the rules they broke. A batch with too many quarantined rows is held back from Gold, and the run fails.
4. **Aggregate:** gold holds three business marts (daily yield, weather vs. PV, performance ratio) and two live marts (hourly live readings, and one daily energy timeline for history and live).
5. **Analyse:** DuckDB answers 8 business questions in SQL, and Apache Superset shows them as a dashboard.
6. **Govern:** a lineage log, a quality log and an auto-generated catalog track every table, version and batch. CHECK constraints guard the Silver table, and a GDPR erasure command removes one day from every layer.

Everything runs on an 8 GB laptop with open-source tools only.

## Architecture

<p align="center">
  <img src="docs/architecture.png" alt="SolarSkies architecture: the iSolarCloud API and monthly files feed a Delta Lake on SeaweedFS through bronze, silver and gold, with quarantine, governance logs, DuckDB and Superset" width="900">
</p>

```mermaid
flowchart LR
    api["iSolarCloud OpenAPI<br/>REST, HTTPS"] -->|poll every 5 min| poll["Poller<br/>Python"]
    poll -->|produce| rp[["Redpanda<br/>topic pv.raw"]]
    rp -->|consume| mb["Micro-batch writer"]
    files["Monthly files<br/>2026-01..08"] -->|read| bl["Batch loader<br/>PyArrow"]
    mb -->|MERGE new readings| live[("Bronze<br/>pv_live")]
    mb -->|cannot parse| dlq[["Redpanda<br/>topic pv.dead"]]
    live -->|same rules| slive[("Silver<br/>pv_live")]
    bl -->|APPEND| bronze[("Bronze<br/>pv_hourly")]
    bronze -->|MERGE on id| silver[("Silver")]
    silver -->|rule fails| q[("Quarantine")]
    silver -->|quality gate,<br/>overwrite by month| gold[("Gold")]
    slive -->|hourly roll-up| gold
    gold --> duck["DuckDB SQL"]
    duck --> sup["Superset"]
```

All Delta tables live on SeaweedFS, an S3-compatible object store that runs in Docker.
The full design is in [architecture.md](architecture.md), and the editable diagram is
[docs/architecture.excalidraw](docs/architecture.excalidraw).

## Medallion layers

| Layer | Table | Content | Write mode |
|---|---|---|---|
| Bronze | `bronze/pv_hourly` | Raw monthly rows, with `_batch_id`, `_source_file`, `_ingested_at` | APPEND, one partition per batch (idempotent) |
| Bronze | `bronze/pv_live` | Raw live readings from Redpanda | MERGE on `(ps_key, device_time)`, so a replay adds 0 rows |
| Silver | `silver/pv_hourly` | Typed and deduplicated rows that pass every quality rule | MERGE on `(site_id, ts_utc)`, new rows only |
| Silver | `silver/quarantine` | Rows that fail a rule, with the list of failed rules | MERGE, new rows only |
| Silver | `silver/dim_site` | One row per plant: location, capacity, inverter | MERGE on `site_id` |
| Silver | `silver/pv_live`, `silver/quarantine_live` | Live readings that pass (or fail) the same rules | MERGE on `(site_id, ts_utc)`, new rows only |
| Gold | `gold/daily_yield`, `gold/weather_vs_pv`, `gold/performance_ratio` | Business marts | Overwrite by month, after the quality gate |
| Gold | `gold/live_hourly`, `gold/energy_daily` | Live readings per hour; one energy timeline with a `source` column | Overwrite, one commit |
| Governance | `governance/lineage`, `governance/lineage_stream`, `governance/quality`, `governance/catalog`, `governance/erasure_register` | Who wrote what, from which version; erasures | APPEND (catalog: overwrite) |

## The six Delta Lake demos

Each demo is one script with one test, and works on its own copy under `demo/`.

| # | Demo | What it shows |
|---|---|---|
| 1 | Schema evolution | The `PV_imputed` column arrives with the July batch |
| 2 | MERGE correction + audit | A bad reading is fixed, and the fix shows in the history |
| 3 | GDPR erasure + VACUUM | One day of indoor-sensor data is erased in every layer, its old files are vacuumed, and the request is logged |
| 4 | CHECK constraint | Negative PV power is rejected |
| 5 | Time travel | An older version of a table is read back, then restored |
| 6 | OPTIMIZE + Z-order | Small files are compacted and ordered by time |

```bash
uv run python -m solarskies.demos          # all six
```

## Business questions

DuckDB answers them on the Gold tables. The SQL is in [`sql/questions/`](sql/questions/),
and the answers are in [docs/questions.md](docs/questions.md).

| # | Question |
|---|---|
| Q1 | How much energy does the plant produce each month, and per kWp per day? |
| Q2 | What were the best and the worst production days of each month? |
| Q3 | At the same sunlight, how much output does heat cost? |
| Q4 | Do dusty days (high PM10) produce less for the same sunlight? |
| Q5 | How do rainy days compare with dry days of the same month? |
| Q6 | Which days lost production to an inverter outage or ran far below normal? |
| Q7 | How reliable is the data behind each month? |
| Q8 | How does the performance ratio change over the year? |

<p align="center">
  <img src="docs/dashboard.png" alt="SolarSkies Superset dashboard with monthly energy, daily yield and data quality charts" width="600">
</p>

## Stack

| Role | Tool |
|---|---|
| Storage | SeaweedFS 4.48 (S3 API, Docker) |
| Table format | Delta Lake through `deltalake` 1.6.6 |
| Processing | Python 3.13, PyArrow 26.0.1, DuckDB 2.0.0 |
| Stream buffer | Redpanda (Kafka API, no JVM) |
| Dashboards | Apache Superset with `duckdb-engine` |
| Packaging | `uv`, with a locked `uv.lock` |

## Local setup

```bash
git clone https://github.com/ahmad-bensalah/SolarSkies.git
cd SolarSkies
cp .env.example .env        # fill in the values (Windows: Copy-Item .env.example .env)
uv sync                     # Python 3.13 and the pinned stack
docker compose up -d        # SeaweedFS, S3 on 127.0.0.1:8333
```

Then run the pipeline:

```bash
uv run python -m solarskies.pipeline --reset   # bronze -> silver -> gold -> catalog
uv run python -m solarskies.demos              # the six Delta Lake demos
uv run python -m solarskies.analysis           # 8 questions -> docs/questions.md + DuckDB snapshot
uv run pytest                                  # 130 tests
uv run python -m solarskies.erasure 2026-05-12 --ticket GDPR-1 --dry-run   # GDPR erasure of one day
```

The pipeline holds back from Gold any batch with more than 20 % of its rows in quarantine and exits
with code 2 (`--max-quarantine-pct` changes the limit).

Optional profiles:

```bash
docker compose --profile stream up -d          # + Redpanda, then: scripts/stream.sh start
docker compose --profile dashboard up -d --build   # + Superset, then: uv run python -m solarskies.dashboard
```

## Operations

```bash
deploy/install-units.sh install    # timers: pipeline hourly, maintenance 03:30, health every 10 min
deploy/install-units.sh stream     # poller and writer as services that restart and survive a reboot
deploy/install-units.sh status     # = systemctl --user list-timers 'solarskies-*' + the services
journalctl --user -u solarskies-pipeline -o cat | jq .   # JSON logs, one run_id per run
```

- **One batch writer at a time.** The pipeline, the maintenance job and the erasure share a file lock
  (`data/.batch.lock`). The stream writer compacts its own tables once a day.
- **Maintenance.** `python -m solarskies.maintenance` compacts and vacuums the batch tables (7-day retention).
- **Health.** `python -m solarskies.health` checks live data age (in daylight), consumer lag, dead letters,
  the age of the last batch and the quarantine rate, appends the result to `governance/health`, exits 1 on
  an alert, and posts the alerts to `NTFY_URL` when it is set.
- **Logs.** `SOLARSKIES_LOG_FORMAT=json` gives one JSON line per message; the pipeline's `run_id` is the same
  in the logs and in `governance/lineage`.
- **Incremental and atomic.** Silver reads only the new Bronze partitions (plus the batch before, for the rain
  lag). Silver has the Change Data Feed on, so Gold rebuilds every month whose rows changed (corrections and
  erasures included), in one commit per mart.
- **Lineage export.** `python -m solarskies.openlineage` writes OpenLineage run events, or sends them to
  Marquez when `OPENLINEAGE_URL` is set.
- **Panel geometry.** Set `PANEL_TILT_DEG` and `PANEL_AZIMUTH_DEG` and the performance ratio mart also gives
  `pr_poa`, against the radiation on the panel plane.

Credentials are read from `.env` only, and `.env` is never committed.
The data files are not in the repository: [deliverables/DATA.md](deliverables/DATA.md)
explains how to request them and where to put them. Without them, the tests that need
the data are skipped. To run everything on generated data of the same shape (this is what CI does):

```bash
uv run python scripts/make_synthetic_data.py data/synthetic
SOLARSKIES_RAW_DIR=data/synthetic SOLARSKIES_SYNTHETIC=1 uv run pytest
```

## Repository

| Path | Content |
|---|---|
| `src/solarskies/` | The pipeline: `bronze`, `silver`, `silver_live`, `gold`, `governance`, `erasure`, `analysis`, `pipeline`, `dashboard`, `maintenance`, `health`, `lock`, `logs`, `solar`, `openlineage`, `stream/`, `demos/` |
| `sql/questions/` | The 8 business questions in SQL |
| `tests/` | 130 tests, one suite per task; `-m infra` tests skip when SeaweedFS is not reachable, `-m realdata` tests check values of the real files |
| `.github/workflows/` | CI: lint and unit tests, then the pipeline on SeaweedFS and Redpanda with synthetic data |
| `docker-compose.yml`, `docker/` | SeaweedFS, Redpanda, Superset |
| `deploy/` | systemd user units (timers for the batch jobs, services for the stream) and their installer |
| `docs/` | Architecture, data dictionary, catalog, answers, install guide |
| `scripts/` | Live stream runner, API checks, and the scripts that rebuild the slides, the video and the guide |
| `deliverables/` | The three submitted deliverables |

## Deliverables

| # | Deliverable | File |
|---|---|---|
| 1 | Installation guide (PDF, 7 pages, Linux / macOS and Windows) | [deliverables/1-installation-guide.pdf](deliverables/1-installation-guide.pdf) |
| 2 | Presentation (20 slides + 3 annexes) | [deliverables/2-presentation.pdf](deliverables/2-presentation.pdf) |
| 3 | Demonstration video (5:00, narrated) | [deliverables/3-demo-video.mp4](deliverables/3-demo-video.mp4) |

## Context

SolarSkies is the data lakehouse project of the Big Data course (third year of
the engineering cycle in Data Engineering, Faculty of Sciences of Sfax),
by Mohamed Yassine Abid and Ahmed Bensalah.
