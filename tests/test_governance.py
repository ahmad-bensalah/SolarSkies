"""T7: lineage, quality log and catalog cover every step and every table."""

import json
import uuid

import duckdb
import pytest
from deltalake import DeltaTable

from solarskies import gold, silver
from solarskies.bronze import load_all
from solarskies.config import s3_settings
from solarskies.governance import Governance, build_catalog, catalog_markdown
from solarskies.sources import BATCHES
from solarskies.storage import ensure_bucket

pytestmark = [
    pytest.mark.infra,
    pytest.mark.skipif(not all(b.path.exists() for b in BATCHES), reason="data/raw not present"),
]


@pytest.fixture(scope="module")
def env():
    s = s3_settings()
    ensure_bucket(settings=s)
    root = ("_test", uuid.uuid4().hex)
    gov = Governance(settings=s, prefix=(*root, "governance"))
    u = {k: s.table_uri(*root, *k.split(".")) for k in ("bronze.pv_hourly", "silver.pv_hourly", "silver.quarantine")}
    load_all(uri=u["bronze.pv_hourly"], settings=s, gov=gov)
    silver.run(settings=s, bronze=u["bronze.pv_hourly"], silver=u["silver.pv_hourly"],
               quarantine=u["silver.quarantine"], gov=gov)
    gold.run(settings=s, silver=u["silver.pv_hourly"], quarantine=u["silver.quarantine"],
             gold_prefix=(*root, "gold"), gov=gov)
    read = lambda name: DeltaTable(gov.uri(name), storage_options=s.storage_options).to_pyarrow_table()
    return s, root, gov, read


def test_lineage_covers_every_step(env):
    _, root, _, read = env
    lineage = read("lineage")
    steps = duckdb.sql("SELECT step, count(*) FROM lineage GROUP BY 1 ORDER BY 1").fetchall()
    assert dict(steps) == {"bronze": 8, "silver": 1, "quarantine": 1, "gold": 3}
    bronze_rows = duckdb.sql("SELECT sum(rows) FROM lineage WHERE step = 'bronze'").fetchall()[0][0]
    assert bronze_rows == 5832
    silver_row = duckdb.sql("SELECT source_version, batches FROM lineage WHERE step = 'silver'").fetchall()[0]
    assert silver_row[0] == 7 and len(silver_row[1]) == 8      # read Bronze v7, all 8 batches
    first = duckdb.sql("SELECT source_table FROM lineage WHERE step='bronze' ORDER BY target_version LIMIT 1").fetchall()[0][0]
    assert first == "file://data/raw/before_ays/merged_2026-01.csv"
    assert lineage.num_rows == 13


def test_quality_log(env):
    _, _, _, read = env
    q = read("quality")
    assert q.num_rows == 8 * 7                                  # 8 batches x 7 rules
    per_batch = dict(duckdb.sql("SELECT batch_id, max(rows_checked) FROM q GROUP BY 1").fetchall())
    assert sum(per_batch.values()) == 5832
    total_failed = duckdb.sql("SELECT sum(rows_failed) FROM q").fetchall()[0][0]
    assert total_failed > 0


def test_catalog_complete(env):
    s, root, gov, _ = env
    catalog = build_catalog(settings=s, prefix=gov.prefix, root="/".join(root) + "/")
    names = set(catalog.column("table_path").to_pylist())
    base = "/".join(root)
    expected = {f"{base}/{t}" for t in [
        "bronze/pv_hourly", "silver/pv_hourly", "silver/quarantine", "silver/dim_site",
        "gold/daily_yield", "gold/weather_vs_pv", "gold/performance_ratio",
        "governance/lineage", "governance/quality",
    ]}
    assert names == expected
    rows = {r["table_path"]: r for r in catalog.to_pylist()}
    assert rows[f"{base}/bronze/pv_hourly"]["rows"] == 5832
    assert rows[f"{base}/silver/pv_hourly"]["rows"] + rows[f"{base}/silver/quarantine"]["rows"] == 5832
    assert rows[f"{base}/bronze/pv_hourly"]["partition_columns"] == ["_batch_id"]
    assert all(json.loads(r["columns"]) for r in catalog.to_pylist())
    types = json.loads(rows[f"{base}/silver/pv_hourly"]["columns"])
    assert types["pv_total_w"] == "double" and not any("arro3" in t for t in types.values())
    assert "| Table |" in catalog_markdown(catalog)


@pytest.mark.realdata
def test_quality_and_silver_counts_real(env):
    s, root, gov, read = env
    q = read("quality")
    assert duckdb.sql("SELECT sum(rows_failed) FROM q").fetchall()[0][0] == 101
    sv = DeltaTable(s.table_uri(*root, "silver", "pv_hourly"), storage_options=s.storage_options)
    assert sv.to_pyarrow_table().num_rows == 5731
