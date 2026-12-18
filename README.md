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
  <img src="https://img.shields.io/badge/SeaweedFS-S3-0A6FD6?logo=data%3Aimage%2Fpng%3Bbase64%2CiVBORw0KGgoAAAANSUhEUgAAACgAAAAoCAMAAAC7IEhfAAAAwFBMVEUBaMcBV7IDdNUATKQBRpwFY7sCfOEThcxw5PM0ptdUx%2Bds1u%2F7%2FP4nh8uO6PUQc70ol9ICguta1OxCtd0AAABnxekZldRHqdxWuOOL2fEAXcKl6%2FcAVaodpdw3ueNYl9Srx%2BW71OwARJoBRpwAXrgAXboAYr0BZMMBg%2Bsgarg4fcQ9wuhGicyMuOGa9fkARpoBXboAVf8BYb8Ef%2BUAhOgCgOQhruB1pthiseOj%2BfrG3PHQ4PHL%2F%2F%2Fj7fcAAAAAAAC8HtRXAAAAQHRSTlP%2B%2Fv%2F%2B%2Fv7%2B%2F%2F%2F%2F%2F%2F%2F%2F%2F%2F%2F%2F%2F%2Fv%2F%2FwD%2F%2F%2F%2F%2F%2F%2F%2F%2FA%2F%2F%2F%2F%2F%2F%2FObc6Xjq3t%2F%2F%2F%2F%2F%2F%2F%2F165A7U8OF%2F%2F%2F%2F%2F%2F%2F%2F%2F%2F%2FwAAK5zh1gAAAglJREFUeNqF04eSozAMAFBJRmsMwRBK6u5ms%2F22XO%2Fl%2F3%2FrhEMzcHNihkyGh2QJGz6Unx6Xy7M6aBAwjIf78hzKL8sZ50OAuxI%2BN%2Bzf%2BYAZ%2BBYeZx35EOE9zNbdZJ5jRISzGbe2NHYN9B3ZeOJO0GeQ%2FagmzsFxv5u3JyiPW%2BbgZC7VCeLL6wGxh9P5RdZqcYfFYvHaw9H6XGlrNzvAnwIXMAdlzquaJja0CeKxhjwD62Sri%2Foeh2GEmIj7NlPaVdVf5XdnwjAkRDo84RSe%2BtAX0gaQwDUyKuQJhCFsaiMf%2F7yMIDQbRq9aGLNb5ZXyYP2QvrcQKYwdxKtfTw1U0NXdVVuBuoaFwBwHC0TlYLO%2B5PdmRwIxCfM8LFSmB66G7UahvUspnzCXIHwm9YZbpwabnvZ7QnnP5FGUF5g%2Bp%2BroelEO9kF2n9TNFZEEq%2FQylYyqcT60MmXmItpE8qnpkhR2Lhietq3dgkhTFEYKZpIROzeEuLbbSlYvUBJqY%2Fq6gQ8hjuOKVWIMKTYmG%2BTzIGMiMkIxhDrLJGHvAv9cUhXHa8wM8SojzwWek2stk0lNyivdsMYFk%2FNr8oQzZt0WDnzYOWSZYYKsvbod7J2k1KgxTUcumDiVkfxLceSCExvsPExdV2MXwAP4rtuAnlM3cA8wz7x8wTWUdxM5cUq9K%2BG8vP34v3w31%2BX5X6RfH8t48vcNAAAAAElFTkSuQmCC" alt="SeaweedFS S3">
  <img src="https://img.shields.io/badge/Superset-dashboards-20A6C9?logo=apachesuperset&logoColor=white" alt="Apache Superset">
  <a href="https://github.com/ahmad-bensalah/SolarSkies/actions/workflows/ci.yml"><img src="https://github.com/ahmad-bensalah/SolarSkies/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/tests-137-2F855A?logo=pytest&logoColor=white" alt="137 tests">
</p>

<p align="center">
  <a href="#a-winter-morning">Scenario</a>
  ·
  <a href="#architecture">Architecture</a>
  ·
  <a href="#the-layers">Layers</a>
  ·
  <a href="#operations">Operations</a>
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

