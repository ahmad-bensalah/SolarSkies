"""Small read-only views of the lakehouse, used in the demo video and handy by hand.

    uv run python scripts/show.py bronze          # batches, schema version, PV_imputed, table history
    uv run python scripts/show.py gold 2026-07    # one month in the Gold marts
    uv run python scripts/show.py quality         # rule failures of the last Silver run, per batch
    uv run python scripts/show.py lineage         # lineage of the last runs: source vN -> target vN
    uv run python scripts/show.py history demo/merge_correction   # Delta history of one table
    uv run python scripts/show.py compare <table> "<where>" "<select>"   # the same rows in every version
    uv run python scripts/show.py question q6     # run one business question on the Gold tables
    uv run python scripts/show.py catalog         # the data catalog (pipeline tables)
    uv run python scripts/show.py rejects         # rejection rate per batch: quarantined / loaded
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
from deltalake import DeltaTable

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from solarskies.config import s3_settings  # noqa: E402

S = s3_settings()


def table(*parts: str) -> DeltaTable:
    return DeltaTable(S.table_uri(*parts), storage_options=S.storage_options)


def bronze() -> None:
    dt = table("bronze", "pv_hourly")
    b = dt.to_pyarrow_table()
    has = "PV_imputed" in b.schema.names
    print(f"bronze/pv_hourly  version {dt.version()}  rows {b.num_rows}  columns {b.num_columns}  "
          f"PV_imputed column: {'yes' if has else 'no'}")
    imp = "sum(coalesce(PV_imputed, 0))" if has else "0"
    duckdb.sql(f"""SELECT _batch_id AS batch, any_value(_schema_version) AS schema_v, count(*) AS rows,
                   {imp} AS imputed_hours FROM b GROUP BY 1 ORDER BY 1""").show()
    print("history (newest first):")
    for h in dt.history(4):
        print(f"  v{h.get('version')}  {h.get('operation'):<8} {h.get('operationParameters', {}).get('mode', '')}")


def gold(month: str) -> None:
    pr = table("gold", "performance_ratio").to_pyarrow_table()
    dy = table("gold", "daily_yield").to_pyarrow_table()
    duckdb.sql(f"""SELECT month, days, round(energy_kwh, 1) AS energy_kwh, round(insolation_kwh_m2, 1) AS insolation,
                   round(pr_ghi, 2) AS pr_ghi, round(availability, 3) AS availability, imputed_hours, quarantined_hours
                   FROM pr WHERE month = '{month}'""").show()
    duckdb.sql(f"""SELECT day, round(energy_kwh, 2) AS energy_kwh, round(insolation_kwh_m2, 2) AS insolation,
                   missing_daylight_hours AS missing_h, inverter_outage FROM dy WHERE month = '{month}'
                   ORDER BY energy_kwh DESC LIMIT 3""").show()


def quality() -> None:
    q = table("governance", "quality").to_pyarrow_table()
    duckdb.sql("""SELECT rule, sum(rows_checked) AS rows_checked, sum(rows_failed) AS rows_failed,
                  coalesce(string_agg(CASE WHEN rows_failed > 0 THEN substr(batch_id, 6) || ':' || rows_failed END, '  ' ORDER BY batch_id), '-') AS failed_per_month
                  FROM q GROUP BY 1 ORDER BY rows_failed DESC""").show(max_width=150)


def lineage() -> None:
    lin = table("governance", "lineage").to_pyarrow_table()
    duckdb.sql("""SELECT strftime(logged_at, '%H:%M:%S') AS at, step,
                  coalesce(regexp_extract(source_table, '[^/]+/[^/]+$') || ' v' || source_version, 'CSV file') AS source,
                  regexp_extract(target_table, '[^/]+/[^/]+$') || ' v' || target_version AS target, rows,
                  CASE WHEN len(batches) > 1 THEN batches[1] || ' .. ' || batches[-1] ELSE batches[1] END AS batches
                  FROM lin ORDER BY logged_at DESC LIMIT 8""").show(max_width=150)


def history(name: str) -> None:
    from datetime import datetime
    dt = table(*name.split("/"))
    print(f"{name}: current version {dt.version()}")
    for h in dt.history():
        params = h.get("operationParameters", {})
        detail = params.get("mergePredicate") or params.get("predicate") or params.get("mode") or ""
        detail = detail.replace("arrow_cast(ts_local, 'Date32')", "date(ts_local)").replace("::date", "")
        when = datetime.fromtimestamp(h["timestamp"] / 1000).strftime("%H:%M:%S")
        print(f"  v{h.get('version'):<2} {when}  {h.get('operation'):<12} {detail[:60]}")
        if "reason" in h:
            print(f"                     reason='{h['reason']}'  ticket={h['ticket']}")


def compare(name: str, where: str, select: str) -> None:
    """Read every version of a table and show the same selection: before and after a change."""
    dt = table(*name.split("/"))
    ops = {h["version"]: h.get("operation") for h in dt.history()}
    print(f"{name}: SELECT {select} WHERE {where}")
    for v in range(dt.version() + 1):
        try:
            t_v = DeltaTable(S.table_uri(*name.split("/")), version=v, storage_options=S.storage_options).to_pyarrow_table()
            res = duckdb.sql(f"SELECT {select} FROM t_v WHERE {where}").fetchall()
            value = ", ".join(str(r[0] if len(r) == 1 else r) for r in res) or "no rows"
        except Exception as e:  # noqa: BLE001 - files removed by VACUUM
            value = f"unreadable ({type(e).__name__}: data files were vacuumed)"
        print(f"  v{v:<2} {ops.get(v, ''):<13} {value}")


def question(qid: str) -> None:
    from solarskies.analysis import connect, gold_tables, questions
    q = next(q for q in questions() if q.name.startswith(qid))
    print(f"{q.name}: {q.title}")
    connect(gold_tables()).sql(q.sql).show(max_width=110)


def catalog() -> None:
    c = table("governance", "catalog").to_pyarrow_table()
    duckdb.sql("""SELECT layer || '/' || name AS "table", version, rows, files,
                  array_to_string(partition_columns, ',') AS partitions, last_operation
                  FROM c WHERE layer <> 'demo' ORDER BY layer, name""").show(max_width=110)


def rejects() -> None:
    b = table("bronze", "pv_hourly").to_pyarrow_table(columns=["_batch_id"])
    q = table("silver", "quarantine").to_pyarrow_table(columns=["_batch_id"])
    duckdb.sql("""WITH l AS (SELECT _batch_id, count(*) n FROM b GROUP BY 1),
                       r AS (SELECT _batch_id, count(*) n FROM q GROUP BY 1)
                  SELECT coalesce(l._batch_id, 'TOTAL') AS batch, sum(l.n) AS loaded, sum(coalesce(r.n, 0)) AS quarantined,
                         round(100.0 * sum(coalesce(r.n, 0)) / sum(l.n), 2) AS reject_pct
                  FROM l LEFT JOIN r USING (_batch_id) GROUP BY ROLLUP (l._batch_id) ORDER BY batch""").show()


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "history":
        return history(sys.argv[2])
    if cmd == "compare":
        return compare(*sys.argv[2:5])
    extra = {"question": lambda: question(sys.argv[2]), "catalog": catalog, "rejects": rejects}
    if cmd in extra:
        return extra[cmd]()
    {"bronze": bronze, "quality": quality, "lineage": lineage}.get(cmd, lambda: gold(sys.argv[2]) if cmd == "gold" else sys.exit(__doc__))()


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
