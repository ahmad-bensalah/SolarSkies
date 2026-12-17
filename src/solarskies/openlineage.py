"""Export governance/lineage (+ lineage_stream) as OpenLineage run events, readable by Marquez and other
OpenLineage tools.

One COMPLETE event per lineage row: job = the step (bronze, silver, gold, ...), input = the source table at
its version, output = the target table at its version. Delta tables are named by their path in the bucket
(namespace s3://<bucket>); source files keep their file:// name. Run ids are UUIDs derived from the
SolarSkies run_id, so re-exporting gives the same events (Marquez de-duplicates them).

Run: uv run python -m solarskies.openlineage                 # -> docs/lineage.openlineage.jsonl
     OPENLINEAGE_URL=http://localhost:5000 uv run python -m solarskies.openlineage   # POST to Marquez
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime

import pyarrow as pa
import requests
from deltalake import DeltaTable

from solarskies.config import ROOT, S3Settings, s3_settings
from solarskies.governance import Governance

PRODUCER = "https://github.com/ahmad-bensalah/SolarSkies"
RUN_EVENT = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/definitions/RunEvent"
VERSION_FACET = "https://openlineage.io/spec/facets/1-0-1/DatasetVersionDatasetFacet.json"
JOB_NAMESPACE = "solarskies"


def _dataset(name: str, version: int | None, bucket: str) -> dict:
    if "://" in name:                                    # file://data/raw/... or kafka://pv.raw
        scheme, rest = name.split("://", 1)
        ns, ds_name = f"{scheme}://{rest.split('/', 1)[0]}", rest.split("/", 1)[-1]
    else:
        ns, ds_name = f"s3://{bucket}", name
    out: dict = {"namespace": ns, "name": ds_name, "facets": {}}
    if version is not None:
        out["facets"]["version"] = {"_producer": PRODUCER, "_schemaURL": VERSION_FACET,
                                    "datasetVersion": str(version)}
    return out


def to_events(lineage: pa.Table, bucket: str) -> list[dict]:
    """Pure: lineage rows -> OpenLineage RunEvents."""
    events = []
    for r in lineage.to_pylist():
        run_id = uuid.uuid5(uuid.NAMESPACE_URL, f"solarskies:{r['run_id']}:{r['step']}:{r['target_table']}")
        logged: datetime = r["logged_at"]
        facets = {}
        if r.get("batches"):
            facets["solarskies"] = {"_producer": PRODUCER, "_schemaURL": f"{PRODUCER}#lineage",
                                    "batches": r["batches"], "rows": r["rows"], "run_id": r["run_id"]}
        events.append({
            "eventType": "COMPLETE",
            "eventTime": logged.isoformat(),
            "producer": PRODUCER,
            "schemaURL": RUN_EVENT,
            "run": {"runId": str(run_id), "facets": facets},
            "job": {"namespace": JOB_NAMESPACE, "name": r["step"], "facets": {}},
            "inputs": [_dataset(r["source_table"], r["source_version"], bucket)] if r["source_table"] else [],
            "outputs": [_dataset(r["target_table"], r["target_version"], bucket)],
        })
    return sorted(events, key=lambda e: e["eventTime"])


def read_lineage(settings: S3Settings, gov: Governance | None = None) -> pa.Table:
    gov = gov or Governance(settings=settings)
    tables = [DeltaTable(gov.uri(n), storage_options=settings.storage_options).to_pyarrow_table()
              for n in ("lineage", "lineage_stream")
              if DeltaTable.is_deltatable(gov.uri(n), storage_options=settings.storage_options)]
    return pa.concat_tables(tables) if tables else pa.table({})


def emit(events: list[dict], url: str) -> int:
    """POST each event to an OpenLineage endpoint (Marquez: <url>/api/v1/lineage)."""
    for e in events:
        requests.post(f"{url.rstrip('/')}/api/v1/lineage", json=e, timeout=10).raise_for_status()
    return len(events)


def main() -> None:
    s = s3_settings()
    lineage = read_lineage(s)
    events = to_events(lineage, s.bucket) if lineage.num_rows else []
    if url := os.environ.get("OPENLINEAGE_URL"):
        print(f"{emit(events, url)} events -> {url}")
        return
    out = ROOT / "docs" / "lineage.openlineage.jsonl"
    out.write_text("".join(json.dumps(e) + "\n" for e in events))
    print(f"{len(events)} events -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    from solarskies.cli import run as cli_run
    cli_run(main)