## A winter morning

<p align="center">
  <img src="assets/scenario.svg" alt="Three panels. Amira's dashboard shows a performance ratio of 1.69 in January, above the limit of 1. She asks where the number comes from, and the lineage walks it back from gold to silver to bronze to one source file, with only 8 January hours quarantined. With the panel angle set, January still stays at 1.5 or more, so it is not the angle, and she sends one precise question to the data owner." width="900">
</p>

The numbers in the panels are the real ones. On horizontal radiation, January's
performance ratio is 1.69 (`gold/performance_ratio`, `pr_ghi`). The lineage log
links that mart to one Silver version, one Bronze batch and one source file.
Only 8 of January's 744 hours are in quarantine, far below the gate, so the
ratio does not come from bad rows. Set
`PANEL_TILT_DEG` and `PANEL_AZIMUTH_DEG`, and the mart also computes `pr_poa`,
on the radiation that reaches the panel plane. For any tilt from 30 to 90
degrees, facing south-east, south or south-west, January stays at 1.5 or
more. So either the sensor reads low in winter, or the plant is bigger than
1 kWp. The question is in [the data dictionary](docs/data-dictionary.md).

## Architecture

<p align="center">
  <img src="docs/architecture.png" alt="SolarSkies pipeline: the iSolarCloud API feeds a poller, Redpanda and a micro-batch writer; monthly files feed a batch loader; both land in bronze, then silver and gold Delta tables on SeaweedFS, which DuckDB and Superset serve. A governance and operations band covers lineage, systemd timers, the batch lock, maintenance, health checks and GDPR erasure." width="900">
</p>

Two paths reach the lake. The **stream** path polls the Sungrow iSolarCloud
OpenAPI every 5 minutes and publishes each reading to the Redpanda topic
`pv.raw`. A micro-batch writer merges the readings into `bronze/pv_live`,
keyed on the device and its timestamp, so a replay adds nothing. A message
the writer cannot parse goes to `pv.dead`. The **batch** path loads the
monthly files `2026-01` to `2026-08`, one file per batch, after a contract
check: one row per hour of the month, no duplicates, nothing outside the
month.

Silver reads only the Bronze partitions it has not seen, plus the batch just
before each one, for the previous-hour rain value. It types and deduplicates
every row and checks it against 7 quality rules. A row that fails goes to
quarantine with the rules it broke. Silver has the Change Data Feed on, so
Gold knows which months changed, corrections and erasures included. Gold
rebuilds only those months, in one commit per mart. A month with more than
20 % of its rows in quarantine is held back from Gold, and the run exits
with code 2.

All tables are Delta tables on SeaweedFS, an S3-compatible store that runs in
Docker. The full design is in [architecture.md](architecture.md). The
diagram's editable source is
[docs/architecture.excalidraw](docs/architecture.excalidraw); open it at
excalidraw.com.

## The layers

| Layer | Table | Content | Write mode |
|---|---|---|---|
| Bronze | `bronze/pv_hourly` | Raw monthly rows, with `_batch_id`, `_source_file`, `_ingested_at`, `_site_id` | APPEND, one partition per batch (idempotent) |
| Bronze | `bronze/pv_live` | Raw live readings from Redpanda | MERGE on `(ps_key, device_time)`, so a replay adds 0 rows |
| Silver | `silver/pv_hourly` | Typed, deduplicated rows that pass every rule. CHECK constraints, Change Data Feed | MERGE on `(site_id, ts_utc)`, new rows only |
| Silver | `silver/quarantine` | Rows that fail a rule, with the list of failed rules | MERGE, new rows only |
| Silver | `silver/dim_site` | One row per plant: location, capacity, inverter | MERGE on `site_id` |
| Silver | `silver/pv_live`, `silver/quarantine_live` | Live readings that pass (or fail) the same rules | MERGE on `(site_id, ts_utc)`, new rows only |
| Gold | `gold/daily_yield`, `gold/weather_vs_pv`, `gold/performance_ratio` | Business marts | One overwrite commit per mart, for the months that changed and passed the gate |
| Gold | `gold/live_hourly`, `gold/energy_daily` | Live readings per hour; one energy timeline with a `source` column | Overwrite, one commit |
| Governance | `governance/lineage`, `lineage_stream`, `quality`, `catalog`, `health`, `erasure_register` | Who wrote what, from which version; checks; erasures | APPEND (catalog: overwrite) |

