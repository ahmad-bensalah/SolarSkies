"""Generate synthetic monthly batches with the same shape as the real data (for CI and for anyone
without access to the Faculty's files).

    uv run python scripts/make_synthetic_data.py [out_dir]     # default: data/synthetic

Same files, columns, types and row counts as data/raw (full hours, 2026-01 .. 2026-08; schema v2 with
PV_imputed from July). Values follow a clear-sky day with seeded noise, so every quality rule has
something to catch: a two-day inverter outage, out-of-range and inconsistent readings, a rain spike
and an impossible humidity. The numbers are not the plant's; tests that check real values carry the
`realdata` marker and are skipped when SOLARSKIES_SYNTHETIC=1.
"""

from __future__ import annotations

import csv
import math
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

COLUMNS = [
    "Timestamp", "PV1_Current_A", "PV2_Current_A", "PV1_Voltage_V", "PV2_Voltage_V",
    "PV1_Power_W", "PV2_Power_W", "PV_Total_Power_W", "Solar_Radiation_Wm2", "Outdoor_Temp_C",
    "Dew_Point_C", "Wind_Speed_ms", "Wind_Dir_deg", "Pressure_hPa", "Humidity_pct", "UV_Index",
    "Wind_Gust_ms", "Rain_mm", "AQI_US", "PM25_ugm3", "PM10_ugm3", "PM1_ugm3",
    "Indoor_Temp_C", "Indoor_Humidity_pct", "Indoor_Pressure_Pa",
]
PV_COLS = COLUMNS[1:8]

# Faults injected on purpose: (timestamp, kind). Each one trips one Silver rule.
OUTAGE_DAYS = {date(2026, 2, 24), date(2026, 2, 25), date(2026, 4, 4), date(2026, 4, 5)}
FAULTS = {
    datetime(2026, 1, 15, 12): "out_of_range",      # PV total above 110 % of 1 kWp
    datetime(2026, 3, 10, 11): "sum_mismatch",      # PV1 + PV2 != total
    datetime(2026, 3, 20, 13): "vi_inconsistent",   # V x I far from the reported power
    datetime(2026, 5, 20, 2): "pv_at_night",        # PV with zero radiation
    datetime(2026, 6, 8, 15): "rain_spike",         # +150 mm in one hour
    datetime(2026, 8, 3, 9): "humidity",            # 120 % humidity
}


def _sun(ts: datetime) -> float:
    """Clear-sky horizontal radiation (W/m2) for Sfax: longer, higher days towards June."""
    doy = ts.timetuple().tm_yday
    season = math.sin(math.pi * (doy - 80) / 365)           # -1 in winter, +1 in summer
    half_day = 5.2 + 1.6 * season                            # hours from solar noon to sunset
    x = (ts.hour + 0.5 - 12.5) / half_day
    if abs(x) >= 1:
        return 0.0
    return (650 + 300 * season) * math.cos(math.pi * x / 2) ** 1.5


