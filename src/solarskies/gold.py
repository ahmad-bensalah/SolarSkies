"""T5: Silver -> Gold marts, recomputed with DuckDB; the months in scope are overwritten in one commit per mart.

Marts:
  daily_yield        one row per day: energy, peak, specific yield, insolation, coverage
  weather_vs_pv      month x radiation band x temperature band: PV per unit of sunlight, by weather
  performance_ratio  one row per month: PR, availability, data-quality counts

Live marts (from silver/pv_live, rebuilt whole by run_live: one overwrite commit each):
  live_hourly        one row per hour of live readings: readings, coverage, mean and peak power, energy
  energy_daily       one energy timeline: history days from daily_yield, plus live days that history
                     does not cover, with a `source` column. daily_yield itself stays history-only, because
                     the business questions read its weather columns and live days have none.

Note on PR: the weather station measures horizontal radiation (GHI), while the panels are
tilted. So pr_ghi = energy / (kWp x GHI) is not the IEC plane-of-array PR: it rises above 1 in
winter (low sun favours tilted panels) and sits near 0.8 in summer. A true PR needs the panel
tilt and azimuth to transpose GHI to the panel plane: set PANEL_TILT_DEG and PANEL_AZIMUTH_DEG (degrees,
azimuth clockwise from north, 180 = south) and performance_ratio also gets poa_kwh_m2 and pr_poa, the
IEC-style ratio against plane-of-array radiation (solar.py). Unset, those two columns are null.

Finding (17/12/2026): the transposition does not explain the winter values. For any tilt from 30 to 90
degrees facing SE, S or SW, January pr_poa stays at 1.5 or more, which is impossible for a 1 kWp plant.
So in winter either the station's sensor under-reads (shading at low sun?) or the capacity is not 1 kWp.
A question for the data owner (docs/data-dictionary.md).

Run: uv run python -m solarskies.gold [--month 2026-07 ...]
"""

from __future__ import annotations

import argparse
import os
from datetime import timedelta

import duckdb
import pyarrow as pa
from deltalake import CommitProperties, DeltaTable, write_deltalake

from solarskies import solar
from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.silver import CAPACITY_W, LATITUDE, LONGITUDE, QUARANTINE_TABLE, SILVER_TABLE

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
                sum(poa_wm2) / 1000                                AS poa_kwh_m2,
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
            round(s.poa_kwh_m2, 3)                                 AS poa_kwh_m2,
            round(s.energy_kwh / nullif({CAPACITY_KWP} * s.poa_kwh_m2, 0), 4) AS pr_poa,
            round(s.daylight_measured / nullif(s.daylight_hours + coalesce(q.missing_daylight_hours, 0), 0), 4) AS availability,
            s.imputed_hours, s.filled_hours,
            coalesce(q.quarantined_hours, 0)                       AS quarantined_hours
        FROM s LEFT JOIN q USING (site_id, month)
    """,
}


READINGS_PER_HOUR = 12        # the poller runs every 5 minutes

LIVE_MARTS: dict[str, str] = {
    "live_hourly": f"""
        SELECT site_id, month,
            ts_local::DATE                                         AS day,
            hour(ts_local)                                         AS hour_local,
            date_trunc('hour', ts_utc)                             AS hour_utc,
            count(*)                                               AS readings,
            round(least(count(*) / {READINGS_PER_HOUR}, 1) * 100, 1) AS coverage_pct,
            round(avg(pv_total_w), 2)                              AS avg_power_w,
            max(pv_total_w)                                        AS peak_w,
            round(avg(pv_total_w) / 1000, 4)                       AS energy_kwh,
            max(ts_local)                                          AS last_reading_local
        FROM live GROUP BY ALL
    """,
    "energy_daily": """
        WITH lh AS (SELECT site_id, month, day, sum(energy_kwh) AS energy_kwh FROM live_hourly GROUP BY ALL)
        SELECT site_id, month, day, energy_kwh, 'history' AS source FROM history
        UNION ALL
        SELECT site_id, month, day, round(energy_kwh, 4), 'live' FROM lh
        WHERE day NOT IN (SELECT day FROM history)
    """,
}


def compute_live(live: pa.Table, history_daily: pa.Table | None = None) -> dict[str, pa.Table]:
    """Pure: silver/pv_live (+ Gold daily_yield) -> live_hourly and energy_daily."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.register("live", live)
    if history_daily is None:
        con.execute("CREATE TEMP TABLE history (site_id VARCHAR, month VARCHAR, day DATE, energy_kwh DOUBLE)")
    else:
        con.register("history", history_daily.select(["site_id", "month", "day", "energy_kwh"]))
    hourly = con.sql(f"SELECT * FROM ({LIVE_MARTS['live_hourly']}) ORDER BY ALL").to_arrow_table()
    con.register("live_hourly", hourly)
    return {"live_hourly": hourly,
            "energy_daily": con.sql(f"SELECT * FROM ({LIVE_MARTS['energy_daily']}) ORDER BY ALL").to_arrow_table()}