`site_id` comes from the data, not from a constant. Each batch carries its
plant, and each live reading carries the `ps_id` of the plant that sent it.

## Quality and governance

Quality is checked in code, at three points:

1. **Before Bronze.** A batch file must have one row per hour of its month,
   with no duplicates and nothing outside the month. If not, it is refused.
2. **In Silver.** 7 rules per row, such as PV power between 0 and 110 % of
   the plant's capacity, and humidity between 0 and 100 %. CHECK constraints
   on the table reject impossible values, even from code that skips the
   rules.
3. **Before Gold.** A month with more than 20 % of its rows in quarantine is
   not published (`--max-quarantine-pct` changes the limit). A later run
   publishes it once it is fixed.

Every write appends a lineage row: the step, the source table and version,
the target table and version, the batches, the rows and the run id.
`python -m solarskies.openlineage` exports these rows as OpenLineage run
events, or sends them to Marquez when `OPENLINEAGE_URL` is set. The catalog is
generated from the tables themselves, into [docs/catalog.md](docs/catalog.md).

`python -m solarskies.erasure 2026-05-12 --ticket GDPR-1` removes one day
from every layer, vacuums the old files and records the request in
`governance/erasure_register`. Add `--dry-run` to see what it would remove.

## Operations

```bash
deploy/install-units.sh install    # timers: pipeline hourly, maintenance 03:30, health every 10 min
deploy/install-units.sh stream     # poller and writer as services that restart and survive a reboot
deploy/install-units.sh status     # the timers and the services
journalctl --user -u solarskies-pipeline -o cat   # JSON logs, one run_id per run
```

| Job | What it does |
|---|---|
| Batch lock | The pipeline, maintenance and erasure share a file lock (`data/.batch.lock`), so only one batch job writes at a time: OPTIMIZE against a running MERGE would fail one of them with a conflict. |
| Maintenance | `python -m solarskies.maintenance` compacts and vacuums the batch tables, with 7 days of retention. The stream writer compacts its own tables once a day. |
| Health | `python -m solarskies.health` checks the age of the live data (in daylight), the consumer lag, the dead letters, the age of the last batch and the quarantine rate. It appends the result to `governance/health`, exits 1 on an alert, and posts the alerts to `NTFY_URL` when it is set. |
| Logs | With `SOLARSKIES_LOG_FORMAT=json`, every line is JSON. The pipeline's `run_id` is the same in the logs and in `governance/lineage`. |

## The six Delta Lake demos

Each demo is one script with one test, and works on its own copy under `demo/`.
Run them all with `uv run python -m solarskies.demos`.

| # | Demo | What it shows |
|---|---|---|
| 1 | Schema evolution | The `PV_imputed` column arrives with the July batch |
| 2 | MERGE correction + audit | A bad reading is fixed, and the fix shows in the history |
| 3 | GDPR erasure + VACUUM | One day of indoor-sensor data is erased in every layer, its old files are vacuumed, and the request is logged |
| 4 | CHECK constraint | Negative PV power is rejected |
| 5 | Time travel | An older version of a table is read back, then restored |
| 6 | OPTIMIZE + Z-order | Small files are compacted and ordered by time |

## Business questions

