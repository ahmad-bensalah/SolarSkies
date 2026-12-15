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
  <img src="https://img.shields.io/badge/no%20Java-no%20Spark-64748B" alt="No Java, no Spark">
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
  <a href="#local-setup">Local setup</a>
</p>

<br>

A small solar installation in Sfax, Tunisia reports its production every few
minutes. Eight months of hourly history sit in monthly files, next to the
weather. SolarSkies brings both into one Delta Lake, cleans them through
bronze, silver and gold, and answers one question: how much did the panels
produce, and how much should they have produced given the weather?

## What it does

1. **Stream:** a Python poller calls the Sungrow iSolarCloud OpenAPI every 5 minutes and publishes readings to Redpanda (topic `pv.raw`). A micro-batch writer appends them to bronze.
2. **Batch:** the monthly files `2026-01` to `2026-08` (hourly PV, weather and air quality) load into bronze, one file per batch.
3. **Clean:** silver deduplicates, types and checks every row against 5+ quality rules. Failed rows go to a quarantine table with the reason.
4. **Aggregate:** gold holds the business marts: daily yield, weather vs. PV, and performance ratio.
5. **Analyse:** DuckDB answers the business questions in SQL, and Apache Superset shows them as dashboards.
6. **Govern:** a lineage log, a quality log and an auto-generated catalog track every table, version and batch.

Everything runs on an 8 GB laptop with open-source tools only: no Java and no Spark.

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
    mb -->|APPEND| bronze[("Bronze")]
    bl -->|APPEND| bronze
    bronze -->|MERGE on id| silver[("Silver")]
    silver -->|rule fails| q[("Quarantine")]
    silver -->|overwrite by partition| gold[("Gold")]
    gold --> duck["DuckDB SQL"]
    duck --> sup["Superset"]
```

All Delta tables live on SeaweedFS, an S3-compatible object store that runs in Docker.
The full design is in [architecture.md](architecture.md), and the editable diagram is
[docs/architecture.excalidraw](docs/architecture.excalidraw).

## Medallion layers

| Layer | Content | Write mode |
|---|---|---|
| Bronze | Raw rows as received, with `_batch_id`, `_source_file`, `_ingested_at` | APPEND |
| Silver | Typed and deduplicated rows that pass 5+ quality rules | MERGE on a technical id, new rows only |
| Quarantine | Rows that fail a rule, with the rule and the reason | APPEND |
| Gold | Daily yield, weather vs. PV, performance ratio | Overwrite by partition |

## The six Delta Lake demos

Each demo is one script with one test.

| # | Demo | What it shows |
|---|---|---|
| 1 | Schema evolution | The `PV_imputed` column arrives with a later batch |
| 2 | MERGE correction + audit | A bad reading is fixed, and the fix shows in the history |
| 3 | GDPR erasure + VACUUM | A row is deleted, then its old files are removed |
| 4 | CHECK constraint | Negative PV power is rejected |
| 5 | Time travel | An older version of a table is read back |
| 6 | OPTIMIZE + Z-order | Silver is compacted and ordered by time |

## Stack

| Role | Tool |
|---|---|
| Storage | SeaweedFS (S3 API, Docker) |
| Table format | Delta Lake through `deltalake` 1.6.6 |
| Processing | Python, PyArrow, DuckDB 2.0.0 |
| Stream buffer | Redpanda (Kafka API, no JVM) |
| Dashboards | Apache Superset with `duckdb-engine` |

## Local setup

```bash
git clone https://github.com/ahmad-bensalah/SolarSkies.git
cd SolarSkies
cp .env.example .env   # fill in your own iSolarCloud credentials
```

Credentials are read from `.env` only, and `.env` is never committed.
The data files are not in the repository.

## Context

SolarSkies is the data lakehouse project of the Big Data course (third year of
the engineering cycle in Data Engineering, Faculty of Sciences of Sfax),
built in a team of two.
