"""P5.5: lineage rows -> OpenLineage run events. Pure."""

import uuid
from datetime import UTC, datetime

import pyarrow as pa

from solarskies.governance import LINEAGE_SCHEMA
from solarskies.openlineage import to_events

ROWS = [
    {"run_id": "abc", "logged_at": datetime(2026, 12, 17, 10, tzinfo=UTC), "step": "bronze",
     "source_table": "file://data/raw/before_ays/merged_2026-01.csv", "source_version": None,
     "target_table": "bronze/pv_hourly", "target_version": 0, "batches": ["2026-01"], "rows": 744, "details": None},
    {"run_id": "abc", "logged_at": datetime(2026, 12, 17, 10, 1, tzinfo=UTC), "step": "silver",
     "source_table": "bronze/pv_hourly", "source_version": 0, "target_table": "silver/pv_hourly",
     "target_version": 1, "batches": ["2026-01"], "rows": 740, "details": None},
]


def test_events_follow_the_spec():
    events = to_events(pa.Table.from_pylist(ROWS, schema=LINEAGE_SCHEMA), "solarskies")
    assert [e["job"]["name"] for e in events] == ["bronze", "silver"]
    for e in events:
        assert e["eventType"] == "COMPLETE" and e["schemaURL"].endswith("RunEvent")
        uuid.UUID(e["run"]["runId"])                                   # a real UUID
        assert e["job"]["namespace"] == "solarskies" and e["producer"].startswith("https://")
    bronze, silver = events
    assert bronze["inputs"][0]["namespace"] == "file://data" and bronze["inputs"][0]["name"].endswith("2026-01.csv")
    assert silver["inputs"][0] == {"namespace": "s3://solarskies", "name": "bronze/pv_hourly", "facets": {
        "version": {"_producer": silver["producer"], "_schemaURL": silver["inputs"][0]["facets"]["version"]["_schemaURL"],
                    "datasetVersion": "0"}}}
    assert silver["outputs"][0]["facets"]["version"]["datasetVersion"] == "1"


def test_run_ids_are_stable():
    t = pa.Table.from_pylist(ROWS, schema=LINEAGE_SCHEMA)
    assert [e["run"]["runId"] for e in to_events(t, "b")] == [e["run"]["runId"] for e in to_events(t, "b")]
