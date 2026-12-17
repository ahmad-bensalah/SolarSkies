"""bronze/pv_live -> silver/pv_live + silver/quarantine_live.

Each live reading (about every 5 minutes) gets the same treatment as an hourly batch row:
- points_json is mapped to Silver columns (stream/points.py), device_time (local) becomes ts_utc;
- the same Silver RULES run on it. The live feed has no weather or per-input values: those columns are
  null, so the rules on them cannot fire, and a missing power reading fails pv_missing_daylight;
- MERGE on (site_id, ts_utc): a replay inserts nothing. Incremental by Bronze micro-batch, like Silver.

Run: uv run python -m solarskies.silver_live
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

import duckdb
import pyarrow as pa
from deltalake import DeltaTable

from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.silver import KEY, RULES, SITE_ID, UTC_OFFSET_HOURS, _merge_new_rows, _processed_batches
from solarskies.stream.points import columns

LIVE_SILVER = ("silver", "pv_live")
LIVE_QUARANTINE = ("silver", "quarantine_live")
BRONZE_LIVE = ("bronze", "pv_live")

# every column a rule reads, so the batch rules run unchanged on live rows
RULE_COLUMNS = ["pv_total_w", "pv1_power_w", "pv2_power_w", "pv1_voltage_v", "pv2_voltage_v", "pv1_current_a",
                "pv2_current_a", "solar_radiation_wm2", "rain_mm_hour", "outdoor_temp_c", "humidity_pct",
                "pressure_hpa"]
LIVE_COLUMNS = ["site_id", "ts_utc", "ts_local", "month", "pv_total_w", "power_point", "yield_today_kwh",
                "yield_total_kwh", "dev_fault_status", "polled_at", "_batch_id", "_bronze_ingested_at"]


@dataclass
class LiveResult:
    batches: list[str]
    silver_rows: int = 0
    quarantine_rows: int = 0
    rule_counts: dict[str, int] = field(default_factory=dict)
    silver_version: int | None = None


def _mapped(bronze: pa.Table) -> pa.Table:
    mapped = [columns(p) for p in bronze.column("points_json").to_pylist()]
    out = bronze
    for name, typ in [("pv_total_w", pa.float64()), ("power_point", pa.string()),
                      ("yield_today_kwh", pa.float64()), ("yield_total_kwh", pa.float64())]:
        out = out.append_column(name, pa.array([m[name] for m in mapped], typ))
    return out


def transform(bronze: pa.Table, batches: list[str] | None = None) -> tuple[pa.Table, pa.Table, dict[str, int]]:
    """Pure: bronze/pv_live rows -> (silver live, quarantine live, failures per rule)."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.register("bronze", _mapped(bronze))
    nulls = ", ".join(f"NULL::DOUBLE AS {c}" for c in RULE_COLUMNS if c != "pv_total_w")
    con.execute(f"""
        CREATE TEMP TABLE clean AS
        WITH dedup AS (
            SELECT * FROM bronze
            QUALIFY row_number() OVER (PARTITION BY ps_key, device_time ORDER BY _ingested_at) = 1
        )
        SELECT coalesce(CAST(ps_id AS VARCHAR), '{SITE_ID}') AS site_id,      -- the plant the reading came from
            (device_time - INTERVAL {UTC_OFFSET_HOURS} HOUR)::TIMESTAMPTZ AS ts_utc,
            device_time AS ts_local, strftime(device_time, '%Y-%m') AS month,
            pv_total_w, power_point, yield_today_kwh, yield_total_kwh, dev_fault_status, polled_at,
            _batch_id, _ingested_at AS _bronze_ingested_at, {nulls}
        FROM dedup
    """)
    if batches is not None:
        con.execute("DELETE FROM clean WHERE NOT list_contains($b, _batch_id)", {"b": batches})
    checks = ", ".join(f"coalesce(({r.fails}), false) AS \"{r.name}\"" for r in RULES)
    con.execute(f"CREATE TEMP TABLE checked AS SELECT *, {checks} FROM clean")
    names = [r.name for r in RULES]
    any_failed = " OR ".join(f'"{n}"' for n in names)
    failed = "list_filter([" + ", ".join(f"CASE WHEN \"{n}\" THEN '{n}' END" for n in names) + "], lambda x: x IS NOT NULL)"
    cols = ", ".join(LIVE_COLUMNS)
    good = con.sql(f"SELECT {cols} FROM checked WHERE NOT ({any_failed}) ORDER BY ts_utc").to_arrow_table()
    bad = con.sql(f"SELECT {cols}, {failed} AS failed_rules FROM checked WHERE {any_failed} ORDER BY ts_utc"
                  ).to_arrow_table()
    counts = dict(zip(names, con.execute(
        "SELECT " + ", ".join(f'count(*) FILTER (WHERE "{n}")' for n in names) + " FROM checked").fetchone(),
        strict=True))
    return good, bad, counts


def run(settings: S3Settings | None = None, bronze: str | None = None, silver: str | None = None,
        quarantine: str | None = None, gov: Governance | None = None) -> LiveResult:
    s = settings or s3_settings()
    opts = s.storage_options
    bronze = bronze or s.table_uri(*BRONZE_LIVE)
    silver = silver or s.table_uri(*LIVE_SILVER)
    quarantine = quarantine or s.table_uri(*LIVE_QUARANTINE)
    if not DeltaTable.is_deltatable(bronze, storage_options=opts):
        return LiveResult(batches=[])
    bronze_dt = DeltaTable(bronze, storage_options=opts)
    batch_ids = set(bronze_dt.to_pyarrow_table(columns=["_batch_id"]).column("_batch_id").to_pylist())
    todo = sorted(batch_ids - _processed_batches([silver, quarantine], opts))
    result = LiveResult(batches=todo)
    if not todo:
        return result
    table = bronze_dt.to_pyarrow_table(filters=[("_batch_id", "in", todo)])
    good, bad, counts = transform(table)
    result.silver_version = _merge_new_rows(silver, good, KEY, opts, ["month"])
    if bad.num_rows:
        bad = bad.append_column("_quarantined_at", pa.array([datetime.now(UTC)] * bad.num_rows,
                                                            pa.timestamp("us", tz="UTC")))
        _merge_new_rows(quarantine, bad, KEY, opts, ["month"])
    result.silver_rows, result.quarantine_rows, result.rule_counts = good.num_rows, bad.num_rows, counts
    if gov:
        gov.lineage("silver_live", target=silver, target_version=result.silver_version, rows=good.num_rows,
                    batches=todo, source=bronze, source_version=bronze_dt.version(), quarantined=bad.num_rows)
    return result


def main() -> None:
    r = run(gov=Governance())
    print(f"silver/pv_live: {len(r.batches)} new micro-batch(es), +{r.silver_rows} rows, "
          f"quarantine +{r.quarantine_rows}")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
