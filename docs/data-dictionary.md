# SolarSkies: data dictionary (T1)

Source: the plant's hourly export, merged with the weather station and the air-quality sensor. One row = one hour. Profiled on 10/12/2026.

## 1. Files and batches

```mermaid
flowchart LR
    subgraph before["data/raw/before_ays (schema v1)"]
        b1[2026-01] --- b2[2026-02] --- b3[2026-03] --- b4[2026-04] --- b5[2026-05] --- b6[2026-06]
    end
    subgraph after["data/raw/after_ays (schema v2: + PV_imputed)"]
        a7[2026-07] --- a8[2026-08]
    end
    before -->|batches 1-6| bronze[(Bronze)]
    after -->|"batches 7-8<br/>schema evolution (demo 1)"| bronze
    x["merged_2026-08.xlsx"]:::bad -.->|not used| bronze
    classDef bad fill:#fdd,stroke:#c00
```

| Batch | File | Rows | Schema | PV filled in (`PV_imputed=1`) |
|---|---|---|---|---|
| 2026-01 | before_ays/merged_2026-01.csv | 744 | v1 | n/a |
| 2026-02 | before_ays/merged_2026-02.csv | 672 | v1 | n/a |
| 2026-03 | before_ays/merged_2026-03.csv | 744 | v1 | n/a |
| 2026-04 | before_ays/merged_2026-04.csv | 720 | v1 | n/a |
| 2026-05 | before_ays/merged_2026-05.csv | 744 | v1 | n/a |
| 2026-06 | before_ays/merged_2026-06.csv | 720 | v1 | n/a |
| 2026-07 | after_ays/merged_2026-07.csv | 744 | v2 | 22 |
| 2026-08 | after_ays/merged_2026-08.csv | 744 | v2 | 15 |
| **Total** | | **5,832** | | **37** |

**Why this split.** January–June are identical in both versions, apart from the added column. The AYS step changed only July and August. Batches 1–6 from *before* and 7–8 from *after* therefore lose no data, and the `PV_imputed` column arrives naturally in batch 7.

**Why not the xlsx.** In `after_ays/merged_2026-08.xlsx`, Excel turned about 1,800 decimal values into dates (for example `6.9` became 2026-09-06), across 21 columns. The CSV of the same month is correct.

## 2. Columns

| Column | Type | Unit | Group | Observed range | Nulls |
|---|---|---|---|---|---|
| `Timestamp` | timestamp | local time, assumed Africa/Tunis (UTC+1, no DST) | key | hourly, no gaps or duplicates | 0 |
| `PV1_Current_A`, `PV2_Current_A` | float64 | A | PV string 1 / 2 | 0 – 15.1 | 42.7 % |
| `PV1_Voltage_V`, `PV2_Voltage_V` | float64 | V | PV string 1 / 2 | 17.7 – 35.6 | 42.7 % |
| `PV1_Power_W`, `PV2_Power_W` | float64 | W | PV string 1 / 2 | 0 – 453 | 43.0 % |
| `PV_Total_Power_W` | float64 | W | PV total = PV1 + PV2 (always, ±1 W) | 0 – 903.5 | 43.0 % |
| `Solar_Radiation_Wm2` | float64 | W/m² | weather | 0 – 948 | 0 |
| `Outdoor_Temp_C` | float64 | °C | weather | 5.2 – 47.5 | 0 |
| `Dew_Point_C` | float64 | °C | weather | −2.3 – 29.0 | 0 |
| `Wind_Speed_ms`, `Wind_Gust_ms` | float64 | m/s | weather | 0 – 6.9 / 0 – 17.3 | 0 |
| `Wind_Dir_deg` | float64 | degrees | weather | 1 – 359 | 0 |
| `Pressure_hPa` | float64 | hPa | weather | 995 – 1028 | 0 |
| `Humidity_pct` | float64 | % | weather | 8 – 97 | 0 |
| `UV_Index` | float64 | index | weather | 0 – 12 | 0 |
| `Rain_mm` | float64 | mm, **running total per rain event** (not per hour) | weather | 0 – **402** ⚠ | 0 |
| `AQI_US` | float64 | US AQI | air quality | 0 – 588 | 0.8 % |
| `PM25_ugm3`, `PM10_ugm3`, `PM1_ugm3` | float64 | µg/m³ | air quality | PM10 up to **986** ⚠ | 0.8 % |
| `Indoor_Temp_C`, `Indoor_Humidity_pct` | float64 | °C, % | indoor sensor | 3.1 – 48.2, 10 – 100 | 0.8 % |
| `Indoor_Pressure_Pa` | float64 | **Pa** (not hPa) | indoor sensor | 99,347 – 102,644 | 0.8 % |
| `PV_imputed` | int8 (v2 only) | 0/1 | lineage flag | 37 rows = 1 | 0 |

## 3. What the profile means for Silver

