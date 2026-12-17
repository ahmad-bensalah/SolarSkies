"""Demo 4: CHECK constraint. Negative PV power can never enter the table."""

from __future__ import annotations

import pyarrow as pa
from deltalake import write_deltalake

from solarskies.demos.common import DemoContext, say

MONTH = "2026-03"
CONSTRAINT = {"pv_total_non_negative": "pv_total_w >= 0"}


def run(ctx: DemoContext | None = None) -> dict:
    ctx = ctx or DemoContext()
    uri = ctx.fresh("check_constraint")
    march = ctx.silver_month(MONTH)
    write_deltalake(uri, march, storage_options=ctx.opts)
    ctx.table(uri).alter.add_constraint(CONSTRAINT)
    version_with_constraint = ctx.table(uri).version()

    bad = march.slice(0, 1).to_pylist()
    bad[0]["pv_total_w"] = -5.0
    rejected = None
    try:
        write_deltalake(uri, pa.Table.from_pylist(bad, schema=march.schema), mode="append", storage_options=ctx.opts)
    except Exception as e:  # noqa: BLE001 - shown in the demo output
        rejected = f"{type(e).__name__}: {str(e).splitlines()[0][:120]}"

    dt = ctx.table(uri)
    return {
        "constraints": dt.metadata().configuration,
        "rejected": rejected,
        "version_unchanged": dt.version() == version_with_constraint,
        "rows": dt.to_pyarrow_table().num_rows,
        "rows_expected": march.num_rows,
    }


def main() -> None:
    print("Demo 4: CHECK constraint")
    r = run()
    say(f"table configuration: {r['constraints']}")
    say(f"append a row with pv_total_w = -5: {r['rejected']}")
    say(f"no new version: {r['version_unchanged']}; rows {r['rows']} (= {r['rows_expected']})")


if __name__ == "__main__":
    main()
