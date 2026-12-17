"""P3: quality gate before Gold, CHECK constraints on the real Silver, GDPR erasure, source contracts."""

import uuid
from datetime import date, datetime, timedelta

import pyarrow as pa
import pyarrow.compute as pc
import pytest
from deltalake import DeltaTable, write_deltalake

from solarskies import erasure, gold, silver
from solarskies.pipeline import quality_gate
from solarskies.sources import SCHEMA_V1, Batch, ContractError, read_batch

# ---- 3.1 gate --------------------------------------------------------------------------------------


def test_gate_blocks_gold():
    stats = {"2026-01": (744, 3), "2026-02": (672, 200), "2026-03": (744, 0)}
    blocked = quality_gate(stats, max_pct=20.0)
    assert list(blocked) == ["2026-02"] and blocked["2026-02"] == pytest.approx(29.76, abs=0.01)
    assert quality_gate(stats, max_pct=30.0) == {}


def test_gate_counts_per_batch_from_transform():
    from test_silver_rules import bronze, row
    t0 = datetime(2026, 6, 1, 12)
    rows = [row(Timestamp=t0 + timedelta(hours=i)) for i in range(4)]
    rows.append(row(Timestamp=t0 + timedelta(hours=4), Humidity_pct=120.0))
    good, bad, _ = silver.transform(bronze(*rows))
    assert silver.batch_stats(good, bad) == {"2026-06": (5, 1)}


# ---- 3.4 contracts ---------------------------------------------------------------------------------


def write_csv(path, hours, start=datetime(2026, 1, 1)):
    cols = SCHEMA_V1.names
    lines = [",".join(cols)]
    for h in hours:
        lines.append(",".join([(start + timedelta(hours=h)).strftime("%Y-%m-%d %H:%M:%S")] + ["1.0"] * (len(cols) - 1)))
    path.write_text("\n".join(lines) + "\n")
    return Batch("2026-01", path, SCHEMA_V1)


def test_contract_accepts_full_month(tmp_path):
    assert read_batch(write_csv(tmp_path / "ok.csv", range(744))).num_rows == 744


@pytest.mark.parametrize("hours, problem", [
    (range(743), "743 rows"),                                  # an hour missing
    ([*range(743), 5], "duplicate"),                           # an hour twice
    ([*range(743), 800], "outside 2026-01"),                   # a reading from February
])
def test_contract_rejects_drift(tmp_path, hours, problem):
    with pytest.raises(ContractError, match=problem):
        read_batch(write_csv(tmp_path / "bad.csv", hours))


# ---- 3.2 constraints and 3.3 erasure on SeaweedFS --------------------------------------------------


@pytest.fixture(scope="module")
def lake():
    from test_silver_rules import bronze, row

    from solarskies.config import s3_settings
    from solarskies.governance import Governance
    from solarskies.storage import ensure_bucket
    s = s3_settings()
    ensure_bucket(settings=s)
    root = ("_test", uuid.uuid4().hex)
    u = {k: s.table_uri(*root, *k.split("/")) for k in
         ("bronze/pv_hourly", "silver/pv_hourly", "silver/quarantine")}
    t0 = datetime(2026, 5, 11, 0)
    b = bronze(*[row(Timestamp=t0 + timedelta(hours=i)) for i in range(72)], batch="2026-05")   # 11-13 May
    write_deltalake(u["bronze/pv_hourly"], b, partition_by=["_batch_id"], storage_options=s.storage_options)
    silver.run(settings=s, bronze=u["bronze/pv_hourly"], silver=u["silver/pv_hourly"],
               quarantine=u["silver/quarantine"])
    gold.run(settings=s, silver=u["silver/pv_hourly"], quarantine=u["silver/quarantine"], gold_prefix=(*root, "gold"))
    return s, root, u, Governance(settings=s, prefix=(*root, "governance"))


@pytest.mark.infra
def test_silver_has_constraints(lake):
    s, _, u, _ = lake
    dt = DeltaTable(u["silver/pv_hourly"], storage_options=s.storage_options)
    names = {k.removeprefix("delta.constraints.") for k in dt.metadata().configuration if k.startswith("delta.")}
    assert set(silver.CONSTRAINTS) <= names
    bad = dt.to_pyarrow_table().slice(0, 1)
    bad = bad.set_column(bad.schema.get_field_index("pv_total_w"), "pv_total_w", pa.array([-1.0]))
    with pytest.raises(Exception, match="validation"):
        write_deltalake(u["silver/pv_hourly"], bad, mode="append", storage_options=s.storage_options)


def readable(uri, version, opts):
    try:
        DeltaTable(uri, version=version, storage_options=opts).to_pyarrow_table()
        return True
    except Exception:
        return False


@pytest.mark.infra
def test_erasure_real_tables(lake):
    s, root, u, gov = lake
    day = date(2026, 5, 12)
    report = erasure.erase(day, ticket="TEST-1", settings=s, root=root, gov=gov)
    opts = s.storage_options
    for path, col in [("bronze/pv_hourly", "Timestamp"), ("silver/pv_hourly", "ts_local"), ("gold/daily_yield", "day")]:
        t = DeltaTable(s.table_uri(*root, *path.split("/")), storage_options=opts).to_pyarrow_table()
        assert pc.sum(pc.equal(pc.cast(t.column(col), pa.date32()), day)).as_py() in (0, None), path
        assert not readable(s.table_uri(*root, *path.split("/")), 0, opts), path   # VACUUM removed old files
    by_table = {r["table_path"]: r for r in report}
    assert by_table[f"{'/'.join(root)}/bronze/pv_hourly"]["rows_deleted"] == 24
    assert by_table[f"{'/'.join(root)}/silver/pv_hourly"]["rows_deleted"] == 24
    # Gold was recomputed for May: the month totals no longer include the erased day
    pr = DeltaTable(s.table_uri(*root, "gold", "performance_ratio"), storage_options=opts).to_pyarrow_table()
    assert pr.to_pylist()[0]["days"] == 2
    register = DeltaTable(gov.uri("erasure_register"), storage_options=opts).to_pyarrow_table()
    assert set(register.column("ticket").to_pylist()) == {"TEST-1"}
