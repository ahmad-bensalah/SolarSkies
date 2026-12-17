"""T8: the business questions return the expected answers; the DuckDB snapshot for Superset is complete."""

import uuid
from datetime import date

import duckdb
import pytest
from deltalake import DeltaTable

from solarskies import analysis, gold, silver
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
    root = ("_test", uuid.uuid4().hex)
    u = {k: s.table_uri(*root, k) for k in ("bronze", "silver", "quarantine")}
    load_all(uri=u["bronze"], settings=s)
    silver.run(settings=s, **u)
    gold.run(settings=s, silver=u["silver"], quarantine=u["quarantine"], gold_prefix=(*root, "gold"))
    tables = analysis.gold_tables(s, gold_prefix=(*root, "gold"))
    sv = DeltaTable(u["silver"], storage_options=s.storage_options).to_pyarrow_table()
    return tables, sv, analysis.run_questions(analysis.connect(tables))


def rows(results, name):
    return results[name][1].to_pylist()


def test_questions(env):
    _, _, results = env
    assert 6 <= len(results) <= 8
    assert all(t.num_rows > 0 for _, t in results.values())


def test_q1_energy_matches_silver(env):
    _, sv, results = env
    q1 = rows(results, "q1_monthly_energy")
    silver_kwh = duckdb.sql("SELECT sum(pv_total_w)/1000 FROM sv").fetchall()[0][0]
    assert len(q1) == 8
    assert sum(r["energy_kwh"] for r in q1) == pytest.approx(silver_kwh, abs=0.05)
    assert all(3 < r["kwh_per_kwp_day"] < 6 for r in q1)        # plausible for 1 kWp in Sfax


def test_q6_finds_full_day_outages(env):
    _, _, results = env
    outages = {r["day"] for r in rows(results, "q6_underperformance") if r["issue"] == "inverter outage"}
    assert {date(2026, 2, 24), date(2026, 2, 25), date(2026, 4, 4), date(2026, 4, 5)} <= outages


def test_q7_availability_counts_missing_daylight(env):
    _, _, results = env
    av = {r["month"]: r["daylight_measured_pct"] for r in rows(results, "q7_data_reliability")}
    assert av["2026-02"] < 95 and av["2026-04"] < 95           # outage months
    assert av["2026-03"] == 100.0


def test_q5_rain_lowers_output(env):
    _, _, results = env
    q5 = {r["day_type"]: r["energy_vs_month_median"] for r in rows(results, "q5_rain_effect")}
    assert q5["rainy (>= 1 mm)"] < q5["dry"]


def test_publish_duckdb(env, tmp_path):
    tables, sv, _ = env
    path = analysis.publish_duckdb({**tables, "silver_pv_hourly": sv}, tmp_path / "solarskies.duckdb")
    con = duckdb.connect(str(path), read_only=True)
    counts = dict(con.sql("SELECT table_name, estimated_size FROM duckdb_tables()").fetchall())
    assert set(counts) == {"daily_yield", "weather_vs_pv", "performance_ratio", "silver_pv_hourly"}
    assert con.sql("SELECT count(*) FROM daily_yield").fetchall()[0][0] == 243
    assert not (tmp_path / "solarskies.tmp.duckdb").exists()