| Finding | Count | Silver handling (T4) |
|---|---|---|
| PV null with radiation = 0 (night; hours 21–04 are null on all 243 days) | 2,242 | Not an error. Silver sets PV = 0 and `pv_filled_night = true` |
| PV null with low radiation (0 < rad ≤ 50 W/m², dawn and dusk) | 204 | Silver sets PV = 0 and `pv_filled_low_light = true` (inverter below its start-up threshold) |
| PV null in daylight (radiation > 50 W/m²) | 61 | Quarantine: `pv_missing_daylight` |
| `V × I` differs from the reported power by more than 5 % (string 1) | 43 | Quarantine: `pv_power_inconsistent` |
| PV > 5 W while radiation = 0 | 1 | Quarantine: `pv_without_sun` |
| `Rain_mm` is a running total: it rises during an event, holds flat, and resets to 0 at any hour (59 resets) | 5,832 | Silver derives `rain_mm_hour` = increase since the previous hour, or the new value after a reset |
| One event reaches 402 mm (20/01, mostly within 2 hours) | 1 event | Quarantine hours where `rain_mm_hour > 100`: `rain_out_of_range` |
| PM10 986, AQI 588 | few | Keep, since dust events happen in Sfax, but flag them as `aq_extreme` |
| Negative PV | 0 | CHECK constraints on the real `silver/pv_hourly`: `ts_utc` present, `0 <= pv_total_w <= 1100`, `humidity_pct` null or 0–100 (demo 4 shows a rejected write) |
| PV1 + PV2 ≠ total | 0 | Rule kept as a guard |

Technical id for the Silver MERGE: `site_id + ts_utc`, where `site_id` is a constant for this plant and `ts_utc` is `Timestamp` converted from Africa/Tunis.

## 4. Live readings (stream path)

`getPVInverterRealTimeData` returns each requested point as `p<id>`. The writer keeps them all in
`bronze/pv_live.points_json`; [`stream/points.py`](../src/solarskies/stream/points.py) maps them to Silver:

| Point | Name | Unit | Silver column | Device type (public iSolarCloud catalog) |
|---|---|---|---|---|
| 51303 | Microinverter active power | W | `pv_total_w` (1st choice) | microinverter |
| 51346 | Microinverter yield today | kWh | `yield_today_kwh` | microinverter |
| 51302 | Microinverter total yield | kWh | `yield_total_kwh` | microinverter |
| 13003 | Total DC power | W | `pv_total_w` (2nd choice) | hybrid inverter |
| 24 | Total active power | W | `pv_total_w` (3rd choice) | string inverter |
| 13119 | Load power | W | not used: house load, not PV output | hybrid inverter |

The poller asks for `SUNGROW_POINT_IDS` (default `13003,13119`). Those are hybrid-inverter points in the
public catalog, so for this microinverter check once which ids answer:
`uv run python scripts/sungrow_probe.py --ps-key 1730443_55_1_1 --points 51303,51346,13003,13119`,
then set `SUNGROW_POINT_IDS` in `.env`. A reading with no power point fails `pv_missing_daylight` and goes
to `silver/quarantine_live`, so a wrong point list shows up there at once.

`silver/pv_live`: `site_id`, `ts_utc` (= `device_time` − 1 h), `ts_local`, `month`, `pv_total_w`,
`power_point` (which id gave it), `yield_today_kwh`, `yield_total_kwh`, `dev_fault_status`, `polled_at`,
`_batch_id`, `_bronze_ingested_at`. The live feed has no weather or per-input values, so of the 7 rules
only `pv_missing_daylight` and `pv_out_of_range` can fail.

`gold/live_hourly`: one row per hour with `readings`, `coverage_pct` (readings / 12), `avg_power_w`,
`peak_w`, `energy_kwh` (mean power × 1 h). `gold/energy_daily`: `day`, `energy_kwh`, `source`
(`history` from `daily_yield`, or `live` for days history does not cover).

## 5. Open questions for the data owner
1. ~~Local time or UTC?~~ **Local time**: the plant is set to GMT+1 and the API's `device_time` is local.
2. What does AYS stand for, and how were the 37 values filled in?
3. `Rain_mm` is a running total per rain event. What resets it, and is the unit mm or 0.1 mm? 402 mm on 20/01 is far above Sfax's yearly rainfall.
4. ~~Capacity?~~ **1 kWp** (from the API), one Sungrow S1000S-L microinverter with 2 inputs (= PV1, PV2).
5. Which iSolarCloud point ids does this microinverter answer (see section 4)?
6. Performance ratio above 1 in winter. Transposing the station's horizontal radiation to the panel plane
   does not remove it: for every tilt from 30 to 90 degrees facing SE, S or SW, January PR stays at 1.5
   or more (gold `pr_poa`). Is the radiation sensor shaded at low sun, or is the plant larger than 1 kWp?
   And what are the real tilt and azimuth (`PANEL_TILT_DEG`, `PANEL_AZIMUTH_DEG`)?
