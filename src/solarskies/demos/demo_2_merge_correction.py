"""Demo 2: correction by MERGE, with audit.

The meter operator re-sends one hour of April with a corrected PV reading (simulated and announced:
the reading is lowered by 10 %). The correction is a batch of its own: it is appended to Bronze,
cleaned by the same Silver transform, MERGEd into Silver (matched on site_id + ts_utc), and the
April partition of Gold is recomputed. Time travel then compares the April energy before and after.

The demo works on copies of the April data, so the real pipeline tables are not changed:
demo/merge_correction_bronze, demo/merge_correction (Silver) and demo/merge_correction_gold.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import CommitProperties, write_deltalake

from solarskies import gold, silver
from solarskies.demos.common import DemoContext, say

MONTH = "2026-04"
BATCH = "2026-04-corr"
SOURCE_FILE = "corrections/corrections_2026-04.csv"
REASON = "meter re-sent the hour: corrected PV total"
TICKET = "DEMO-2"
FACTOR = 0.9
SCALED = ["PV1_Current_A", "PV2_Current_A", "PV1_Power_W", "PV2_Power_W", "PV_Total_Power_W"]


def _correction(bronze: pa.Table, ts) -> pa.Table:
    """The corrected Bronze row: same hour, PV currents and powers x 0.9 (so the quality rules still hold)."""
    row = bronze.filter(pc.equal(bronze.column("Timestamp"), ts)).slice(0, 1).to_pylist()[0]
    for c in SCALED:
        row[c] = round(row[c] * FACTOR, 3)
    row.update({"_batch_id": BATCH, "_source_file": SOURCE_FILE, "_ingested_at": datetime.now(timezone.utc)})
    return pa.Table.from_pylist([row], schema=bronze.schema)


def _april_energy(t: pa.Table) -> float:
    return t.filter(pc.equal(t.column("month"), MONTH)).column("energy_kwh")[0].as_py()


def run(ctx: DemoContext | None = None) -> dict:
    ctx = ctx or DemoContext()
    b_uri, s_uri, g_uri = ctx.fresh("merge_correction_bronze"), ctx.fresh("merge_correction"), ctx.fresh("merge_correction_gold")

    # v0 of each layer: the April data as the pipeline built it
    bronze = ctx.bronze_batch(MONTH)
    write_deltalake(b_uri, bronze, partition_by=["_batch_id"], storage_options=ctx.opts)
    s0, q0, _ = silver.transform(bronze)
    write_deltalake(s_uri, s0, storage_options=ctx.opts)
    write_deltalake(g_uri, gold.compute(s0, q0)["performance_ratio"], partition_by=["month"], storage_options=ctx.opts)

    measured = s0.filter(pc.and_(pc.equal(s0.column("pv_fill"), "measured"), pc.greater(s0.column("pv_total_w"), 300)))
    target = measured.slice(0, 1).to_pylist()[0]

    # 1. Bronze: the correction batch is appended, like any other batch
    write_deltalake(b_uri, _correction(bronze, target["ts_local"]), mode="append", storage_options=ctx.opts)
    bronze_all = ctx.table(b_uri).to_pyarrow_table()

    # 2. Silver: same transform (latest Bronze row per hour wins), then MERGE on the key
    fixed, bad, _ = silver.transform(bronze_all, batches=[BATCH])
    metrics = (
        ctx.table(s_uri).merge(source=fixed, predicate="t.site_id = s.site_id AND t.ts_utc = s.ts_utc",
                               source_alias="s", target_alias="t",
                               commit_properties=CommitProperties(custom_metadata={"reason": REASON, "ticket": TICKET}))
        .when_matched_update_all()
        .when_not_matched_insert_all()
        .execute()
    )

    # 3. Gold: the April partition is recomputed and overwritten
    s1 = ctx.table(s_uri).to_pyarrow_table()
    write_deltalake(g_uri, gold.compute(s1, q0)["performance_ratio"], mode="overwrite",
                    predicate=f"month = '{MONTH}'", storage_options=ctx.opts)

    def value_at(version: int | None) -> float:
        t = ctx.table(s_uri, version).to_pyarrow_table()
        return t.filter(pc.equal(t.column("ts_utc"), target["ts_utc"])).column("pv_total_w")[0].as_py()

    last = ctx.table(s_uri).history(1)[0]
    return {
        "ts_local": str(target["ts_local"]),
        "old_value": target["pv_total_w"],
        "new_value": value_at(None),
        "rows_updated": metrics.get("num_target_rows_updated"),
        "quarantined": bad.num_rows,
        "value_now": value_at(None),
        "value_v0": value_at(0),
        "operation": last.get("operation"),
        "reason": last.get("reason"),
        "ticket": last.get("ticket"),
        "rows": s1.num_rows,
        "rows_before": s0.num_rows,
        "bronze_versions": ctx.table(b_uri).version(),
        "bronze_rows": bronze_all.num_rows,
        "energy_v0": _april_energy(ctx.table(g_uri, 0).to_pyarrow_table()),
        "energy_now": _april_energy(ctx.table(g_uri).to_pyarrow_table()),
    }


def main() -> None:
    print("Demo 2: correction by MERGE + audit")
    r = run()
    say(f"bronze: correction batch {BATCH} appended ({SOURCE_FILE}), {r['bronze_rows']} rows, v{r['bronze_versions']}")
    say(f"silver: MERGE on site_id + ts_utc, hour {r['ts_local']}: pv_total_w {r['value_v0']} -> {r['value_now']} "
        f"({r['rows_updated']} row updated, rows {r['rows_before']} -> {r['rows']})")
    say(f"history: {r['operation']} | reason='{r['reason']}' | ticket={r['ticket']}")
    say(f"gold: April recomputed; energy by time travel v0 = {r['energy_v0']:.3f} kWh, now = {r['energy_now']:.3f} kWh")


if __name__ == "__main__":
    main()
