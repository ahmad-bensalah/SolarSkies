# SolarSkies: improvement roadmap

From a DataOps review on 17/12/2026. Current rating: **6.5/10** for production.
Target after phase 3: **8.5/10**.

```mermaid
flowchart LR
    P0["P0 Hygiene<br/>1 day"] --> P1["P1 Safe stream<br/>2 days"]
    P1 --> P2["P2 Live data to Gold<br/>3 days"]
    P0 --> P3["P3 Quality gates<br/>2 days"]
    P2 --> P4["P4 Operations<br/>3 days"]
    P3 --> P4
    P4 --> P5["P5 Scale + analysis<br/>later"]
```

Each item ends with a test or a check, as in `agent.md`: no item is done without it.

## Score impact

| Phase | Fixes | Score after |
|---|---|---|
| P0 | CI, pinned images, clean test runs, rotated credentials | 7.0 |
| P1 | Stream writer can't lose lineage or get stuck on bad messages | 7.5 |
| P2 | "Batch + stream" becomes true all the way to the dashboard | 8.0 |
| P3 | Bad data stops before Gold, and real tables get constraints | 8.3 |
| P4 | Scheduled runs, maintenance, freshness alerts | 8.5 |
| P5 | Scales past one plant and a few years | 9.0 |

---

## P0. Hygiene (1 day)

| # | Task | Where | Done when |
|---|---|---|---|
| 0.1 | Rotate the Sungrow password and access key that were in `script.py`, then delete them from that file | Sungrow portal, `.env` | Old password rejected by `/openapi/login` |
| 0.2 | GitHub Actions: `ruff check` + unit tests on every push | `.github/workflows/ci.yml` | Green check on a PR |
| 0.3 | Second CI job: SeaweedFS as a service container, run `pytest -m infra` with a small synthetic dataset (not the private data) | `.github/workflows/ci.yml`, `tests/fixtures/` | Infra job green without `data/raw` |
| 0.4 | Infra tests **skip** (not error) when `.env` or SeaweedFS is missing | `tests/conftest.py`: one fixture that probes S3 and calls `pytest.skip` | `pytest` on a fresh clone: 0 errors |
| 0.5 | Pin `redpanda` and `superset` image versions | `docker-compose.yml`, `docker/superset/Dockerfile` | No `:latest` left (`grep latest`) |
| 0.6 | Fix the 42 ruff findings, add a `[tool.ruff]` config | `src/`, `tests/`, `pyproject.toml` | `ruff check` clean in CI |
| 0.7 | Regenerate the catalog and confirm `silver/pv_hourly` and `silver/quarantine` are listed (missing in the committed `docs/catalog.md`) | `governance.py`, `docs/catalog.md` | `test_catalog_complete` asserts every layer's tables |
| 0.8 | Point `deliverables/DATA.md` at this repository | `deliverables/DATA.md` | Link check |

## P1. Safe stream (2 days)

```mermaid
flowchart LR
    rp[["pv.raw"]] --> w["Writer"]
    w -->|valid| live[("bronze/pv_live")]
    w -->|cannot parse| dlq[["pv.dead"]]
    w --> ls[("governance/lineage_stream")]
    batch["Batch pipeline"] --> lb[("governance/lineage")]
```

| # | Task | Where | Done when |
|---|---|---|---|
| 1.1 | **Dead-letter topic.** A message that fails `json.loads` or the schema goes to `pv.dead` with the error, then its offset is committed | `stream/writer.py` `to_rows` | `test_poison_message_goes_to_dlq`: one bad + two good → 2 rows, 1 DLQ message, offsets committed |
| 1.2 | **One writer per table.** The stream writes its own `governance/lineage_stream`, so it never races the batch pipeline (SeaweedFS has no commit lock: `AWS_S3_ALLOW_UNSAFE_RENAME`) | `governance.py`, `stream/writer.py` | `test_concurrent_lineage`: stream + batch append at the same time, no entry lost |
| 1.3 | Prune the writer's MERGE to recent partitions (`_ingest_date >= today - 2`) so it doesn't scan the whole table | `stream/writer.py` | Replay test still adds 0 rows |
| 1.4 | Back off on repeated API failures (30 s → 5 min) instead of a fixed interval | `stream/poller.py` | `test_poller_backoff` with the fake API |

## P2. Live data to Gold (3 days)

Today `bronze/pv_live` is a dead end: Silver, Gold and Superset only read the monthly files.

```mermaid
flowchart LR
    live[("bronze/pv_live<br/>points_json")] -->|map point ids| sl[("silver/pv_live")]
    sl -->|hourly roll-up| gold[("Gold marts<br/>+ source column")]
    hist[("silver/pv_hourly")] --> gold
    gold --> sup["Superset: live tile"]
```