DuckDB answers them on the Gold tables. The SQL is in
[`sql/questions/`](sql/questions/), and the answers are in
[docs/questions.md](docs/questions.md).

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

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top">
      <b>Dashboard</b><br>
      Energy per month, per day, by temperature.<br><br>
      <img src="assets/screenshots/dashboard.png" alt="Superset dashboard: total energy 1,021 kWh, monthly energy bars, daily energy and output per W/m2 by temperature">
    </td>
    <td width="50%" valign="top">
      <b>Performance ratio</b><br>
      The winter values above 1 of the story.<br><br>
      <img src="assets/screenshots/performance-ratio.png" alt="Line chart of the monthly performance ratio, 1.69 in January falling to about 0.8 in summer">
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>Data reliability</b><br>
      Available, quarantined and filled hours.<br><br>
      <img src="assets/screenshots/reliability.png" alt="Table of data reliability per month">
    </td>
    <td width="50%" valign="top">
      <b>History and live</b><br>
      One daily timeline for history and live.<br><br>
      <img src="assets/screenshots/energy-timeline.png" alt="Bar chart of energy per day, January to August">
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>Pipeline run</b><br>
      A fresh run, from the files to Gold.<br><br>
      <img src="assets/screenshots/pipeline.png" alt="Terminal output of the pipeline loading 8 batches and building gold">
    </td>
    <td width="50%" valign="top">
      <b>Lineage and quality</b><br>
      Each write, version to version; rejects.<br><br>
      <img src="assets/screenshots/lineage.png" alt="Terminal output of scripts/show.py lineage and rejects">
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>Health check</b><br>
      Alerts on live data while the stream is off.<br><br>
      <img src="assets/screenshots/health.png" alt="Terminal output of the health check with one alert">
    </td>
    <td width="50%" valign="top">
      <b>Delta Lake demos</b><br>
      GDPR erasure, CHECK constraint, time travel.<br><br>
      <img src="assets/screenshots/demos.png" alt="Terminal output of the Delta Lake demos">
    </td>
  </tr>
</table>

The live tiles of the dashboard stay empty until the stream runs with
iSolarCloud keys. Rebuild the screenshots with Superset running:
`uv run --with playwright --with pillow python assets/src/screenshots.py superset`,
then `... terminal` for the command output kept in `assets/src/terminal/`.

## Local setup

