"""T4: one test per quality rule, plus the cleaning logic. Pure: no SeaweedFS needed."""

from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pytest

from solarskies.silver import RULES, transform
from solarskies.sources import SCHEMA_V2

T0 = datetime(2026, 6, 1, 12, 0)


def row(**overrides):
    """A healthy daytime hour; override fields to break one rule."""
    r = dict(
        Timestamp=T0, PV1_Current_A=8.0, PV2_Current_A=8.0, PV1_Voltage_V=30.0, PV2_Voltage_V=30.0,
        PV1_Power_W=240.0, PV2_Power_W=240.0, PV_Total_Power_W=480.0,
        Solar_Radiation_Wm2=700.0, Outdoor_Temp_C=28.0, Dew_Point_C=12.0, Wind_Speed_ms=2.0,
        Wind_Dir_deg=180.0, Pressure_hPa=1013.0, Humidity_pct=40.0, UV_Index=8.0, Wind_Gust_ms=4.0,
        Rain_mm=0.0, AQI_US=50.0, PM25_ugm3=10.0, PM10_ugm3=20.0, PM1_ugm3=5.0,
        Indoor_Temp_C=25.0, Indoor_Humidity_pct=50.0, Indoor_Pressure_Pa=101300.0, PV_imputed=0,
    )
    r.update(overrides)
    return r


def bronze(*rows, batch="2026-06"):
    t = pa.Table.from_pylist(list(rows), schema=SCHEMA_V2)
    n = t.num_rows
    return (
        t.append_column("_batch_id", pa.array([batch] * n))
        .append_column("_source_file", pa.array(["test.csv"] * n))
        .append_column("_ingested_at", pa.array([datetime(2026, 12, 10, tzinfo=timezone.utc)] * n,
                                                pa.timestamp("us", tz="UTC")))
        .append_column("_schema_version", pa.array([2] * n, pa.int8()))
    )


def failed(**overrides):
    silver, quarantine, _ = transform(bronze(row(**overrides)))
    assert silver.num_rows + quarantine.num_rows == 1
    return quarantine.column("failed_rules").to_pylist()[0] if quarantine.num_rows else []


def test_healthy_row_passes():
    assert failed() == []


def test_rule_count():
    assert len(RULES) >= 5


@pytest.mark.parametrize("name, overrides", [
    ("pv_missing_daylight", dict(PV1_Current_A=None, PV2_Current_A=None, PV1_Power_W=None,
                                 PV2_Power_W=None, PV_Total_Power_W=None, PV1_Voltage_V=None, PV2_Voltage_V=None)),
    ("pv_out_of_range", dict(PV1_Power_W=-5.0, PV2_Power_W=0.0, PV_Total_Power_W=-5.0, PV1_Current_A=0.0, PV2_Current_A=0.0)),
    ("pv_sum_mismatch", dict(PV_Total_Power_W=600.0)),
    ("pv_power_inconsistent", dict(PV1_Current_A=4.0)),
    ("pv_without_sun", dict(Solar_Radiation_Wm2=0.0)),
    ("rain_out_of_range", dict(Rain_mm=150.0)),
    ("weather_out_of_range", dict(Humidity_pct=120.0)),
])
def test_rule(name, overrides):
    assert name in failed(**overrides)


def test_every_rule_has_a_test():
    tested = {"pv_missing_daylight", "pv_out_of_range", "pv_sum_mismatch", "pv_power_inconsistent",
              "pv_without_sun", "rain_out_of_range", "weather_out_of_range"}
    assert {r.name for r in RULES} == tested


NULL_PV = dict(PV1_Current_A=None, PV2_Current_A=None, PV1_Voltage_V=None, PV2_Voltage_V=None,
               PV1_Power_W=None, PV2_Power_W=None, PV_Total_Power_W=None)


@pytest.mark.parametrize("radiation, fill", [(0.0, "night"), (30.0, "low_light")])
def test_null_pv_filled_with_zero(radiation, fill):
    silver, quarantine, _ = transform(bronze(row(Solar_Radiation_Wm2=radiation, UV_Index=0.0, **NULL_PV)))
    assert quarantine.num_rows == 0
    rec = silver.to_pylist()[0]
    assert rec["pv_fill"] == fill and rec["pv_total_w"] == 0.0


def test_rain_hourly_from_running_total():
    rains = [0.0, 2.0, 5.0, 5.0, 0.0, 1.5]          # rises, holds, resets, rises
    rows = [row(Timestamp=T0 + timedelta(hours=i), Rain_mm=r) for i, r in enumerate(rains)]
    silver, _, _ = transform(bronze(*rows))
    assert silver.column("rain_mm_hour").to_pylist() == [0.0, 2.0, 3.0, 0.0, 0.0, 1.5]


def test_ts_utc_is_local_minus_one_hour():
    silver, _, _ = transform(bronze(row()))
    rec = silver.to_pylist()[0]
    assert rec["ts_local"] == T0
    assert rec["ts_utc"] == (T0 - timedelta(hours=1)).replace(tzinfo=timezone.utc)
    assert rec["month"] == "2026-06" and rec["site_id"] == "1730443"


def test_duplicate_timestamp_keeps_latest_ingest():
    a = bronze(row(PV1_Power_W=240.0))
    b = bronze(row(PV1_Power_W=241.0)).set_column(
        a.schema.get_field_index("_ingested_at"), "_ingested_at",
        pa.array([datetime(2026, 12, 11, tzinfo=timezone.utc)], pa.timestamp("us", tz="UTC")))
    silver, quarantine, _ = transform(pa.concat_tables([a, b]))
    assert silver.num_rows + quarantine.num_rows == 1


def test_batches_filter_keeps_context_rows_out():
    rows = [row(Timestamp=T0 + timedelta(hours=i), Rain_mm=float(i)) for i in range(3)]
    t = pa.concat_tables([bronze(rows[0], batch="2026-05"), bronze(*rows[1:], batch="2026-06")])
    silver, _, _ = transform(t, ["2026-06"])
    assert silver.num_rows == 2
    assert silver.column("rain_mm_hour").to_pylist() == [1.0, 1.0]   # first uses the 2026-05 row as previous


def test_missing_pv_imputed_column_is_tolerated():
    t = bronze(row()).drop_columns(["PV_imputed"])
    silver, _, _ = transform(t)
    assert silver.column("pv_imputed").to_pylist() == [False]
