"""T4: Bronze -> Silver (typed, cleaned, deduplicated) + Quarantine.

Incremental: only Bronze batches not yet in Silver/Quarantine are processed, and only their partitions
(plus the batch just before each, for the previous-hour rain value) are read from Bronze.
Silver is written with MERGE on the technical id (site_id, ts_utc): new rows only,
so a replay inserts nothing. Rows failing any rule go to Quarantine with the rule names.

Run: uv run python -m solarskies.silver
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import UTC, datetime

import duckdb
import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from solarskies.bronze import bronze_uri
from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.sources import DEFAULT_SITE_ID

SITE_ID = DEFAULT_SITE_ID    # iSolarCloud ps_id, Faculté des Sciences Sfax: for rows that carry no site id
CAPACITY_W = 1000.0          # 1 kWp (from the API)
UTC_OFFSET_HOURS = 1         # Africa/Tunis, no DST
LATITUDE, LONGITUDE = 34.74, 10.76   # Sfax, for the sun position (gold performance ratio)
LOW_LIGHT_WM2 = 50.0         # below this, a null PV reading means "inverter not started"
VI_TOLERANCE = 0.10          # |V*I - P| / max(P, 20 W)

SILVER_TABLE = ("silver", "pv_hourly")
QUARANTINE_TABLE = ("silver", "quarantine")
KEY = ("site_id", "ts_utc")

# Reference dimension: one row per site. Facts in silver/pv_hourly join it on site_id.
DIM_SITE = pa.Table.from_pylist([{
    "site_id": SITE_ID, "site_name": "Faculté des Sciences de Sfax, PV test plant", "city": "Sfax",
    "country": "Tunisia", "timezone": "Africa/Tunis", "utc_offset_hours": UTC_OFFSET_HOURS,
    "capacity_w": CAPACITY_W, "inverter": "Sungrow microinverter, 2 PV inputs", "source_system": "iSolarCloud",
}])


@dataclass(frozen=True)
class Rule:
    name: str
    fails: str          # SQL predicate on the cleaned row: TRUE means the row fails
    description: str


RULES: list[Rule] = [
    Rule("pv_missing_daylight", "pv_total_w IS NULL",
         "PV reading missing while radiation > 50 W/m2"),
    Rule("pv_out_of_range", f"pv_total_w < 0 OR pv_total_w > {CAPACITY_W * 1.1}",
         "PV total outside 0 .. 110 % of plant capacity"),
    Rule("pv_sum_mismatch", "abs(pv1_power_w + pv2_power_w - pv_total_w) > 1",
         "PV1 + PV2 differs from PV total by more than 1 W"),
    Rule("pv_power_inconsistent",
         f"abs(pv1_voltage_v * pv1_current_a - pv1_power_w) / greatest(pv1_power_w, 20) > {VI_TOLERANCE} "
         f"OR abs(pv2_voltage_v * pv2_current_a - pv2_power_w) / greatest(pv2_power_w, 20) > {VI_TOLERANCE}",
         "V x I differs from reported power by more than 10 % on an input"),
    Rule("pv_without_sun", "pv_total_w > 5 AND solar_radiation_wm2 = 0",
         "PV above 5 W with zero radiation"),
    Rule("rain_out_of_range", "rain_mm_hour > 100 OR rain_mm_hour < 0",
         "Hourly rain derived from the running total above 100 mm"),
    Rule("weather_out_of_range",
         "outdoor_temp_c NOT BETWEEN -20 AND 60 OR humidity_pct NOT BETWEEN 0 AND 100 "
         "OR pressure_hpa NOT BETWEEN 900 AND 1100 OR solar_radiation_wm2 < 0",
         "Weather value outside physical range"),
]

# Delta CHECK constraints on the real silver/pv_hourly. Each mirrors a rule above, so a row that passed the
# rules always satisfies them; they stop anything that writes to Silver without the transform.
# delta-rs rejects NULL in a CHECK, so columns that may be null say so.
CONSTRAINTS: dict[str, str] = {
    "ts_utc_present": "ts_utc IS NOT NULL",
    "pv_total_in_range": f"pv_total_w >= 0 AND pv_total_w <= {CAPACITY_W * 1.1}",
    "humidity_range": "humidity_pct IS NULL OR (humidity_pct >= 0 AND humidity_pct <= 100)",
}

# Bronze -> cleaned columns. Window functions run over all Bronze rows (rain needs the previous hour).
CLEAN_SQL = f"""
WITH ordered AS (
    SELECT *,
        row_number() OVER (PARTITION BY "Timestamp" ORDER BY _ingested_at DESC) AS _rn
    FROM bronze
), dedup AS (
    SELECT * EXCLUDE (_rn) FROM ordered WHERE _rn = 1
), lagged AS (
    SELECT *, lag("Rain_mm") OVER (ORDER BY "Timestamp") AS _rain_prev FROM dedup
)
SELECT
    coalesce(_site_id, '{SITE_ID}')                                 AS site_id,
    ("Timestamp" - INTERVAL {UTC_OFFSET_HOURS} HOUR)::TIMESTAMPTZ   AS ts_utc,
    "Timestamp"                                                     AS ts_local,
    strftime("Timestamp", '%Y-%m')                                  AS month,
    CASE
        WHEN "PV_Total_Power_W" IS NOT NULL THEN 'measured'
        WHEN "Solar_Radiation_Wm2" = 0 THEN 'night'
        WHEN "Solar_Radiation_Wm2" <= {LOW_LIGHT_WM2} THEN 'low_light'
        ELSE 'missing'
    END                                                             AS pv_fill,
    coalesce("PV_imputed", 0) = 1                                   AS pv_imputed,
    {", ".join(
        f'CASE WHEN "PV_Total_Power_W" IS NULL AND "Solar_Radiation_Wm2" <= {LOW_LIGHT_WM2} '
        f'THEN 0.0 ELSE "{src}" END AS {dst}'
        for src, dst in [("PV1_Current_A", "pv1_current_a"), ("PV2_Current_A", "pv2_current_a"),
                         ("PV1_Power_W", "pv1_power_w"), ("PV2_Power_W", "pv2_power_w"),
                         ("PV_Total_Power_W", "pv_total_w")]
    )},
    "PV1_Voltage_V" AS pv1_voltage_v,
    "PV2_Voltage_V" AS pv2_voltage_v,
    "Solar_Radiation_Wm2" AS solar_radiation_wm2,
    "Outdoor_Temp_C" AS outdoor_temp_c,
    "Dew_Point_C" AS dew_point_c,
    "Wind_Speed_ms" AS wind_speed_ms,
    "Wind_Gust_ms" AS wind_gust_ms,
    "Wind_Dir_deg" AS wind_dir_deg,
    "Pressure_hPa" AS pressure_hpa,
    "Humidity_pct" AS humidity_pct,
    "UV_Index" AS uv_index,
    "Rain_mm" AS rain_mm_event_total,
    CASE
        WHEN _rain_prev IS NULL OR "Rain_mm" < _rain_prev THEN "Rain_mm"
        ELSE "Rain_mm" - _rain_prev
    END AS rain_mm_hour,
    "AQI_US" AS aqi_us,
    "PM1_ugm3" AS pm1_ugm3,
    "PM25_ugm3" AS pm25_ugm3,
    "PM10_ugm3" AS pm10_ugm3,
    coalesce("AQI_US" > 300 OR "PM10_ugm3" > 500, false) AS aq_extreme,
    "Indoor_Temp_C" AS indoor_temp_c,
    "Indoor_Humidity_pct" AS indoor_humidity_pct,
    "Indoor_Pressure_Pa" / 100.0 AS indoor_pressure_hpa,
    _batch_id,
    _ingested_at AS _bronze_ingested_at
