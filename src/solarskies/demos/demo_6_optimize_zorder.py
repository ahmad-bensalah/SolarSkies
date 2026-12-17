"""Demo 6: OPTIMIZE + Z-order. Stream-style micro-batches leave many small files; Z-order compacts
them per month and clusters rows by time and radiation, without changing the data."""

from __future__ import annotations

import duckdb
import pyarrow as pa
from deltalake import write_deltalake

from solarskies.demos.common import DemoContext, say

MONTHS = ["2026-05", "2026-06", "2026-07"]
MICRO_BATCHES = 30
ZORDER = ["ts_utc", "solar_radiation_wm2"]


def _fingerprint(t: pa.Table) -> tuple:
    return duckdb.sql("SELECT count(*), round(sum(pv_total_w), 3), min(ts_utc)::VARCHAR, max(ts_utc)::VARCHAR FROM t").fetchall()[0]


def run(ctx: DemoContext | None = None) -> dict:
    ctx = ctx or DemoContext()
    uri = ctx.fresh("optimize_zorder")
    data = pa.concat_tables([ctx.silver_month(m) for m in MONTHS])
    size = -(-data.num_rows // MICRO_BATCHES)
    for i in range(MICRO_BATCHES):
        write_deltalake(uri, data.slice(i * size, size), mode="append", partition_by=["month"],
                        storage_options=ctx.opts)

    before = ctx.table(uri)
    files_before, fp_before = len(before.file_uris()), _fingerprint(before.to_pyarrow_table())
    metrics = before.optimize.z_order(ZORDER)
    after = ctx.table(uri)
    return {
        "files_before": files_before,
        "files_after": len(after.file_uris()),
        "files_removed": metrics.get("numFilesRemoved"),
        "files_added": metrics.get("numFilesAdded"),
        "same_data": fp_before == _fingerprint(after.to_pyarrow_table()),
        "operation": after.history(1)[0]["operation"],
        "partitions": len(MONTHS),
    }


def main() -> None:
    print("Demo 6: OPTIMIZE + Z-order")
    r = run()
    say(f"{MICRO_BATCHES} micro-batch appends over {r['partitions']} months -> {r['files_before']} files")
    say(f"{r['operation']} by {ZORDER}: removed {r['files_removed']}, added {r['files_added']} -> {r['files_after']} files")
    say(f"same rows and totals before/after: {r['same_data']}")


if __name__ == "__main__":
    main()
