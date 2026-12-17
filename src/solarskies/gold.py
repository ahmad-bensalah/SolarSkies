"""T5: Silver -> Gold marts, recomputed with DuckDB and overwritten partition by partition (month).

Marts:
  daily_yield        one row per day: energy, peak, specific yield, insolation, coverage
  weather_vs_pv      month x radiation band x temperature band: PV per unit of sunlight, by weather
  performance_ratio  one row per month: PR, availability, data-quality counts

Note on PR: the weather station measures horizontal radiation (GHI), while the panels are
tilted. So pr_ghi = energy / (kWp x GHI) is not the IEC plane-of-array PR: it rises above 1 in
winter (low sun favours tilted panels) and sits near 0.8 in summer. A true PR needs the panel
tilt and azimuth to transpose GHI to the panel plane (an open question: the panel geometry is unknown).

Run: uv run python -m solarskies.gold [--month 2026-07 ...]
"""

from __future__ import annotations

import argparse

import duckdb
import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.silver import CAPACITY_W, QUARANTINE_TABLE, SILVER_TABLE

CAPACITY_KWP = CAPACITY_W / 1000
DAYLIGHT_WM2 = 50

MARTS: dict[str, str] = {
    "daily_yield": f"""
        WITH q AS (
            SELECT ts_local::DATE AS day,
                count(*) AS quarantined_hours,
                count(*) FILTER (WHERE list_contains(failed_rules, 'pv_missing_daylight')) AS missing_daylight_hours
            FROM quarantine GROUP BY 1
        ), d AS (
        SELECT
            site_id, month,
            ts_local::DATE                                         AS day,
            round(sum(pv_total_w) / 1000, 4)                       AS energy_kwh,
            round(sum(pv_total_w) / 1000 / {CAPACITY_KWP}, 4)      AS specific_yield_kwh_kwp,
            max(pv_total_w)                                        AS peak_w,
            round(sum(solar_radiation_wm2) / 1000, 4)              AS insolation_kwh_m2,
            count(*) FILTER (WHERE solar_radiation_wm2 > {DAYLIGHT_WM2}) AS daylight_hours,
            count(*)                                               AS hours_in_silver,
            round(avg(outdoor_temp_c) FILTER (WHERE solar_radiation_wm2 > {DAYLIGHT_WM2}), 2) AS daylight_temp_c,
            round(sum(rain_mm_hour), 2)                            AS rain_mm,
            round(avg(pm10_ugm3), 2)                               AS pm10_avg,
            bool_or(aq_extreme)                                    AS aq_extreme_day
        FROM silver
        GROUP BY ALL
        )
        SELECT d.*,
            coalesce(q.quarantined_hours, 0)                       AS quarantined_hours,
            coalesce(q.missing_daylight_hours, 0)                  AS missing_daylight_hours,
            coalesce(q.missing_daylight_hours, 0) >= 3             AS inverter_outage
        FROM d LEFT JOIN q USING (day)
    """,
    "weather_vs_pv": f"""
        SELECT
            site_id, month,
            (floor(solar_radiation_wm2 / 200) * 200)::INT        AS radiation_band_wm2,
            CASE WHEN outdoor_temp_c < 20 THEN '<20'
                 WHEN outdoor_temp_c < 30 THEN '20-30'
                 WHEN outdoor_temp_c < 40 THEN '30-40'
                 ELSE '40+' END                                    AS temp_band_c,
            count(*)                                               AS hours,
            round(avg(pv_total_w), 2)                              AS avg_pv_w,
            round(avg(solar_radiation_wm2), 2)                     AS avg_radiation_wm2,
            round(sum(pv_total_w) / nullif(sum(solar_radiation_wm2), 0), 4) AS w_per_wm2,
            round(avg(pm25_ugm3), 2)                               AS avg_pm25,
            round(avg(humidity_pct), 2)                            AS avg_humidity_pct
        FROM silver
        WHERE solar_radiation_wm2 > {DAYLIGHT_WM2}
        GROUP BY ALL
    """,
    "performance_ratio": f"""
        WITH s AS (
            SELECT site_id, month,
                sum(pv_total_w) / 1000                             AS energy_kwh,
                sum(solar_radiation_wm2) / 1000                    AS insolation_kwh_m2,
                count(*) FILTER (WHERE solar_radiation_wm2 > {DAYLIGHT_WM2}) AS daylight_hours,
                count(*) FILTER (WHERE solar_radiation_wm2 > {DAYLIGHT_WM2} AND pv_fill = 'measured') AS daylight_measured,
                count(*) FILTER (WHERE pv_imputed)                 AS imputed_hours,
                count(*) FILTER (WHERE pv_fill IN ('night', 'low_light')) AS filled_hours,
                count(DISTINCT ts_local::DATE)                     AS days
            FROM silver GROUP BY ALL
        ), q AS (
            SELECT site_id, month, count(*) AS quarantined_hours,
                count(*) FILTER (WHERE list_contains(failed_rules, 'pv_missing_daylight')) AS missing_daylight_hours
            FROM quarantine GROUP BY ALL
        )
        SELECT
            s.site_id, s.month, s.days,
            round(s.energy_kwh, 3)                                 AS energy_kwh,
            round(s.insolation_kwh_m2, 3)                          AS insolation_kwh_m2,
            round(s.energy_kwh / nullif({CAPACITY_KWP} * s.insolation_kwh_m2, 0), 4) AS pr_ghi,
            round(s.daylight_measured / nullif(s.daylight_hours + coalesce(q.missing_daylight_hours, 0), 0), 4) AS availability,
            s.imputed_hours, s.filled_hours,
            coalesce(q.quarantined_hours, 0)                       AS quarantined_hours
        FROM s LEFT JOIN q USING (site_id, month)
    """,
}


