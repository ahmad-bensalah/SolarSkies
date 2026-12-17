"""Demo 3: right to erasure (GDPR article 17) in every layer, then VACUUM, with an erasure register.

The indoor sensor sits in an occupied office: its readings reveal when someone is present.
An erasure request covers one day. DELETE removes it from Bronze, Silver and Gold, but the old
files still exist (time travel can read them). VACUUM with zero retention removes them for good.
Every erasure is recorded in an append-only register.

The demo works on copies of the May data: demo/gdpr_bronze, demo/gdpr_vacuum (Silver),
demo/gdpr_gold. The register, demo/erasure_register, is kept between runs.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import CommitProperties, write_deltalake

from solarskies import gold, silver
from solarskies.demos.common import DemoContext, say

MONTH = "2026-05"
DAY = date(2026, 5, 12)
TICKET = "DEMO-3"
REASON = "GDPR erasure request"

# layer -> (table name, timestamp/day column, predicate)
LAYERS = {
    "bronze": ("gdpr_bronze", "Timestamp", f"CAST(\"Timestamp\" AS DATE) = '{DAY}'"),
    "silver": ("gdpr_vacuum", "ts_local", f"CAST(ts_local AS DATE) = '{DAY}'"),
    "gold": ("gdpr_gold", "day", f"day = '{DAY}'"),
}

REGISTER_SCHEMA = pa.schema([
    ("request_id", pa.string()), ("ticket", pa.string()), ("subject", pa.string()), ("table_path", pa.string()),
    ("rows_deleted", pa.int64()), ("delete_version", pa.int64()), ("files_vacuumed", pa.int64()),
    ("old_versions_readable", pa.bool_()), ("erased_at", pa.timestamp("us", tz="UTC")),
])


def _rows_for_day(t: pa.Table, col: str) -> int:
    return t.filter(pc.equal(pc.cast(t.column(col), pa.date32()), DAY)).num_rows


def run(ctx: DemoContext | None = None) -> dict:
    ctx = ctx or DemoContext()
    bronze = ctx.bronze_batch(MONTH)
    s, q, _ = silver.transform(bronze)
    data = {"bronze": bronze, "silver": s, "gold": gold.compute(s, q)["daily_yield"]}
    request_id, out, register = uuid.uuid4().hex[:8], {}, []

    for layer, (name, col, predicate) in LAYERS.items():
        uri = ctx.fresh(name)
        write_deltalake(uri, data[layer], storage_options=ctx.opts)
        dt = ctx.table(uri)
        before = _rows_for_day(dt.to_pyarrow_table(), col)
        dt.delete(predicate, commit_properties=CommitProperties(custom_metadata={"reason": REASON, "ticket": TICKET}))
        after = _rows_for_day(ctx.table(uri).to_pyarrow_table(), col)
        still_in_v0 = _rows_for_day(ctx.table(uri, 0).to_pyarrow_table(), col)
        delete_version = ctx.table(uri).version()
        removed = ctx.table(uri).vacuum(retention_hours=0, enforce_retention_duration=False, dry_run=False)
        try:
            ctx.table(uri, 0).to_pyarrow_table()
            v0_error = None
        except Exception as e:  # noqa: BLE001 - shown in the demo output
            v0_error = type(e).__name__
        out[layer] = {"table": "/".join([*ctx.prefix, name]), "before": before, "after": after,
                      "still_in_v0": still_in_v0, "files_removed": len(removed),
                      "v0_readable_after_vacuum": v0_error is None, "v0_error": v0_error,
                      "current_rows_for_day": _rows_for_day(ctx.table(uri).to_pyarrow_table(), col)}
        register.append({"request_id": request_id, "ticket": TICKET, "subject": f"indoor sensor readings of {DAY}",
                         "table_path": out[layer]["table"], "rows_deleted": before - after,
                         "delete_version": delete_version, "files_vacuumed": len(removed),
                         "old_versions_readable": v0_error is None, "erased_at": datetime.now(timezone.utc)})

    reg_uri = ctx.sibling("erasure_register")
    write_deltalake(reg_uri, pa.Table.from_pylist(register, schema=REGISTER_SCHEMA), mode="append",
                    storage_options=ctx.opts)
    s_out = out["silver"]
    return {**s_out, "day": str(DAY), "layers": out, "request_id": request_id,
            "register_rows": ctx.table(reg_uri).to_pyarrow_table().num_rows}


def main() -> None:
    print("Demo 3: GDPR erasure in every layer + VACUUM + register")
    r = run()
    for layer, x in r["layers"].items():
        say(f"{layer:<6} erase {r['day']}: {x['before']:>2} rows -> {x['after']}; version 0 still holds "
            f"{x['still_in_v0']}; VACUUM removed {x['files_removed']} file(s); v0 readable: {x['v0_readable_after_vacuum']}")
    say(f"register: request {r['request_id']} logged for 3 tables in demo/erasure_register ({r['register_rows']} rows in total)")


if __name__ == "__main__":
    main()
