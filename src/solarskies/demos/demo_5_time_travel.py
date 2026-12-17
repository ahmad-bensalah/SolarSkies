"""Demo 5: transaction history and time travel (by version and by timestamp), then RESTORE."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from solarskies.bronze import load_batch
from solarskies.demos.common import DemoContext, say
from solarskies.sources import BATCHES


def run(ctx: DemoContext | None = None) -> dict:
    ctx = ctx or DemoContext()
    uri = ctx.fresh("time_travel")
    marks = []
    for b in BATCHES[:3]:
        load_batch(b, uri=uri, settings=ctx.settings)
        marks.append(datetime.now(timezone.utc))
        time.sleep(1.1)   # commit timestamps have ms precision; keep them clearly apart

    dt = ctx.table(uri)
    history = [(h["version"], h["operation"]) for h in reversed(dt.history())]
    rows_by_version = {v: ctx.table(uri, v).to_pyarrow_table().num_rows for v in range(dt.version() + 1)}

    by_time = ctx.table(uri)
    by_time.load_as_version(marks[0])
    rows_at_first_mark = by_time.to_pyarrow_table().num_rows

    ctx.table(uri).restore(0)
    restored = ctx.table(uri)
    return {
        "history": history,
        "rows_by_version": rows_by_version,
        "rows_at_first_mark": rows_at_first_mark,
        "restore_version": restored.version(),
        "rows_after_restore": restored.to_pyarrow_table().num_rows,
        "last_operation": restored.history(1)[0]["operation"],
    }


def main() -> None:
    print("Demo 5: history + time travel")
    r = run()
    say(f"history: {r['history']}")
    say(f"rows per version: {r['rows_by_version']}")
    say(f"as of the timestamp after the first batch: {r['rows_at_first_mark']} rows")
    say(f"RESTORE to v0 -> new version {r['restore_version']} ({r['last_operation']}), {r['rows_after_restore']} rows")


if __name__ == "__main__":
    main()