Python 3.13 with [uv](https://docs.astral.sh/uv/), and Docker with Compose.

```bash
git clone https://github.com/ahmad-bensalah/SolarSkies.git
cd SolarSkies
cp .env.example .env        # fill in the values (Windows: Copy-Item .env.example .env)
uv sync
docker compose up -d        # SeaweedFS
```

Then run the pipeline:

```bash
uv run python -m solarskies.pipeline --reset   # bronze -> silver -> gold -> catalog
uv run python -m solarskies.analysis           # 8 questions -> docs/questions.md + DuckDB snapshot
```

| Service | Address |
|---|---|
| SeaweedFS S3 | http://127.0.0.1:8333 |
| Redpanda (Kafka API) | 127.0.0.1:19092 (profile `stream`) |
| Apache Superset | http://127.0.0.1:8088 (profile `dashboard`) |

The data files are not in the repository. [deliverables/DATA.md](deliverables/DATA.md)
explains how to request them and where to put them.

<details>
<summary>Run the stream and the dashboard</summary>

The stream needs Sungrow iSolarCloud API keys in `.env` (`SUNGROW_*`).

```bash
docker compose --profile stream up -d          # + Redpanda
scripts/stream.sh start                        # poller + writer (or: deploy/install-units.sh stream)
docker compose --profile dashboard up -d --build
uv run python -m solarskies.dashboard          # builds the 10 charts in Superset
```

</details>

<details>
<summary>Run everything on synthetic data</summary>

Without the real files, generate data of the same shape. CI does this.

```bash
uv run python scripts/make_synthetic_data.py data/synthetic
SOLARSKIES_RAW_DIR=data/synthetic SOLARSKIES_SYNTHETIC=1 uv run pytest
```

</details>

## Configuration

All settings are in [`.env.example`](.env.example). The ones you are most
likely to change:

| Variable | Purpose |
|---|---|
| `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` | The object store |
| `REDPANDA_BROKERS` | The stream buffer |
| `SUNGROW_*` | iSolarCloud OpenAPI, for the live data. Optional. |
| `SUPERSET_SECRET_KEY`, `SUPERSET_ADMIN_PASSWORD` | Dashboards. Optional. |
| `SOLARSKIES_MAX_QUARANTINE_PCT` | The quality gate, 20 by default |
| `SOLARSKIES_SITE_ID` | The plant id for batch files that carry none |
| `PANEL_TILT_DEG`, `PANEL_AZIMUTH_DEG` | Panel geometry, for `pr_poa`. Optional. |
| `NTFY_URL`, `HEALTH_*` | Where alerts go, and the health thresholds |
| `SOLARSKIES_LOG_FORMAT` | `text` or `json` |
| `OPENLINEAGE_URL` | Send lineage to Marquez. Optional. |

**Never commit `.env`.**

## Verification

```bash
uv run pytest -q -rs
uvx ruff check .
```

There are 137 tests, one suite per task. Tests marked `infra` skip, with a
reason, when SeaweedFS is not reachable. Tests marked `realdata` check values
of the real files. On every push to `main` and every pull request, CI lints
and runs the unit tests, then starts SeaweedFS and Redpanda and runs the
whole pipeline on synthetic data.

## Layout

| Path | Contents |
|---|---|
| [`src/solarskies/`](src/solarskies/) | Bronze, silver, gold, the pipeline, governance, erasure, analysis, dashboard, maintenance, health, lock, logs, sun geometry, OpenLineage export |
| [`src/solarskies/stream/`](src/solarskies/stream/) | iSolarCloud poller and micro-batch writer |
| [`src/solarskies/demos/`](src/solarskies/demos/) | The six Delta Lake demos |
| [`sql/questions/`](sql/questions/) | The 8 business questions in SQL |
| [`tests/`](tests/) | Unit, infra and real-data tests |
| [`deploy/`](deploy/) | systemd user units and their installer |
| [`docker/`](docker/), `docker-compose.yml` | SeaweedFS, Redpanda, Superset |
| [`docs/`](docs/) | Architecture diagram, data dictionary, catalog, answers, install guide |
| [`assets/`](assets/) | Logo, the scenario, screenshots, and the scripts that make them |
| [`scripts/`](scripts/) | Stream runner, API checks, synthetic data, and the scripts that rebuild the slides, the video and the guide |
| [`deliverables/`](deliverables/) | The three submitted deliverables |

## Built with

Python 3.13, Delta Lake (`deltalake` 1.6.6), PyArrow 26, DuckDB 2.0,
SeaweedFS 4.48, Redpanda, Apache Superset with `duckdb-engine`, OpenLineage,
systemd, uv, Docker Compose and GitHub Actions.

## Limits

- Concurrent commits rely on the store refusing a second write under
  `If-None-Match: *`. SeaweedFS 4.48 does; every writing job checks it at
  start and refuses to run on a store that does not. Conflicting jobs on one
  table still fail rather than wait, so the batch lock serializes them on one
  machine. Running batch jobs on several machines would need a shared lock.
- The performance ratio is above 1 in winter, and the panel angle does not
  explain it. Until the data owner answers, read the winter values with care.
- The live path needs iSolarCloud API keys. The point ids the microinverter
  answers are not confirmed yet (`SUNGROW_POINT_IDS`).
- The sun position uses the NOAA approximations, good to about half a
  degree, and the diffuse split uses the Erbs model. That is enough for a
  monthly ratio, not for a simulation.
- The scheduling uses systemd user units, so it runs on Linux only.
- The Compose stack is for local use. It has no TLS.

## Deliverables

| # | Deliverable | File |
|---|---|---|
| 1 | Installation guide (PDF, 7 pages, Linux / macOS and Windows) | [deliverables/1-installation-guide.pdf](deliverables/1-installation-guide.pdf) |
| 2 | Presentation (20 slides + 3 annexes) | [deliverables/2-presentation.pdf](deliverables/2-presentation.pdf) |
| 3 | Demonstration video (5:00, narrated) | [deliverables/3-demo-video.mp4](deliverables/3-demo-video.mp4) |
| 4 | LinkedIn video (0:56, sketch style, music, no voice) | [deliverables/4-linkedin-video.mp4](deliverables/4-linkedin-video.mp4) |

## Context

SolarSkies is the data lakehouse project of the Big Data course (third year of
the engineering cycle in Data Engineering, Faculty of Sciences of Sfax),
by Mohamed Yassine Abid and Ahmed Bensalah.