def _row(ts: datetime, rng: random.Random, rain_total: float) -> tuple[dict, float]:
    clouds = rng.choice([1.0] * 8 + [0.6, 0.3])
    rad = round(_sun(ts) * clouds * rng.uniform(0.95, 1.05), 3)
    doy = ts.timetuple().tm_yday
    temp = round(18 + 9 * math.sin(math.pi * (doy - 110) / 365) + 6 * rad / 900 + rng.uniform(-1.5, 1.5), 3)
    hum = round(min(95.0, max(20.0, 65 - 0.6 * (temp - 18) + rng.uniform(-8, 8))), 3)
    rain = 0.0
    if clouds < 0.5 and rng.random() < 0.3:
        rain = round(rng.uniform(0.2, 4.0), 1)
    rain_total = 0.0 if ts.hour == 0 else rain_total + rain     # running total, reset each day
    pm10 = round(rng.lognormvariate(3.2, 0.5), 3)
    row = {
        "Timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
        "Solar_Radiation_Wm2": rad, "Outdoor_Temp_C": temp, "Dew_Point_C": round(temp - (100 - hum) / 5, 3),
        "Wind_Speed_ms": round(rng.uniform(0.2, 6), 3), "Wind_Dir_deg": round(rng.uniform(0, 359), 3),
        "Pressure_hPa": round(rng.uniform(1000, 1020), 3), "Humidity_pct": hum,
        "UV_Index": round(rad / 110, 1), "Wind_Gust_ms": round(rng.uniform(1, 10), 1),
        "Rain_mm": round(rain_total, 1), "AQI_US": round(pm10 * 1.5, 3), "PM25_ugm3": round(pm10 * 0.4, 3),
        "PM10_ugm3": pm10, "PM1_ugm3": round(pm10 * 0.15, 3), "Indoor_Temp_C": round(temp + 2, 3),
        "Indoor_Humidity_pct": round(hum - 5, 3), "Indoor_Pressure_Pa": round(100 * row_pressure(rng), 3),
    }
    if rad > 0 and ts.date() not in OUTAGE_DAYS:
        total = rad * 0.85 * (1 - 0.004 * max(0.0, temp + rad / 30 - 25))    # W for 1 kWp
        p1 = round(total / 2 * rng.uniform(0.98, 1.02), 1)
        p2 = round(total / 2 * rng.uniform(0.98, 1.02), 1)
        v1, v2 = round(rng.uniform(29.0, 31.0), 2), round(rng.uniform(29.0, 31.0), 2)
        row.update({"PV1_Power_W": p1, "PV2_Power_W": p2, "PV_Total_Power_W": round(p1 + p2, 1),
                    "PV1_Voltage_V": v1, "PV2_Voltage_V": v2,
                    "PV1_Current_A": round(p1 / v1, 3), "PV2_Current_A": round(p2 / v2, 3)})
    return row, rain_total


def row_pressure(rng: random.Random) -> float:
    return rng.uniform(1000, 1020)


def _fault(row: dict, kind: str) -> None:
    if kind == "out_of_range":
        row.update({"PV1_Power_W": 700.0, "PV2_Power_W": 700.0, "PV_Total_Power_W": 1400.0,
                    "PV1_Current_A": round(700 / row["PV1_Voltage_V"], 3),
                    "PV2_Current_A": round(700 / row["PV2_Voltage_V"], 3)})
    elif kind == "sum_mismatch":
        row["PV_Total_Power_W"] = round(row["PV_Total_Power_W"] + 50, 1)
    elif kind == "vi_inconsistent":
        row["PV1_Current_A"] = round(row["PV1_Current_A"] * 2, 3)
    elif kind == "pv_at_night":
        row.update({"PV1_Power_W": 5.0, "PV2_Power_W": 5.0, "PV_Total_Power_W": 10.0,
                    "PV1_Voltage_V": 30.0, "PV2_Voltage_V": 30.0, "PV1_Current_A": 0.167, "PV2_Current_A": 0.167})
    elif kind == "rain_spike":
        row["Rain_mm"] = round(row["Rain_mm"] + 150, 1)
    elif kind == "humidity":
        row["Humidity_pct"] = 120.0


def generate(out: Path, seed: int = 2026) -> list[Path]:
    rng = random.Random(seed)
    written, rain_total = [], 0.0
    for month in range(1, 9):
        v2 = month >= 7
        folder = out / ("after_ays" if v2 else "before_ays")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"merged_2026-{month:02d}.csv"
        start = datetime(2026, month, 1)
        end = datetime(2026 + month // 12, month % 12 + 1, 1)
        cols = COLUMNS + (["PV_imputed"] if v2 else [])
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            ts = start
            while ts < end:
                row, rain_total = _row(ts, rng, rain_total)
                if ts in FAULTS:
                    _fault(row, FAULTS[ts])
                if v2:   # a few hours were filled in by the after-AYS imputation
                    row["PV_imputed"] = int(row.get("PV_Total_Power_W") is not None and rng.random() < 0.05)
                w.writerow({c: row.get(c, "") for c in cols})
                ts += timedelta(hours=1)
        written.append(path)
    return written


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/synthetic")
    for p in generate(target):
        print(p)
