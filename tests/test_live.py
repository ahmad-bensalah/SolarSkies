"""P2: live readings to Silver and Gold. Pure tests first; the last one runs on SeaweedFS."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta

import pyarrow as pa
import pytest
from deltalake import DeltaTable
from test_silver_rules import bronze as batch_bronze
from test_silver_rules import row as batch_row

from solarskies import gold, silver_live
from solarskies.silver import transform as batch_transform
from solarskies.stream.points import POINTS, POWER_PRIORITY, columns
from solarskies.stream.writer import LIVE_SCHEMA, Message, write_micro_batch

T0 = datetime(2026, 12, 11, 12, 0)          # local time, as the device reports it


def test_points_are_documented():
    for pid in POWER_PRIORITY:
        assert POINTS[pid].unit == "W" and POINTS[pid].column == "pv_total_w"


def test_power_point_priority_and_blanks():
    assert columns(json.dumps({"p13003": 300, "p51303": 412.5}))["pv_total_w"] == 412.5
    c = columns(json.dumps({"p51303": "--", "p13003": "298", "p51346": 2.4}))
    assert (c["pv_total_w"], c["power_point"], c["yield_today_kwh"]) == (298.0, "13003", 2.4)
    assert columns(json.dumps({"p13119": 50}))["pv_total_w"] is None            # load power is not PV output


def live_bronze(*readings, batch="stream-1"):
    """bronze/pv_live rows; each reading is (local device_time, points dict)."""
    now = datetime(2026, 12, 11, 12, tzinfo=UTC)
    rows = [{"ps_key": "1730443_55_1_1", "ps_id": 1730443, "device_time": t, "dev_fault_status": 4,
             "polled_at": now, "points_json": json.dumps(p), "_batch_id": batch, "_source_file": "kafka://pv.raw/0@0",
             "_ingested_at": now, "_kafka_partition": 0, "_kafka_offset": i, "_ingest_date": "2026-12-11"}
            for i, (t, p) in enumerate(readings)]
    return pa.Table.from_pylist(rows, schema=LIVE_SCHEMA)


def live_failed(points):
    good, bad, _ = silver_live.transform(live_bronze((T0, points)))
    return bad.column("failed_rules").to_pylist()[0] if bad.num_rows else []


def batch_failed(**overrides):
    good, bad, _ = batch_transform(batch_bronze(batch_row(**overrides)))
    return bad.column("failed_rules").to_pylist()[0] if bad.num_rows else []


@pytest.mark.parametrize("power", [480.0, 1500.0, -5.0, None])
def test_silver_live_rules_match_batch(power):
    """Same pv_total_w -> same pv_* rule verdicts as the batch path (live has no per-input values)."""
    live = live_failed({"p51303": power} if power is not None else {})
    pv_only = dict(PV1_Power_W=None, PV2_Power_W=None, PV1_Voltage_V=None, PV2_Voltage_V=None,
                   PV1_Current_A=None, PV2_Current_A=None, PV_Total_Power_W=power)
    assert live == batch_failed(**pv_only)
    assert live == ([] if power == 480.0 else
                    ["pv_missing_daylight"] if power is None else ["pv_out_of_range"])


def test_silver_live_utc_and_dedup():
    b = live_bronze((T0, {"p51303": 400}), (T0, {"p51303": 999}), (T0 + timedelta(minutes=5), {"p51303": 410}))
    good, bad, _ = silver_live.transform(b)
    assert good.num_rows == 2 and bad.num_rows == 0
    first = good.to_pylist()[0]
    assert first["ts_utc"] == datetime(2026, 12, 11, 11, 0, tzinfo=UTC)          # Africa/Tunis is UTC+1
    assert first["pv_total_w"] == 400 and first["power_point"] == "51303"       # first reading kept


def test_compute_live():
    readings = [(T0 + timedelta(minutes=5 * i), {"p51303": 600.0}) for i in range(12)]   # a full hour at 600 W
    readings += [(T0 + timedelta(hours=1, minutes=5 * i), {"p51303": 300.0}) for i in range(6)]
    good, _, _ = silver_live.transform(live_bronze(*readings))
    history = pa.Table.from_pylist([{"site_id": "1730443", "month": "2026-08", "day": date(2026, 8, 31),
                                     "energy_kwh": 4.2}])
    marts = gold.compute_live(good, history)
    hourly = marts["live_hourly"].to_pylist()
    assert [(h["hour_local"], h["readings"], h["coverage_pct"], h["energy_kwh"]) for h in hourly] == \
        [(12, 12, 100.0, 0.6), (13, 6, 50.0, 0.3)]
    daily = {(r["day"], r["source"]): r["energy_kwh"] for r in marts["energy_daily"].to_pylist()}
    assert daily == {(date(2026, 8, 31), "history"): 4.2, (date(2026, 12, 11), "live"): 0.9}


def test_energy_daily_prefers_history():
    good, _, _ = silver_live.transform(live_bronze((T0, {"p51303": 500.0})))
    history = pa.Table.from_pylist([{"site_id": "1730443", "month": "2026-12", "day": T0.date(), "energy_kwh": 3.0}])
    daily = gold.compute_live(good, history)["energy_daily"].to_pylist()
    assert [(r["source"], r["energy_kwh"]) for r in daily] == [("history", 3.0)]


@pytest.mark.infra
def test_live_end_to_end():
    from solarskies.config import s3_settings
    from solarskies.governance import Governance
    from solarskies.storage import ensure_bucket

    s = s3_settings()
    ensure_bucket(settings=s)
    root = ("_test", uuid.uuid4().hex)
    uri = lambda *p: s.table_uri(*root, *p)
    gov = Governance(settings=s, prefix=(*root, "governance"))

    def msg(i, power):
        body = {"ps_key": "1730443_55_1_1", "ps_id": 1730443, "device_time": f"20261211{12 + i // 12:02d}{5 * (i % 12):02d}00",
                "dev_fault_status": 4, "polled_at": "2026-12-11T12:00:00+00:00", "points": {"p51303": power}}
        return Message(json.dumps(body).encode(), 0, i)

    write_micro_batch([msg(i, 500.0) for i in range(6)], uri("bronze", "pv_live"), s)
    write_micro_batch([msg(i, 500.0) for i in range(6, 12)] + [msg(12, 2000.0)], uri("bronze", "pv_live"), s)
    r = silver_live.run(settings=s, bronze=uri("bronze", "pv_live"), silver=uri("silver", "pv_live"),
                        quarantine=uri("silver", "quarantine_live"), gov=gov)
    assert len(r.batches) == 2 and r.silver_rows == 12 and r.quarantine_rows == 1
    assert r.rule_counts["pv_out_of_range"] == 1
    again = silver_live.run(settings=s, bronze=uri("bronze", "pv_live"), silver=uri("silver", "pv_live"),
                            quarantine=uri("silver", "quarantine_live"))
    assert again.batches == []                                            # incremental: nothing new

    versions = gold.run_live(settings=s, live=uri("silver", "pv_live"), gold_prefix=(*root, "gold"), gov=gov)
    assert set(versions) == {"live_hourly", "energy_daily"}
    hourly = DeltaTable(uri("gold", "live_hourly"), storage_options=s.storage_options).to_pyarrow_table().to_pylist()
    assert [(h["readings"], h["energy_kwh"]) for h in hourly] == [(12, 0.5)]
    daily = DeltaTable(uri("gold", "energy_daily"), storage_options=s.storage_options).to_pyarrow_table().to_pylist()
    assert [(d["source"], d["energy_kwh"]) for d in daily] == [("live", 0.5)]


def test_site_id_comes_from_the_reading():
    b = live_bronze((T0, {"p51303": 400.0}))
    other = b.set_column(b.schema.get_field_index("ps_id"), "ps_id", pa.array([9999999], pa.int64()))
    other = other.set_column(other.schema.get_field_index("ps_key"), "ps_key", pa.array(["9999999_55_1_1"]))
    good, _, _ = silver_live.transform(pa.concat_tables([b, other]))
    assert sorted(good.column("site_id").to_pylist()) == ["1730443", "9999999"]


def test_batch_site_id_defaults_for_old_bronze():
    from test_silver_rules import bronze, row
    good, _, _ = batch_transform(bronze(row()))                     # Bronze written before _site_id existed
    assert good.column("site_id").to_pylist() == ["1730443"]
    with_site = bronze(row()).append_column("_site_id", pa.array(["4242"]))
    assert batch_transform(with_site)[0].column("site_id").to_pylist() == ["4242"]