def run_live(settings: S3Settings | None = None, live: str | None = None, gold_prefix: tuple[str, ...] = ("gold",),
             gov: Governance | None = None) -> dict[str, int]:
    """Rebuild the live marts from silver/pv_live. Returns {} when there is no live data yet."""
    from solarskies.silver_live import LIVE_SILVER
    s = settings or s3_settings()
    opts = s.storage_options
    live = live or s.table_uri(*LIVE_SILVER)
    if not DeltaTable.is_deltatable(live, storage_options=opts):
        return {}
    live_dt = DeltaTable(live, storage_options=opts)
    daily_uri = s.table_uri(*gold_prefix, "daily_yield")
    history = (DeltaTable(daily_uri, storage_options=opts).to_pyarrow_table()
               if DeltaTable.is_deltatable(daily_uri, storage_options=opts) else None)
    versions = {}
    for name, table in compute_live(live_dt.to_pyarrow_table(), history).items():
        uri = s.table_uri(*gold_prefix, name)
        write_deltalake(uri, table, mode="overwrite", schema_mode="overwrite", storage_options=opts)
        versions[name] = DeltaTable(uri, storage_options=opts).version()
        if gov:
            gov.lineage("gold_live", target=uri, target_version=versions[name], rows=table.num_rows, batches=[],
                        source=live, source_version=live_dt.version(), mode="overwrite")
    return versions


SILVER_VERSION_KEY = "silver_version"


def built_from(gold_prefix: tuple[str, ...], settings: S3Settings) -> int | None:
    """The Silver version the marts were last built from (kept in the Gold commit metadata)."""
    uri = settings.table_uri(*gold_prefix, "daily_yield")
    if not DeltaTable.is_deltatable(uri, storage_options=settings.storage_options):
        return None
    for commit in DeltaTable(uri, storage_options=settings.storage_options).history():
        if SILVER_VERSION_KEY in commit:
            return int(commit[SILVER_VERSION_KEY])
    return None


def months_to_refresh(settings: S3Settings | None = None, silver: str | None = None,
                      gold_prefix: tuple[str, ...] = ("gold",)) -> list[str]:
    """Silver months whose rows changed since Gold was built (Change Data Feed), plus months Gold lacks."""
    s = settings or s3_settings()
    opts = s.storage_options
    silver = silver or s.table_uri(*SILVER_TABLE)
    if not DeltaTable.is_deltatable(silver, storage_options=opts):
        return []
    dt = DeltaTable(silver, storage_options=opts)
    in_silver = {p["month"] for p in dt.partitions()}
    daily = s.table_uri(*gold_prefix, "daily_yield")
    in_gold = ({p["month"] for p in DeltaTable(daily, storage_options=opts).partitions()}
               if DeltaTable.is_deltatable(daily, storage_options=opts) else set())
    changed: set[str] = set()
    since = built_from(gold_prefix, s)
    if since is None:
        changed = in_silver
    elif since < dt.version():
        try:
            cdf = pa.table(dt.load_cdf(starting_version=since + 1, columns=["month"]).read_all())
            changed = set(cdf.column("month").to_pylist())
        except Exception:      # CDF not on for part of that range (older table): rebuild every month
            changed = in_silver
    return sorted(changed | (in_silver - in_gold))


def gold_uri(name: str, settings: S3Settings | None = None) -> str:
    return (settings or s3_settings()).table_uri("gold", name)


def panel_from_env() -> tuple[float, float] | None:
    """(tilt, azimuth) of the panels from PANEL_TILT_DEG and PANEL_AZIMUTH_DEG, or None when unknown."""
    tilt, az = os.environ.get("PANEL_TILT_DEG"), os.environ.get("PANEL_AZIMUTH_DEG")
    return (float(tilt), float(az)) if tilt and az else None


def with_poa(silver: pa.Table, panel: tuple[float, float] | None) -> pa.Table:
    """Add poa_wm2: horizontal radiation transposed to the panel plane, at mid-hour (null without a panel)."""
    if panel is None:
        return silver.append_column("poa_wm2", pa.nulls(silver.num_rows, pa.float64()))
    tilt, azimuth = panel
    values = [solar.poa(g, t + timedelta(minutes=30), LATITUDE, LONGITUDE, tilt, azimuth)
              for g, t in zip(silver.column("solar_radiation_wm2").to_pylist(),
                              silver.column("ts_utc").to_pylist(), strict=True)]
    return silver.append_column("poa_wm2", pa.array(values, pa.float64()))


def compute(silver: pa.Table, quarantine: pa.Table | None = None,
            panel: tuple[float, float] | None = None) -> dict[str, pa.Table]:
    """Pure: Silver (+ Quarantine) rows -> one Arrow table per mart, sorted for stable output."""
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.register("silver", with_poa(silver, panel))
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
    in_scope = lambda t: t.filter(pa.compute.is_in(t.column("month"), pa.array(months)))
    marts = compute(in_scope(sv), in_scope(qt) if qt is not None else None, panel_from_env())

    versions = {}
    meta = CommitProperties(custom_metadata={SILVER_VERSION_KEY: str(silver_dt.version())})
    for name, table in marts.items():
        uri = s.table_uri(*gold_prefix, name)
        # one commit for all the months: a crash leaves the mart as it was, never half refreshed
        if not DeltaTable.is_deltatable(uri, storage_options=opts):
            write_deltalake(uri, table, mode="append", partition_by=["month"], storage_options=opts,
                            commit_properties=meta)
        else:
            in_list = ", ".join(f"'{m}'" for m in months)
            write_deltalake(uri, table, mode="overwrite", predicate=f"month IN ({in_list})",
                            partition_by=["month"], schema_mode="merge", storage_options=opts,
                            commit_properties=meta)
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
