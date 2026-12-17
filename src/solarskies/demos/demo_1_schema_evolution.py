"""Demo 1: schema evolution. Batch 2026-07 arrives with a new column, PV_imputed."""

from __future__ import annotations

from datetime import datetime, timezone

import pyarrow.compute as pc
from deltalake import write_deltalake

from solarskies.bronze import with_metadata
from solarskies.demos.common import DemoContext, say
from solarskies.sources import batch, read_batch


def run(ctx: DemoContext | None = None) -> dict:
    ctx = ctx or DemoContext()
    uri = ctx.fresh("schema_evolution")
    now = datetime.now(timezone.utc)
    june, july = batch("2026-06"), batch("2026-07")

    write_deltalake(uri, with_metadata(read_batch(june), june, now), storage_options=ctx.opts)
    before = ctx.table(uri).schema().to_arrow().names

    rejected = None
    try:  # without schema evolution, Delta refuses the unknown column
        write_deltalake(uri, with_metadata(read_batch(july), july, now), mode="append", storage_options=ctx.opts)
    except Exception as e:  # noqa: BLE001 - the error type is part of the demo output
        rejected = type(e).__name__

    write_deltalake(uri, with_metadata(read_batch(july), july, now), mode="append",
                    schema_mode="merge", storage_options=ctx.opts)
    dt = ctx.table(uri)
    t = dt.to_pyarrow_table()
    june_rows = t.filter(pc.equal(t.column("_batch_id"), "2026-06"))
    july_rows = t.filter(pc.equal(t.column("_batch_id"), "2026-07"))
    return {
        "column_before": "PV_imputed" in before,
        "rejected_without_merge": rejected,
        "column_after": "PV_imputed" in dt.schema().to_arrow().names,
        "june_nulls": june_rows.column("PV_imputed").null_count,
        "june_rows": june_rows.num_rows,
        "july_imputed": pc.sum(july_rows.column("PV_imputed")).as_py(),
        "version": dt.version(),
    }


def main() -> None:
    print("Demo 1: schema evolution")
    r = run()
    say(f"v0 = batch 2026-06, PV_imputed in schema: {r['column_before']}")
    say(f"append 2026-07 without schema_mode: rejected ({r['rejected_without_merge']})")
    say(f"append 2026-07 with schema_mode='merge': PV_imputed in schema: {r['column_after']} (v{r['version']})")
    say(f"old June rows read PV_imputed = null: {r['june_nulls']}/{r['june_rows']}; July imputed hours: {r['july_imputed']}")


if __name__ == "__main__":
    main()
