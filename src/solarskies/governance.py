"""T7: governance. Three Delta tables under governance/:

  lineage         one row per batch-pipeline write: step, source table@version, target table@version, batches, rows
  lineage_stream  the same for the stream writer: a table of its own, because SeaweedFS has no commit lock
                  and two processes appending to one Delta table at once can lose a commit
  quality   one row per (Silver run, batch, rule): rows checked, rows failed
  catalog   one row per Delta table in the bucket: layer, version, rows, partitions, schema, constraints

The pipeline steps log here when given a Governance object (the CLIs always pass one).
Run: uv run python -m solarskies.governance   (rebuilds the catalog and prints docs/catalog.md)
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from solarskies.config import ROOT, S3Settings, s3_settings
from solarskies.storage import s3_client

LINEAGE_SCHEMA = pa.schema([
    ("run_id", pa.string()), ("logged_at", pa.timestamp("us", tz="UTC")), ("step", pa.string()),
    ("source_table", pa.string()), ("source_version", pa.int64()),
    ("target_table", pa.string()), ("target_version", pa.int64()),
    ("batches", pa.list_(pa.string())), ("rows", pa.int64()), ("details", pa.string()),
])
QUALITY_SCHEMA = pa.schema([
    ("run_id", pa.string()), ("logged_at", pa.timestamp("us", tz="UTC")), ("batch_id", pa.string()),
    ("rule", pa.string()), ("rows_checked", pa.int64()), ("rows_failed", pa.int64()),
    ("fail_pct", pa.float64()), ("description", pa.string()),
])
CATALOG_SCHEMA = pa.schema([
    ("table_path", pa.string()), ("layer", pa.string()), ("name", pa.string()), ("version", pa.int64()),
    ("rows", pa.int64()), ("files", pa.int64()), ("partition_columns", pa.list_(pa.string())),
    ("columns", pa.string()), ("constraints", pa.string()), ("last_operation", pa.string()),
    ("last_commit", pa.timestamp("ms", tz="UTC")), ("cataloged_at", pa.timestamp("us", tz="UTC")),
])
SKIP_PREFIXES = ("_test/", "governance/catalog/")


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Governance:
    settings: S3Settings = field(default_factory=s3_settings)
    prefix: tuple[str, ...] = ("governance",)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def uri(self, name: str) -> str:
        return self.settings.table_uri(*self.prefix, name)

    def _append(self, name: str, rows: list[dict], schema: pa.Schema) -> None:
        if rows:
            write_deltalake(self.uri(name), pa.Table.from_pylist(rows, schema=schema), mode="append",
                            storage_options=self.settings.storage_options)

    def table_name(self, uri: str) -> str:
        """s3://bucket/silver/pv_hourly -> silver/pv_hourly; other URIs are kept as they are."""
        if uri.startswith("s3://"):
            return uri[len("s3://"):].split("/", 1)[-1]
        return uri

    def lineage(self, step: str, target: str, target_version: int, rows: int, batches: list[str],
                source: str | None = None, source_version: int | None = None, table: str = "lineage",
                **details) -> None:
        self._append(table, [{
            "run_id": self.run_id, "logged_at": _now(), "step": step,
            "source_table": self.table_name(source) if source else None, "source_version": source_version,
            "target_table": self.table_name(target), "target_version": target_version,
            "batches": batches, "rows": rows, "details": json.dumps(details, default=str) if details else None,
        }], LINEAGE_SCHEMA)

    def quality(self, checked_per_batch: dict[str, int], failed: dict[tuple[str, str], int],
                rules: list) -> None:
        now = _now()
        rows = []
        for batch_id, checked in sorted(checked_per_batch.items()):
            for r in rules:
                n = failed.get((batch_id, r.name), 0)
                rows.append({"run_id": self.run_id, "logged_at": now, "batch_id": batch_id, "rule": r.name,
                             "rows_checked": checked, "rows_failed": n,
                             "fail_pct": round(100 * n / checked, 3) if checked else 0.0,
                             "description": r.description})
        self._append("quality", rows, QUALITY_SCHEMA)


