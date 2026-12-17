---
title: "SolarSkies: installation and operation guide"
subtitle: "PV data lakehouse on SeaweedFS, Delta Lake and DuckDB"
date: "December 2026"
---

# 1. Purpose

SolarSkies stores and refines the production data of a 1 kWp photovoltaic plant at the Faculty of
Sciences of Sfax, together with on-site weather and air-quality measurements. It answers one question:

> How can the plant's production be monitored and explained from live and historical data, reliably,
> with every change versioned and auditable?

Two inputs feed the lakehouse:

* **Batch:** 8 monthly files (January–August 2026), one row per hour, 25–26 columns.
* **Stream:** the Sungrow iSolarCloud OpenAPI, polled every 5 minutes for the microinverter's readings.

# 2. Architecture

![Architecture](architecture.png)

| Layer | Tool | Version | Role |
|---|---|---|---|
| Object storage | SeaweedFS (Docker) | 4.48 | S3-compatible store for every table |
| Table format | Delta Lake (`deltalake`, delta-rs) | 1.6.6 | ACID commits, history, MERGE, constraints, VACUUM, OPTIMIZE |
| Columnar memory | PyArrow | 26.0.1 | Typed reading of the CSV batches, exchange format |
| SQL engine | DuckDB | 2.0.0 | Silver cleaning, Gold marts, business questions |
| Stream buffer | Redpanda (Docker) | latest | Kafka-compatible topic `pv.raw`, no JVM |
| Dashboards | Apache Superset + duckdb-engine | latest (DuckDB 1.5.6 client) | Charts on the Gold tables |
| Language | Python (uv) | 3.13 | All pipeline code |

Constraints respected: 100 % open source, runs on an 8 GB laptop.

# 3. Requirements

| Item | Version tested | Notes |
|---|---|---|
| Operating system | Ubuntu 26.04.1 LTS (tested); Windows 10/11 and macOS with the commands below | 8 GB RAM is enough |
| Docker | Docker Engine 29.10 / Docker Desktop, Compose v2 (v5.8.1 tested) | runs SeaweedFS, Redpanda, Superset |
| uv | 0.13 (0.13.14 tested) | installs Python and the libraries |
| Python | 3.13 (installed by uv; 3.11–3.13 supported) | |
| Libraries | deltalake 1.6.6, duckdb 2.0.0, pyarrow 26.0.1 | pinned in `uv.lock` |
| Git | any recent version | |
| Disk | about 3 GB for the images | |

Install uv. Every command in this guide is given for both shells when they differ: **Linux / macOS**
(bash) and **Windows** (PowerShell). Commands that start with `uv run` or `docker` are the same on both.

```bash
# Linux / macOS
curl -LsSf https://astral.sh/uv/install.sh | sh
```