FROM lagged
"""


@dataclass
class SilverResult:
    batches: list[str]
    silver_rows: int = 0
    bronze_rows_read: int = 0
    quarantine_rows: int = 0
    rule_counts: dict[str, int] = field(default_factory=dict)
    silver_version: int | None = None
    batch_stats: dict[str, tuple[int, int]] = field(default_factory=dict)   # batch -> (rows checked, quarantined)


def _bronze_columns(bronze: pa.Table) -> pa.Table:
    """Older Bronze snapshots have no PV_imputed (before 2026-07) or _site_id (before multi-site) column."""
    if "PV_imputed" not in bronze.column_names:
        bronze = bronze.append_column("PV_imputed", pa.nulls(bronze.num_rows, pa.int8()))
    if "_site_id" not in bronze.column_names:
        bronze = bronze.append_column("_site_id", pa.nulls(bronze.num_rows, pa.string()))
    return bronze


def transform(bronze: pa.Table, batches: list[str] | None = None) -> tuple[pa.Table, pa.Table, dict[str, int]]:
    """Pure transform: Bronze rows -> (silver, quarantine, failures per rule).

    `bronze` may hold more batches than `batches`: the extra rows only feed the window
    functions (previous-hour rain); just the rows of `batches` are returned.
    """
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.register("bronze", _bronze_columns(bronze))
    con.execute(f"CREATE TEMP TABLE clean AS {CLEAN_SQL}")
    if batches is not None:
        con.execute("DELETE FROM clean WHERE NOT list_contains($b, _batch_id)", {"b": batches})

    checks = ", ".join(f"coalesce(({r.fails}), false) AS \"{r.name}\"" for r in RULES)
    con.execute(f"CREATE TEMP TABLE checked AS SELECT *, {checks} FROM clean")
    names = [r.name for r in RULES]
    failed_list = "list_filter([" + ", ".join(f"CASE WHEN \"{n}\" THEN '{n}' END" for n in names) + "], lambda x: x IS NOT NULL)"
    any_failed = " OR ".join(f'"{n}"' for n in names)
    drop = ", ".join(f'"{n}"' for n in names)

    silver = con.sql(
        f"SELECT * EXCLUDE ({drop}) FROM checked WHERE NOT ({any_failed}) ORDER BY ts_utc"
    ).to_arrow_table()
    quarantine = con.sql(
        f"SELECT * EXCLUDE ({drop}), {failed_list} AS failed_rules, now() AS _quarantined_at "
        f"FROM checked WHERE {any_failed} ORDER BY ts_utc"
    ).to_arrow_table()
    counts = dict(zip(names, con.execute(
        "SELECT " + ", ".join(f'count(*) FILTER (WHERE "{n}")' for n in names) + " FROM checked"
    ).fetchone(), strict=True))
    return silver, quarantine, counts


def batch_stats(good: pa.Table, bad: pa.Table) -> dict[str, tuple[int, int]]:
    """Rows checked and rows quarantined per Bronze batch."""
    stats: dict[str, list[int]] = {}
    for table, idx in ((good, None), (bad, 1)):
        for b in table.column("_batch_id").to_pylist():
            s = stats.setdefault(b, [0, 0])
            s[0] += 1
            if idx:
                s[1] += 1
    return {b: (n, q) for b, (n, q) in sorted(stats.items())}


CDF = {"delta.enableChangeDataFeed": "true"}


def ensure_cdf(uri: str, opts: dict) -> bool:
    """Turn on the Change Data Feed, so Gold can find every changed month (corrections, erasures included)."""
    dt = DeltaTable(uri, storage_options=opts)
    if dt.metadata().configuration.get("delta.enableChangeDataFeed") == "true":
        return False
    dt.alter.set_table_properties(CDF)
    return True


def ensure_constraints(uri: str, opts: dict) -> list[str]:
    """Add the CHECK constraints the table does not have yet. Returns the names added."""
    dt = DeltaTable(uri, storage_options=opts)
    have = {k.removeprefix("delta.constraints.") for k in dt.metadata().configuration}
    missing = {name: expr for name, expr in CONSTRAINTS.items() if name not in have}
    if missing:
        dt.alter.add_constraint(missing)
    return list(missing)


def read_set(all_batches: list[str], todo: list[str]) -> list[str]:
    """The Bronze partitions Silver must read: the new batches and, for each, the batch just before it
    (batch ids sort in time order), whose last hour feeds the rain window."""
    keep = set(todo)
    for b in todo:
        i = all_batches.index(b)
        if i > 0:
            keep.add(all_batches[i - 1])
    return sorted(keep)


def _processed_batches(uris: list[str], opts: dict) -> set[str]:
    done: set[str] = set()
    for uri in uris:
        if DeltaTable.is_deltatable(uri, storage_options=opts):
            t = DeltaTable(uri, storage_options=opts).to_pyarrow_table(columns=["_batch_id"])
            done |= set(t.column("_batch_id").unique().to_pylist())
    return done


def _merge_new_rows(uri: str, data: pa.Table, key: tuple[str, ...], opts: dict, partition_by: list[str]) -> int:
    """Insert rows whose key is not in the table yet. Creates the table on first use."""
    if not DeltaTable.is_deltatable(uri, storage_options=opts):
        write_deltalake(uri, data, mode="append", partition_by=partition_by, storage_options=opts)
        return DeltaTable(uri, storage_options=opts).version()
    if data.num_rows == 0:
        return DeltaTable(uri, storage_options=opts).version()
    dt = DeltaTable(uri, storage_options=opts)
    predicate = " AND ".join(f"t.{k} = s.{k}" for k in key)
    (
        dt.merge(source=data, predicate=predicate, source_alias="s", target_alias="t",
                 merge_schema=True)
        .when_not_matched_insert_all()
        .execute()
    )
    return DeltaTable(uri, storage_options=opts).version()


def write_dim_site(uri: str, opts: dict) -> int:
    """Upsert the site dimension (MERGE on site_id): re-running changes nothing unless an attribute changed."""
    if not DeltaTable.is_deltatable(uri, storage_options=opts):
        write_deltalake(uri, DIM_SITE, storage_options=opts)
    else:
        changed = " OR ".join(f"(t.{c} IS DISTINCT FROM s.{c})" for c in DIM_SITE.column_names if c != "site_id")
        (DeltaTable(uri, storage_options=opts)
         .merge(source=DIM_SITE, predicate="t.site_id = s.site_id", source_alias="s", target_alias="t")
         .when_matched_update_all(predicate=changed).when_not_matched_insert_all().execute())
    return DeltaTable(uri, storage_options=opts).version()


def run(
    settings: S3Settings | None = None,
    bronze: str | None = None,
    silver: str | None = None,
    quarantine: str | None = None,
    reprocess: bool = False,
    gov: Governance | None = None,
) -> SilverResult:
    s = settings or s3_settings()
    opts = s.storage_options
    bronze = bronze or bronze_uri(s)
    silver = silver or s.table_uri(*SILVER_TABLE)
    quarantine = quarantine or s.table_uri(*QUARANTINE_TABLE)

    write_dim_site(silver.rsplit("/", 1)[0] + "/dim_site", opts)
    bronze_dt = DeltaTable(bronze, storage_options=opts)
    all_batches = sorted({p["_batch_id"] for p in bronze_dt.partitions()})        # metadata only
    done = set() if reprocess else _processed_batches([silver, quarantine], opts)
    todo = [b for b in all_batches if b not in done]
    result = SilverResult(batches=todo)
    if not todo:
        if DeltaTable.is_deltatable(silver, storage_options=opts):
            ensure_cdf(silver, opts)              # tables created before the CDF and the constraints get them
            ensure_constraints(silver, opts)
            result.silver_version = DeltaTable(silver, storage_options=opts).version()
        return result

    bronze_table = bronze_dt.to_pyarrow_table(filters=[("_batch_id", "in", read_set(all_batches, todo))])
    result.bronze_rows_read = bronze_table.num_rows
    good, bad, counts = transform(bronze_table, todo)
    if bad.num_rows:
        bad = bad.set_column(bad.schema.get_field_index("_quarantined_at"), "_quarantined_at",
                             pa.array([datetime.now(UTC)] * bad.num_rows, pa.timestamp("us", tz="UTC")))
    result.silver_version = _merge_new_rows(silver, good, KEY, opts, ["month"])
    if ensure_cdf(silver, opts) | bool(ensure_constraints(silver, opts)):
        result.silver_version = DeltaTable(silver, storage_options=opts).version()
    quarantine_version = _merge_new_rows(quarantine, bad, (*KEY, "_batch_id"), opts, ["month"])
    result.silver_rows, result.quarantine_rows, result.rule_counts = good.num_rows, bad.num_rows, counts
    result.batch_stats = batch_stats(good, bad)
    if gov:
        _log(gov, bronze, bronze_dt.version(), silver, result.silver_version, quarantine, quarantine_version,
             good, bad, todo)
    return result


def _log(gov, bronze, bronze_v, silver, silver_v, quarantine, quarantine_v, good, bad, batches) -> None:
    con = duckdb.connect()
    con.register("good", good.select(["_batch_id"]))
    con.register("bad", bad.select(["_batch_id", "failed_rules"]))
    checked = dict(con.sql(
        "SELECT _batch_id, count(*) FROM (SELECT _batch_id FROM good UNION ALL SELECT _batch_id FROM bad) GROUP BY 1"
    ).fetchall())
    failed = {(b, r): n for b, r, n in con.sql(
        "SELECT _batch_id, r, count(*) FROM (SELECT _batch_id, unnest(failed_rules) r FROM bad) GROUP BY 1, 2"
    ).fetchall()}
    gov.lineage("silver", target=silver, target_version=silver_v, rows=good.num_rows, batches=batches,
                source=bronze, source_version=bronze_v, mode="MERGE new rows on site_id, ts_utc")
    gov.lineage("quarantine", target=quarantine, target_version=quarantine_v, rows=bad.num_rows, batches=batches,
                source=bronze, source_version=bronze_v)
    gov.quality(checked, failed, RULES)


def main() -> None:
    ap = argparse.ArgumentParser(description="Bronze -> Silver + Quarantine")
    ap.add_argument("--reprocess", action="store_true", help="re-run every Bronze batch (MERGE still inserts only new keys)")
    r = run(reprocess=ap.parse_args().reprocess, gov=Governance())
    if not r.batches:
        print(f"nothing new in Bronze; silver version={r.silver_version}")
        return
    print(f"batches: {', '.join(r.batches)}")
    print(f"silver +{r.silver_rows} rows (version {r.silver_version}), quarantine +{r.quarantine_rows} rows")
    for name, n in r.rule_counts.items():
        print(f"  {name:<24} {n}")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
