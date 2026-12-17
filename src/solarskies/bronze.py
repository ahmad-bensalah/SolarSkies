"""T2: load monthly batches into the Bronze Delta table (append, one partition per batch).

- Raw values, as received. Only metadata columns are added.
- Idempotent: a batch already in the table is skipped. force=True replaces its partition.
- Schema evolution: batch 2026-07 brings PV_imputed; the table schema is merged.

Run: uv run python -m solarskies.bronze [--force]
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from solarskies.config import S3Settings, s3_settings
from solarskies.governance import Governance
from solarskies.sources import BATCHES, Batch, read_batch
from solarskies.storage import ensure_bucket

BRONZE_TABLE = ("bronze", "pv_hourly")
PARTITION = "_batch_id"


@dataclass(frozen=True)
class LoadResult:
    batch_id: str
    action: str        # "loaded" | "skipped" | "replaced"
    rows: int
    version: int       # table version after this batch


def bronze_uri(settings: S3Settings | None = None) -> str:
    return (settings or s3_settings()).table_uri(*BRONZE_TABLE)


def with_metadata(table: pa.Table, b: Batch, ingested_at: datetime) -> pa.Table:
    n = table.num_rows
    return (
        table
        .append_column(PARTITION, pa.array([b.batch_id] * n, pa.string()))
        .append_column("_source_file", pa.array([b.source_file] * n, pa.string()))
        .append_column("_ingested_at", pa.array([ingested_at] * n, pa.timestamp("us", tz="UTC")))
        .append_column("_schema_version", pa.array([b.schema_version] * n, pa.int8()))
        .append_column("_site_id", pa.array([b.site_id] * n, pa.string()))
    )


def loaded_batches(uri: str, storage_options: dict) -> set[str]:
    if not DeltaTable.is_deltatable(uri, storage_options=storage_options):
        return set()
    dt = DeltaTable(uri, storage_options=storage_options)
    return {p[PARTITION] for p in dt.partitions()}


def load_batch(
    b: Batch,
    uri: str | None = None,
    settings: S3Settings | None = None,
    force: bool = False,
    ingested_at: datetime | None = None,
    gov: Governance | None = None,
) -> LoadResult:
    s = settings or s3_settings()
    uri = uri or bronze_uri(s)
    opts = s.storage_options
    already = b.batch_id in loaded_batches(uri, opts)

    if already and not force:
        dt = DeltaTable(uri, storage_options=opts)
        return LoadResult(b.batch_id, "skipped", 0, dt.version())

    data = with_metadata(read_batch(b), b, ingested_at or datetime.now(UTC))
    if already:
        write_deltalake(
            uri, data, mode="overwrite", predicate=f"{PARTITION} = '{b.batch_id}'",
            schema_mode="merge", storage_options=opts,
        )
        action = "replaced"
    else:
        write_deltalake(
            uri, data, mode="append", partition_by=[PARTITION],
            schema_mode="merge", storage_options=opts,
        )
        action = "loaded"
    version = DeltaTable(uri, storage_options=opts).version()
    if gov:
        gov.lineage("bronze", target=uri, target_version=version, rows=data.num_rows, batches=[b.batch_id],
                    source=f"file://data/raw/{b.source_file}", action=action, schema_version=b.schema_version)
    return LoadResult(b.batch_id, action, data.num_rows, version)


def load_all(
    batches: list[Batch] | None = None,
    uri: str | None = None,
    settings: S3Settings | None = None,
    force: bool = False,
    gov: Governance | None = None,
) -> list[LoadResult]:
    s = settings or s3_settings()
    ensure_bucket(settings=s)
    return [load_batch(b, uri=uri, settings=s, force=force, gov=gov) for b in (batches or BATCHES)]


def main() -> None:
    ap = argparse.ArgumentParser(description="Load monthly batches into Bronze")
    ap.add_argument("--force", action="store_true", help="replace batches already loaded")
    args = ap.parse_args()
    for r in load_all(force=args.force, gov=Governance()):
        print(f"{r.batch_id}  {r.action:<8}  rows={r.rows:<4}  version={r.version}")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
