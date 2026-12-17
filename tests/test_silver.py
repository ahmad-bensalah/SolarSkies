"""T4: Silver on SeaweedFS: complete, incremental, and MERGE is repeatable."""

import uuid

import pyarrow.compute as pc
import pytest
from deltalake import DeltaTable

from solarskies import silver
from solarskies.bronze import load_all
from solarskies.config import s3_settings
from solarskies.sources import BATCHES
from solarskies.storage import ensure_bucket

pytestmark = [
    pytest.mark.infra,
    pytest.mark.skipif(not all(b.path.exists() for b in BATCHES), reason="data/raw not present"),
]


@pytest.fixture
def env():
    s = s3_settings()
    ensure_bucket(settings=s)
    run_id = uuid.uuid4().hex
    uris = dict(
        bronze=s.table_uri("_test", run_id, "bronze"),
        silver=s.table_uri("_test", run_id, "silver"),
        quarantine=s.table_uri("_test", run_id, "quarantine"),
    )
    return s, uris


def table(uri, s):
    return DeltaTable(uri, storage_options=s.storage_options)


def test_silver_plus_quarantine_equals_bronze(env):
    s, u = env
    load_all(uri=u["bronze"], settings=s)
    r = silver.run(settings=s, **u)
    assert r.silver_rows + r.quarantine_rows == 5832
    assert table(u["silver"], s).to_pyarrow_table().num_rows == r.silver_rows
    assert table(u["quarantine"], s).to_pyarrow_table().num_rows == r.quarantine_rows
    sv = table(u["silver"], s).to_pyarrow_table()
    assert pc.count_distinct(sv.column("ts_utc")).as_py() == sv.num_rows


def test_merge(env):
    """Replaying Silver inserts nothing: same rows, no new version."""
    s, u = env
    load_all(uri=u["bronze"], settings=s)
    first = silver.run(settings=s, **u)
    again = silver.run(settings=s, **u)
    assert again.batches == []
    assert again.silver_version == first.silver_version
    forced = silver.run(settings=s, reprocess=True, **u)        # MERGE sees every key already present
    assert table(u["silver"], s).to_pyarrow_table().num_rows == first.silver_rows
    assert table(u["quarantine"], s).to_pyarrow_table().num_rows == first.quarantine_rows
    assert forced.batches == sorted(b.batch_id for b in BATCHES)


def test_silver_incremental(env):
    """Batches 1-6, then 7-8: the second run only processes the new batches."""
    s, u = env
    load_all(batches=BATCHES[:6], uri=u["bronze"], settings=s)
    r1 = silver.run(settings=s, **u)
    load_all(batches=BATCHES, uri=u["bronze"], settings=s)
    r2 = silver.run(settings=s, **u)
    assert r1.batches == [b.batch_id for b in BATCHES[:6]]
    assert r2.batches == ["2026-07", "2026-08"]
    assert r2.bronze_rows_read == 720 + 744 + 744      # new batches + the batch before (rain lag), not all 8
    sv = table(u["silver"], s).to_pyarrow_table()
    assert sv.num_rows + table(u["quarantine"], s).to_pyarrow_table().num_rows == 5832
    assert "pv_imputed" in sv.column_names


def test_dim_site(env):
    """The reference dimension exists next to Silver, one row per site, and every fact row joins it."""
    s, u = env
    if not DeltaTable.is_deltatable(u["silver"], storage_options=s.storage_options):
        load_all(uri=u["bronze"], settings=s)
        silver.run(settings=s, **u)
    dim_uri = u["silver"].rsplit("/", 1)[0] + "/dim_site"
    dim = table(dim_uri, s)
    v = dim.version()
    assert silver.write_dim_site(dim_uri, s.storage_options) == v  # idempotent: nothing changed
    d = dim.to_pyarrow_table()
    facts = table(u["silver"], s).to_pyarrow_table(columns=["site_id"])
    assert d.num_rows == 1 and set(facts.column("site_id").to_pylist()) == set(d.column("site_id").to_pylist())


def test_incremental_equals_full(env):
    """Reading only new partitions (+ the previous batch) gives the same Silver as reading everything."""
    s, u = env
    load_all(batches=BATCHES[:6], uri=u["bronze"], settings=s)
    silver.run(settings=s, **u)
    load_all(batches=BATCHES, uri=u["bronze"], settings=s)
    silver.run(settings=s, **u)
    inc = table(u["silver"], s).to_pyarrow_table().sort_by("ts_utc")
    full, _, _ = silver.transform(table(u["bronze"], s).to_pyarrow_table())
    full = full.sort_by("ts_utc")
    cols = ["ts_utc", "pv_total_w", "rain_mm_hour", "pv_fill"]
    assert inc.select(cols).equals(full.select(cols))
