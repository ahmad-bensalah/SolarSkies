"""Right to erasure (GDPR article 17) on the real tables, for one local day.

The indoor sensor sits in an occupied office, so its readings can show when someone is there. An
erasure request covers one day:
  1. DELETE the day from Bronze, Silver and Quarantine (batch and live tables that exist);
  2. recompute Gold for that month, so no mart still holds the day, even inside a monthly total;
  3. VACUUM every changed table with zero retention: the old files, readable by time travel, are removed;
  4. append one row per table to governance/erasure_register.

Not covered: the source CSV in data/raw and the Kafka topic still hold the day. Remove the day from the
CSV before any `bronze --force` reload, or it comes back. Do not run while another job reads these
tables: VACUUM with zero retention breaks readers of old versions.

Run: uv run python -m solarskies.erasure 2026-05-12 --ticket GDPR-17 [--dry-run]
"""

from __future__ import annotations

import argparse
import uuid
from datetime import UTC, date, datetime

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import CommitProperties, DeltaTable, write_deltalake

from solarskies import gold
from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.lock import batch_lock
from solarskies.storage import check_commit_guard

# table -> column holding the local timestamp or day
TABLES = {
    "bronze/pv_hourly": "Timestamp",
    "silver/pv_hourly": "ts_local",
    "silver/quarantine": "ts_local",
    "bronze/pv_live": "device_time",
    "silver/pv_live": "ts_local",
    "silver/quarantine_live": "ts_local",
}
REGISTER_SCHEMA = pa.schema([
    ("request_id", pa.string()), ("ticket", pa.string()), ("subject", pa.string()), ("table_path", pa.string()),
    ("rows_deleted", pa.int64()), ("delete_version", pa.int64()), ("files_vacuumed", pa.int64()),
    ("erased_at", pa.timestamp("us", tz="UTC")),
])


def _rows_on(dt: DeltaTable, col: str, day: date) -> int:
    t = dt.to_pyarrow_table(columns=[col])
    return pc.sum(pc.equal(pc.cast(t.column(col), pa.date32()), day)).as_py() or 0


def erase(day: date, ticket: str, settings: S3Settings | None = None, root: tuple[str, ...] = (),
          gov: Governance | None = None, dry_run: bool = False) -> list[dict]:
    s = settings or s3_settings()
    opts = s.storage_options
    gov = gov or Governance(settings=s)
    request_id, now, report = uuid.uuid4().hex[:8], datetime.now(UTC), []
    meta = CommitProperties(custom_metadata={"reason": "GDPR erasure", "ticket": ticket})
    changed: list[str] = []

    for path, col in TABLES.items():
        uri = s.table_uri(*root, *path.split("/"))
        if not DeltaTable.is_deltatable(uri, storage_options=opts):
            continue
        dt = DeltaTable(uri, storage_options=opts)
        n = _rows_on(dt, col, day)
        if n and not dry_run:
            dt.delete(f"CAST(\"{col}\" AS DATE) = '{day}'", commit_properties=meta)
            changed.append(uri)
        report.append({"table_path": "/".join([*root, path]), "rows_deleted": n,
                       "delete_version": DeltaTable(uri, storage_options=opts).version()})

    gold_prefix = (*root, "gold")
    if changed and not dry_run:
        silver_uri = s.table_uri(*root, "silver", "pv_hourly")
        if DeltaTable.is_deltatable(silver_uri, storage_options=opts):
            gold.run(settings=s, months=[f"{day:%Y-%m}"], silver=silver_uri,
                     quarantine=s.table_uri(*root, "silver", "quarantine"), gold_prefix=gold_prefix)
        gold.run_live(settings=s, live=s.table_uri(*root, "silver", "pv_live"), gold_prefix=gold_prefix)
        for name in [*gold.MARTS, *gold.LIVE_MARTS]:
            uri = s.table_uri(*gold_prefix, name)
            if DeltaTable.is_deltatable(uri, storage_options=opts):
                changed.append(uri)
                report.append({"table_path": "/".join([*gold_prefix, name]), "rows_deleted": None,
                               "delete_version": DeltaTable(uri, storage_options=opts).version()})

    vacuumed = {}
    for uri in changed if not dry_run else []:
        vacuumed[uri] = len(DeltaTable(uri, storage_options=opts).vacuum(
            retention_hours=0, enforce_retention_duration=False, dry_run=False))
    for r in report:
        r.update(request_id=request_id, ticket=ticket, subject=f"readings of {day}", erased_at=now,
                 files_vacuumed=vacuumed.get(s.table_uri(*r["table_path"].split("/")), 0))
    if not dry_run:
        write_deltalake(gov.uri("erasure_register"), pa.Table.from_pylist(report, schema=REGISTER_SCHEMA),
                        mode="append", storage_options=opts)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("day", type=date.fromisoformat, help="local day to erase, YYYY-MM-DD")
    ap.add_argument("--ticket", required=True, help="request reference, kept in the register and the commits")
    ap.add_argument("--dry-run", action="store_true", help="count the rows only; change nothing")
    args = ap.parse_args()
    if not args.dry_run:
        check_commit_guard()
    with batch_lock():
        report = erase(args.day, args.ticket, dry_run=args.dry_run)
    for r in report:
        print(f"{r['table_path']:<28} rows={r['rows_deleted']!s:<5} vacuumed={r['files_vacuumed']}")
    print("dry run: nothing changed" if args.dry_run else "done; logged in governance/erasure_register")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
