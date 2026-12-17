"""T5: Gold totals reconcile with Silver, and months are overwritten one partition at a time."""

import uuid

import duckdb
import pyarrow.compute as pc
import pytest
from deltalake import DeltaTable

from solarskies import gold, silver
from solarskies.bronze import load_all
from solarskies.config import s3_settings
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
    run_id = uuid.uuid4().hex
    u = dict(
        bronze=s.table_uri("_test", run_id, "bronze"),
        silver=s.table_uri("_test", run_id, "silver"),
        quarantine=s.table_uri("_test", run_id, "quarantine"),
    )
    load_all(uri=u["bronze"], settings=s)
    silver.run(settings=s, **u)
    prefix = ("_test", run_id, "gold")
    gold.run(settings=s, silver=u["silver"], quarantine=u["quarantine"], gold_prefix=prefix)
    read = lambda uri: DeltaTable(uri, storage_options=s.storage_options).to_pyarrow_table()
    return s, u, prefix, read


def mart(env, name):
    s, _, prefix, read = env
    return read(s.table_uri(*prefix, name))


def test_gold_reconcile(env):
    s, u, _, read = env
    sv = read(u["silver"])
    daily, pr, wx = mart(env, "daily_yield"), mart(env, "performance_ratio"), mart(env, "weather_vs_pv")
    silver_kwh = duckdb.sql("SELECT month, sum(pv_total_w)/1000 FROM sv GROUP BY 1 ORDER BY 1").fetchall()
    daily_kwh = duckdb.sql("SELECT month, sum(energy_kwh) FROM daily GROUP BY 1 ORDER BY 1").fetchall()
    pr_kwh = duckdb.sql("SELECT month, energy_kwh FROM pr ORDER BY 1").fetchall()
    for (m1, a), (m2, b), (m3, c) in zip(silver_kwh, daily_kwh, pr_kwh, strict=True):
        assert m1 == m2 == m3
        assert a == pytest.approx(b, abs=0.01) and a == pytest.approx(c, abs=0.01)
    assert pc.sum(daily.column("hours_in_silver")).as_py() == sv.num_rows
    daylight = duckdb.sql("SELECT count(*) FROM sv WHERE solar_radiation_wm2 > 50").fetchall()[0][0]
    assert pc.sum(wx.column("hours")).as_py() == daylight


def test_gold_daily_one_row_per_day(env):
    daily = mart(env, "daily_yield")
    assert daily.num_rows == 243                       # 1 Jan .. 31 Aug 2026
    assert pc.count_distinct(daily.column("day")).as_py() == 243


def test_performance_ratio_reconciles_quarantine(env):
    pr = mart(env, "performance_ratio")
    assert pr.num_rows == 8
    assert pc.sum(pr.column("quarantined_hours")).as_py() == \
        DeltaTable(env[1]["quarantine"], storage_options=env[0].storage_options).to_pyarrow_table().num_rows


@pytest.mark.realdata
def test_performance_ratio_plausible(env):
    pr = mart(env, "performance_ratio")
    ratios = dict(zip(pr.column("month").to_pylist(), pr.column("pr_ghi").to_pylist(), strict=True))
    # PR against horizontal radiation: about 0.8 in summer, above 1 in winter (tilted panels)
    assert all(0.4 < r < 2.0 for r in ratios.values()), ratios
    assert 0.6 < ratios["2026-06"] < 1.0
    assert ratios["2026-01"] > ratios["2026-06"]


def test_gold_overwrite_by_partition(env):
    s, u, prefix, read = env
    uri = s.table_uri(*prefix, "daily_yield")
    before = DeltaTable(uri, storage_options=s.storage_options)
    v0, rows0 = before.version(), before.to_pyarrow_table().num_rows
    files_other = {f for f in before.file_uris() if "month=2026-07" not in f}

    gold.run(settings=s, months=["2026-07"], silver=u["silver"], quarantine=u["quarantine"], gold_prefix=prefix)

    after = DeltaTable(uri, storage_options=s.storage_options)
    assert after.version() == v0 + 1                   # one overwrite commit for the one month
    assert after.to_pyarrow_table().num_rows == rows0   # no duplicates
    assert files_other <= set(after.file_uris())        # other months' files untouched
    last = after.history(1)[0]
    assert "2026-07" in str(last.get("operationParameters", {}).get("predicate", ""))