```powershell
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On Windows, install Docker Desktop with the WSL 2 backend and start it before section 4.3.

# 4. Installation

## 4.1 Get the code and the secrets file

```bash
# Linux / macOS
git clone https://github.com/MohamedYassineAbid/SolarSkies.git
cd SolarSkies
cp .env.example .env
```

```powershell
# Windows (PowerShell)
git clone https://github.com/MohamedYassineAbid/SolarSkies.git
cd SolarSkies
Copy-Item .env.example .env
```

Fill `.env`. Every value is local to your machine; the file is gitignored.

| Variable | Value |
|---|---|
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | any long random strings: `openssl rand -hex 24` (Linux / macOS) or `[guid]::NewGuid().ToString('N')` (PowerShell) |
| `SUNGROW_APPKEY`, `SUNGROW_ACCESS_KEY` | from the iSolarCloud developer portal (application) |
| `SUNGROW_USER_ACCOUNT`, `SUNGROW_USER_PASSWORD` | iSolarCloud account |
| `SUPERSET_SECRET_KEY`, `SUPERSET_ADMIN_PASSWORD` | random strings |

## 4.2 Python environment

```bash
uv sync              # same command on Linux, macOS and Windows
```

This creates `.venv` with the exact versions from `uv.lock` (`deltalake==1.6.6`, `duckdb==2.0.0`,
`pyarrow==26.0.1`).

## 4.3 Storage

```bash
docker compose up -d
docker compose ps          # solarskies-seaweedfs ... (healthy)
```

SeaweedFS exposes S3 on `127.0.0.1:8333` and its master UI on `127.0.0.1:9333`. The bucket
`solarskies` is created on first use.

## 4.4 Source data

Copy the monthly files (they are not in git: the plant data is not public):

```
data/raw/before_ays/merged_2026-01.csv ... merged_2026-08.csv
data/raw/after_ays/merged_2026-01.csv  ... merged_2026-08.csv
```

```bash
# Linux / macOS: from the folder that holds the two sets of files
mkdir -p data/raw && cp -r /path/to/before_ays /path/to/after_ays data/raw/
```

```powershell
# Windows (PowerShell)
New-Item -ItemType Directory -Force data\raw
Copy-Item -Recurse C:\path\to\before_ays, C:\path\to\after_ays data\raw\
```

Batches 2026-01 to 2026-06 are read from `before_ays` (schema v1) and 2026-07 to 2026-08 from
`after_ays` (schema v2, adds `PV_imputed`). The values for January–June are identical in both sets.

## 4.5 Check the installation

```bash
uv run pytest tests/test_s3_roundtrip.py tests/test_sources.py
```

All tests must pass before going further.

# 5. Running the pipeline

```bash
uv run python -m solarskies.pipeline --reset
```

| Step | What happens | Write mode |
|---|---|---|
| Bronze | each monthly file becomes one partition `_batch_id`, with `_source_file`, `_ingested_at`, `_schema_version`, `_site_id` | APPEND (a batch already loaded is skipped) |
| Silver | reads only the new Bronze partitions (+ the batch before); typing, UTC timestamps, night PV filled with 0, hourly rain derived; 7 quality rules; reference dimension `silver/dim_site`; Change Data Feed on | MERGE on `site_id + ts_utc`, new rows only |
| Quarantine | rows failing any rule, with the rule names | MERGE, new rows only |
| Gold | `daily_yield`, `weather_vs_pv`, `performance_ratio` computed in DuckDB, for every month whose Silver rows changed (from the Change Data Feed) | one overwrite commit per mart, for all those months |
| Governance | lineage (source@version → target@version), quality counts, catalog | APPEND / overwrite |

Run it again without `--reset`: every batch is reported as `skipped` and no table version changes.

## 5.0 Running it on a schedule

The `deploy/` folder holds systemd user units. Install them once:

```bash
deploy/install-units.sh install          # pipeline hourly, maintenance at 03:30, health every 10 minutes
deploy/install-units.sh stream           # optional: poller + writer, restarted on failure
sudo loginctl enable-linger "$USER"      # run them without an open session and after a reboot
systemctl --user list-timers 'solarskies-*'
journalctl --user -u solarskies-pipeline -o cat   # JSON logs, each line with the run_id
```

The pipeline, the maintenance job and the erasure take the same lock file (`data/.batch.lock`), so
they never write the same tables at the same time. The health check posts its alerts to `NTFY_URL`.
`deploy/install-units.sh uninstall` removes everything.

## 5.1 Quality rules (Silver)

| Rule | Fails when | Rows (Jan–Aug) |
|---|---|---|
| `pv_missing_daylight` | PV reading missing while radiation > 50 W/m² | 61 |
| `pv_power_inconsistent` | V × I differs from reported power by > 10 % | 36 |
| `rain_out_of_range` | derived hourly rain > 100 mm | 3 |
| `pv_without_sun` | PV > 5 W with zero radiation | 1 |
| `pv_out_of_range` | PV < 0 or > 110 % of capacity | 0 |
| `pv_sum_mismatch` | PV1 + PV2 ≠ total (± 1 W) | 0 |
| `weather_out_of_range` | temperature, humidity, pressure or radiation outside physical range | 0 |

# 6. The six Delta Lake demos

```bash
uv run python -m solarskies.demos        # all six, or: uv run python -m solarskies.demos 3
```

| # | Demo | Shows |
|---|---|---|
| 1 | Schema evolution | appending batch 2026-07 fails without `schema_mode="merge"`; with it, `PV_imputed` is added and older rows read null |
| 2 | Correction by MERGE + audit | a correction batch is appended to Bronze, MERGEd into Silver (reason and ticket in the history) and April's Gold energy is compared before and after by time travel |
| 3 | GDPR erasure + VACUUM | one day deleted from Bronze, Silver and Gold; time travel still reads it until VACUUM (retention 0 h) removes the files; each erasure is logged in `demo/erasure_register` |
| 4 | CHECK constraint | `pv_total_w >= 0` rejects a negative reading without creating a version |
| 5 | History / time travel | read by version and by timestamp, then RESTORE to version 0 |
| 6 | OPTIMIZE + Z-order | 30 micro-batches (32 files) compacted to 3 files, Z-ordered by time and radiation, same data |

# 7. Analysis and dashboards

```bash
uv run python -m solarskies.analysis
```

Runs the 8 SQL files in `sql/questions/` on the Gold tables, writes the answers to
`docs/questions.md`, and publishes a DuckDB snapshot `data/solarskies.duckdb` for Superset.

```bash
docker compose --profile dashboard up -d --build
uv run python -m solarskies.dashboard
```

Open the printed URL (http://127.0.0.1:8088), log in as `admin` with `SUPERSET_ADMIN_PASSWORD`, and
open the dashboard *SolarSkies: PV production*. Superset opens the DuckDB file read-only, so the
pipeline and the dashboards never lock each other. The Superset image runs Python 3.10, which DuckDB
2.0 does not support, so Superset uses a DuckDB 1.5.6 client and the pipeline writes the snapshot in
the v1.1 storage format.

# 8. Live stream

```bash
docker compose --profile stream up -d
uv run python -m solarskies.stream.poller      # every SUNGROW_POLL_SECONDS (300)
uv run python -m solarskies.stream.writer      # one micro-batch every 300 s
```

Run the poller and the writer in two terminals (the same on Windows). On Linux, `scripts/stream.sh start`
runs both in the background.

* The poller logs in, reuses the token, and logs in again once if the token has expired.
* A reading is published only when the device reports a new `device_time` (nothing at night).
* The writer inserts only new `(ps_key, device_time)` pairs into `bronze/pv_live` and commits the
  Kafka offsets after the Delta commit: replaying the topic adds no rows.

# 9. Tests

```bash
uv run pytest                  # 110 tests, about 30 s; without SeaweedFS the infra tests skip (3 need Superset)
uv run pytest -m "not infra"   # tests that need no Docker
```

Each task has its own suite (`tests/`): schema and counts, Bronze idempotency, one test per quality
rule, MERGE replay, Gold reconciliation, `test_demo_1` to `test_demo_6`, catalog completeness,
question answers, token refresh and stream replay. Tests use `s3://solarskies/_test/` and clean it up.

# 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `S3_ACCESS_KEY is not set` | `.env` missing or incomplete: copy `.env.example` and fill it |
| Windows: `docker` not found or cannot connect | start Docker Desktop and wait until it reports *Engine running* |
| Windows: scripts are blocked | run PowerShell as your user with `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Tests fail with connection errors | `docker compose up -d`, wait for `healthy` |
| `data/raw not present` (skipped tests) | copy the monthly CSV files (section 4.4) |
| Superset charts empty | run `solarskies.analysis` first, then refresh the dashboard |
| Poller publishes nothing | normal at night: the microinverter is offline after sunset |
| `login failed` from the poller | check the four `SUNGROW_*` values in `.env` |
