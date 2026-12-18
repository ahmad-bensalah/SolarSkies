"""Table maintenance: OPTIMIZE (compact small files) then VACUUM (delete files no version needs any more).

A commit that races another one on the same table is never lost (see storage.check_commit_guard), but
OPTIMIZE against a running MERGE fails one of the two with a conflict. So maintenance does not commit to a
table while its writer does:
- batch tables (bronze/pv_hourly, silver, gold, governance): this job, which holds the same file lock as
  the batch pipeline (solarskies.lock), so the two never run at the same time;
- stream tables (bronze/pv_live, governance/lineage_stream): the stream writer compacts them itself,
  once a day, because it is their only writer. This job skips them.

VACUUM keeps 7 days of history by default, so time travel over the last week still works. Demo tables
(demo/) are left alone: the demos show their own history.

Run: uv run python -m solarskies.maintenance [--retention-hours 168]
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass

from deltalake import DeltaTable

from solarskies import logs
from solarskies.config import S3Settings, s3_settings
from solarskies.governance import discover_tables
from solarskies.lock import batch_lock
from solarskies.storage import check_commit_guard

STREAM_TABLES = ("bronze/pv_live", "governance/lineage_stream")
SKIP = ("demo/", "governance/catalog")
RETENTION_HOURS = 168
log = logging.getLogger("maintenance")


@dataclass
class Maintained:
    table: str
    files_before: int
    files_after: int
    files_removed_by_compaction: int
    files_vacuumed: int


def maintain(uri: str, settings: S3Settings, retention_hours: int = RETENTION_HOURS) -> Maintained:
    """Compact one table, then vacuum it."""
    opts = settings.storage_options
    dt = DeltaTable(uri, storage_options=opts)
    before = len(dt.file_uris())
    compacted = dt.optimize.compact() if before > 1 else {"numFilesRemoved": 0}
    dt = DeltaTable(uri, storage_options=opts)
    vacuumed = dt.vacuum(retention_hours=retention_hours, enforce_retention_duration=False, dry_run=False)
    after = len(DeltaTable(uri, storage_options=opts).file_uris())
    return Maintained(uri, before, after, compacted.get("numFilesRemoved", 0), len(vacuumed))


def batch_tables(settings: S3Settings, root: str = "") -> list[str]:
    paths = discover_tables(settings, root)
    rel = lambda p: p[len(root):].lstrip("/")
    return [p for p in paths if not rel(p).startswith(SKIP) and rel(p) not in STREAM_TABLES]


def run(settings: S3Settings | None = None, root: str = "", retention_hours: int = RETENTION_HOURS) -> list[Maintained]:
    s = settings or s3_settings()
    check_commit_guard(s)
    with batch_lock():
        return [maintain(s.table_uri(p), s, retention_hours) for p in batch_tables(s, root)]


def main() -> None:
    ap = argparse.ArgumentParser(description="OPTIMIZE + VACUUM the batch tables")
    ap.add_argument("--retention-hours", type=int, default=RETENTION_HOURS)
    args = ap.parse_args()
    logs.setup()
    for m in run(retention_hours=args.retention_hours):
        log.info(f"{m.table.split('/', 3)[-1]:<28} files {m.files_before:>3} -> {m.files_after:<3} "
              f"vacuumed {m.files_vacuumed}")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