def gold_uri(name: str, settings: S3Settings | None = None) -> str:
    return (settings or s3_settings()).table_uri("gold", name)


def compute(silver: pa.Table, quarantine: pa.Table | None = None) -> dict[str, pa.Table]:
    """Pure: Silver (+ Quarantine) rows -> one Arrow table per mart, sorted for stable output."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.register("silver", silver)
    if quarantine is None or quarantine.num_rows == 0:
        con.execute("CREATE TEMP TABLE quarantine (site_id VARCHAR, month VARCHAR, ts_local TIMESTAMP, "
                    "failed_rules VARCHAR[])")
    else:
        con.register("quarantine", quarantine)
    return {name: con.sql(f"SELECT * FROM ({sql}) ORDER BY ALL").to_arrow_table() for name, sql in MARTS.items()}


def run(
    settings: S3Settings | None = None,
    months: list[str] | None = None,
    silver: str | None = None,
    quarantine: str | None = None,
    gold_prefix: tuple[str, ...] = ("gold",),
    gov: Governance | None = None,
) -> dict[str, int]:
    """Recompute the given months (default: all in Silver) and overwrite only those partitions."""
    s = settings or s3_settings()
    opts = s.storage_options
    silver = silver or s.table_uri(*SILVER_TABLE)
    quarantine = quarantine or s.table_uri(*QUARANTINE_TABLE)

    silver_dt = DeltaTable(silver, storage_options=opts)
    sv = silver_dt.to_pyarrow_table()
    qt = (DeltaTable(quarantine, storage_options=opts).to_pyarrow_table()
          if DeltaTable.is_deltatable(quarantine, storage_options=opts) else None)
    months = sorted(months or set(sv.column("month").to_pylist()))
    in_scope = lambda t: t.filter(pa.compute.is_in(t.column("month"), pa.array(months)))  # noqa: E731
    marts = compute(in_scope(sv), in_scope(qt) if qt is not None else None)

    versions = {}
    for name, table in marts.items():
        uri = s.table_uri(*gold_prefix, name)
        for month in months:
            part = table.filter(pa.compute.equal(table.column("month"), month))
            if not DeltaTable.is_deltatable(uri, storage_options=opts):
                write_deltalake(uri, part, mode="append", partition_by=["month"], storage_options=opts)
            else:
                write_deltalake(uri, part, mode="overwrite", predicate=f"month = '{month}'",
                                partition_by=["month"], schema_mode="merge", storage_options=opts)
        versions[name] = DeltaTable(uri, storage_options=opts).version()
        if gov:
            gov.lineage("gold", target=uri, target_version=versions[name], rows=table.num_rows, batches=months,
                        source=silver, source_version=silver_dt.version(), mode="overwrite by month")
    return versions


def main() -> None:
    ap = argparse.ArgumentParser(description="Silver -> Gold (overwrite by month)")
    ap.add_argument("--month", action="append", help="month to recompute, e.g. 2026-07 (repeatable)")
    for name, version in run(months=ap.parse_args().month, gov=Governance()).items():
        print(f"gold/{name:<18} version={version}")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