def discover_tables(settings: S3Settings | None = None, root: str = "") -> list[str]:
    """Every Delta table (a folder holding _delta_log/) under root, as bucket-relative paths.
    With no root, test tables (_test/) and the catalog itself are skipped."""
    s = settings or s3_settings()
    found: set[str] = set()
    pages = s3_client(s).get_paginator("list_objects_v2").paginate(Bucket=s.bucket, Prefix=root)
    for page in pages:
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if "/_delta_log/" not in key or key.split("/_delta_log/", 1)[0].endswith("governance/catalog"):
                continue
            if not root and key.startswith(SKIP_PREFIXES):
                continue
            found.add(key.split("/_delta_log/", 1)[0])
    return sorted(found)


def build_catalog(settings: S3Settings | None = None, prefix: tuple[str, ...] = ("governance",),
                  root: str = "") -> pa.Table:
    """Scan the bucket (or root) and overwrite <prefix>/catalog with one row per Delta table."""
    s = settings or s3_settings()
    opts, now, rows = s.storage_options, _now(), []
    for path in discover_tables(s, root):
        dt = DeltaTable(s.table_uri(path), storage_options=opts)
        meta, last = dt.metadata(), dt.history(1)[0]
        actions = dt.get_add_actions(flatten=True)
        n_rows = actions.column("num_records").to_pylist() if "num_records" in actions.column_names else []
        layer, _, name = path[len(root):].lstrip("/").partition("/")
        rows.append({
            "table_path": path, "layer": layer, "name": name, "version": dt.version(),
            "rows": sum(x or 0 for x in n_rows), "files": len(dt.file_uris()),
            "partition_columns": list(meta.partition_columns),
            "columns": json.dumps({f.name: str(f.type) for f in pa.schema(dt.schema().to_arrow())}),
            "constraints": json.dumps({k: v for k, v in meta.configuration.items() if k.startswith("delta.constraints.")}),
            "last_operation": last.get("operation"),
            "last_commit": datetime.fromtimestamp(last["timestamp"] / 1000, UTC),
            "cataloged_at": now,
        })
    table = pa.Table.from_pylist(rows, schema=CATALOG_SCHEMA)
    write_deltalake(s.table_uri(*prefix, "catalog"), table, mode="overwrite", schema_mode="overwrite",
                    storage_options=opts)
    return table


def catalog_markdown(catalog: pa.Table) -> str:
    lines = ["# SolarSkies: data catalog", "",
             f"Generated {_now():%Y-%m-%d %H:%M} UTC by `python -m solarskies.governance`.", "",
             "| Table | Version | Rows | Files | Partitions | Columns | Constraints | Last operation |",
             "|---|---|---|---|---|---|---|---|"]
    for r in catalog.to_pylist():
        cons = ", ".join(f"`{v}`" for v in json.loads(r["constraints"]).values()) or "-"
        lines.append(f"| `{r['table_path']}` | {r['version']} | {r['rows']:,} | {r['files']} | "
                     f"{', '.join(r['partition_columns']) or '-'} | {len(json.loads(r['columns']))} | {cons} | "
                     f"{r['last_operation']} |")
    lines += ["", "## Schemas", ""]
    for r in catalog.to_pylist():
        lines.append(f"<details><summary><code>{r['table_path']}</code></summary>\n")
        lines += [f"- `{k}`: {v}" for k, v in json.loads(r["columns"]).items()]
        lines.append("\n</details>\n")
    return "\n".join(lines)


def main() -> None:
    catalog = build_catalog()
    out = ROOT / "docs" / "catalog.md"
    out.write_text(catalog_markdown(catalog))
    for r in catalog.to_pylist():
        print(f"{r['table_path']:<32} v{r['version']:<4} rows={r['rows']:<6} files={r['files']}")
    print(f"catalog: {catalog.num_rows} tables -> governance/catalog and {Path(out).relative_to(ROOT)}")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
