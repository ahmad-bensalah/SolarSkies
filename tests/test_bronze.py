"""T2: Bronze batch load is complete, partitioned, idempotent and evolves its schema."""

import uuid

import pyarrow.compute as pc
import pytest
from deltalake import DeltaTable

from solarskies.bronze import PARTITION, load_all, load_batch
from solarskies.config import s3_settings
from solarskies.sources import BATCHES, batch
from solarskies.storage import ensure_bucket

pytestmark = [
    pytest.mark.infra,
    pytest.mark.skipif(not all(b.path.exists() for b in BATCHES), reason="data/raw not present"),
]


@pytest.fixture(scope="module")
def settings():
    s = s3_settings()
    ensure_bucket(settings=s)
    return s


@pytest.fixture
def uri(settings):
    return settings.table_uri("_test", f"bronze_{uuid.uuid4().hex}")


@pytest.fixture(scope="module")
def full(settings):
    """One Bronze table with all 8 batches, shared by the read-only tests."""
    uri = settings.table_uri("_test", f"bronze_full_{uuid.uuid4().hex}")
    results = load_all(uri=uri, settings=settings)
    return uri, results, DeltaTable(uri, storage_options=settings.storage_options)


def test_bronze_loads_all_rows(full):
    _, results, dt = full
    assert [r.action for r in results] == ["loaded"] * 8
    assert dt.to_pyarrow_table().num_rows == 5832
    assert dt.version() == 7  # one commit per batch: versions 0..7


def test_bronze_partitioned_by_batch(full):
    _, _, dt = full
    assert dt.metadata().partition_columns == [PARTITION]
    assert {p[PARTITION] for p in dt.partitions()} == {b.batch_id for b in BATCHES}


def test_bronze_metadata_columns(full):
    _, _, dt = full
    t = dt.to_pyarrow_table()
    for col in ["_batch_id", "_source_file", "_ingested_at", "_schema_version", "_site_id"]:
        assert t.column(col).null_count == 0, col
    jul = t.filter(pc.equal(t.column(PARTITION), "2026-07"))
    assert set(jul.column("_source_file").to_pylist()) == {"after_ays/merged_2026-07.csv"}


def test_bronze_schema_evolution(full, settings):
    """PV_imputed arrives with 2026-07: older rows have null, newer rows have 0/1."""
    uri, _, dt = full
    t = dt.to_pyarrow_table()
    old = t.filter(pc.less(t.column(PARTITION), "2026-07"))
    new = t.filter(pc.greater_equal(t.column(PARTITION), "2026-07"))
    assert old.column("PV_imputed").null_count == old.num_rows
    assert new.column("PV_imputed").null_count == 0
    # version 5 (after 2026-06) did not have the column yet
    v5 = DeltaTable(uri, version=5, storage_options=settings.storage_options)
    assert "PV_imputed" not in v5.schema().to_arrow().names


@pytest.mark.realdata
def test_bronze_imputed_hours_real(full):
    _, _, dt = full
    t = dt.to_pyarrow_table()
    assert pc.sum(t.filter(pc.greater_equal(t.column(PARTITION), "2026-07")).column("PV_imputed")).as_py() == 37


def test_bronze_idempotent(uri, settings):
    first = load_all(batches=BATCHES[:3], uri=uri, settings=settings)
    second = load_all(batches=BATCHES[:3], uri=uri, settings=settings)
    dt = DeltaTable(uri, storage_options=settings.storage_options)
    assert [r.action for r in second] == ["skipped"] * 3
    assert second[-1].version == first[-1].version  # no new commit
    assert dt.to_pyarrow_table().num_rows == 744 + 672 + 744


def test_bronze_force_replaces_partition(uri, settings):
    load_batch(batch("2026-01"), uri=uri, settings=settings)
    load_batch(batch("2026-02"), uri=uri, settings=settings)
    r = load_batch(batch("2026-01"), uri=uri, settings=settings, force=True)
    t = DeltaTable(uri, storage_options=settings.storage_options).to_pyarrow_table()
    assert r.action == "replaced"
    assert t.num_rows == 744 + 672
    assert pc.count_distinct(t.column("Timestamp")).as_py() == t.num_rows