| # | Task | Where | Done when |
|---|---|---|---|
| 2.1 | Document the iSolarCloud point ids (13003, 13119, …) and map them to Silver column names and units | `docs/data-dictionary.md`, `stream/points.py` | Every polled point has a name, a unit and a test |
| 2.2 | `silver/pv_live`: parse `points_json`, convert local `device_time` to UTC, apply the same quality rules, quarantine failures | new `silver_live.py`, reuses `silver.RULES` | `test_silver_live_rules`: same rule results as the batch path on the same values |
| 2.3 | Hourly roll-up of live readings, unioned into the Gold marts with a `source` column (`history` / `live`) | `gold.py` | `test_gold_reconcile` still passes; a live hour shows up in `daily_yield` |
| 2.4 | Superset: "last reading" and "today so far" charts | `dashboard.py` | `test_superset_health` checks the new charts exist |

## P3. Quality gates (2 days)

| # | Task | Where | Done when |
|---|---|---|---|
| 3.1 | **Gate before Gold.** If a batch's quarantine rate goes over a threshold (e.g. 20 %), Gold is not refreshed for that month and the run exits non-zero | `pipeline.py`, `silver.py` | `test_gate_blocks_gold` with a synthetic bad batch |
| 3.2 | **CHECK constraints on the real Silver table**, not only the demo copy: `pv_total_w >= 0`, humidity 0–100, `ts_utc IS NOT NULL` | `silver.py` (`alter.add_constraint` on first create) | The catalog shows the constraints on `silver/pv_hourly` |
| 3.3 | **GDPR erasure on the real tables**: a CLI that deletes a day in Bronze, Silver and Gold, runs VACUUM and writes the register (demo 3 shows it on copies only) | new `erasure.py` | `test_erasure_real_tables` |
| 3.4 | Data contract per source: expected columns, types and row count range per month; fail fast on a drift | `sources.py` | `test_contract_rejects_drift` |

## P4. Operations (3 days)

```mermaid
flowchart LR
    t1(("hourly")) --> pipe["pipeline (incremental)"]
    t2(("nightly")) --> maint["OPTIMIZE + VACUUM"]
    t3(("every 10 min")) --> health["health check"]
    health --> h[("governance/health")]
    h --> sup["Superset: ops dashboard"]
    health -->|stale or lagging| alert["alert"]
```

| # | Task | Where | Done when |
|---|---|---|---|
| 4.1 | **Schedule** the batch pipeline and maintenance with systemd timers (they survive reboots, unlike `systemd-run` today) or a light orchestrator (Dagster OSS) | `scripts/`, `deploy/` | Runs listed by `systemctl --user list-timers` |
| 4.2 | **Nightly maintenance**: OPTIMIZE then VACUUM `bronze/pv_live` (119 rows in 119 files today), `governance/*`, Gold | new `maintenance.py` | File count of `pv_live` < 10 after a run |
| 4.3 | **Atomic Gold refresh**: one overwrite per mart with `month IN (...)` instead of one commit per month, so a crash never leaves Gold half-updated | `gold.py` `run` | One new version per mart per run |
| 4.4 | **Health table and alerts**: data freshness of `pv_live`, consumer lag on `pv.raw`, quarantine rate, last successful run; alert (email or ntfy) when a threshold is crossed | new `health.py` | `test_health_flags_stale_live` |
| 4.5 | Structured JSON logs with `run_id` across the poller, the writer and the pipeline | all CLIs | One `run_id` greps across every log line of a run |

## P5. Scale and analysis (later)

| # | Task | Why |
|---|---|---|
| 5.1 | Incremental Silver: read only new Bronze partitions (plus the previous hour for the rain lag) instead of the whole table | Silver reads all 5,832 Bronze rows on every run; fine now, slow at years × plants |
| 5.2 | Delta Change Data Feed on Silver so Gold only recomputes what changed | Fewer rewrites |
| 5.3 | Multi-site: `site_id` from the API instead of the constant in `silver.py` | Today one plant is hard-coded |
| 5.4 | True performance ratio: transpose horizontal radiation to the panel plane once the tilt and azimuth are known | `pr_ghi` exceeds 1 in winter |
| 5.5 | Lineage in OpenLineage format, readable by Marquez | Standard lineage tooling |

## Order of work

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    title SolarSkies roadmap
    section P0
    Hygiene, CI, pins            :p0, 2026-12-18, 1d
    section P1
    DLQ, lineage split, backoff  :p1, after p0, 2d
    section P3
    Gates, constraints, erasure  :p3, after p0, 2d
    section P2
    Live data to Gold            :p2, after p1, 3d
    section P4
    Schedule, maintenance, alerts :p4, after p2, 3d
```

P1 and P3 can run in parallel: they touch different files (`stream/` vs. `silver.py`, `pipeline.py`).
