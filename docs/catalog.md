# SolarSkies: data catalog

Generated 2026-12-17 22:49 UTC by `python -m solarskies.governance`.

| Table | Version | Rows | Files | Partitions | Columns | Constraints | Last operation |
|---|---|---|---|---|---|---|---|
| `bronze/pv_hourly` | 7 | 5,832 | 8 | _batch_id | 30 | - | WRITE |
| `demo/check_constraint` | 1 | 743 | 1 | - | 34 | `pv_total_w >= 0` | ADD CONSTRAINT |
| `demo/erasure_register` | 0 | 3 | 1 | - | 9 | - | WRITE |
| `demo/gdpr_bronze` | 3 | 720 | 1 | - | 30 | - | VACUUM END |
| `demo/gdpr_gold` | 3 | 30 | 1 | - | 16 | - | VACUUM END |
| `demo/gdpr_vacuum` | 3 | 719 | 1 | - | 34 | - | VACUUM END |
| `demo/merge_correction` | 1 | 694 | 1 | - | 34 | - | MERGE |
| `demo/merge_correction_bronze` | 1 | 721 | 2 | _batch_id | 30 | - | WRITE |
| `demo/merge_correction_gold` | 1 | 1 | 1 | month | 10 | - | WRITE |
| `demo/optimize_zorder` | 30 | 2,185 | 3 | month | 34 | - | OPTIMIZE |
| `demo/schema_evolution` | 1 | 1,464 | 2 | - | 30 | - | WRITE |
| `demo/time_travel` | 3 | 744 | 1 | _batch_id | 29 | - | RESTORE |
| `gold/daily_yield` | 8 | 243 | 8 | month | 16 | - | WRITE |
| `gold/performance_ratio` | 8 | 8 | 8 | month | 10 | - | WRITE |
| `gold/weather_vs_pv` | 8 | 80 | 8 | month | 10 | - | WRITE |
| `governance/health` | 0 | 5 | 1 | - | 6 | - | WRITE |
| `governance/lineage` | 23 | 24 | 24 | - | 10 | - | WRITE |
| `governance/quality` | 1 | 56 | 2 | - | 8 | - | WRITE |
| `silver/dim_site` | 0 | 1 | 1 | - | 9 | - | WRITE |
| `silver/pv_hourly` | 3 | 5,731 | 8 | month | 34 | `humidity_pct IS NULL OR humidity_pct >= 0 AND humidity_pct <= 100`, `ts_utc IS NOT NULL`, `pv_total_w >= 0 AND pv_total_w <= 1100` | SET TBLPROPERTIES |
| `silver/quarantine` | 1 | 101 | 8 | month | 36 | - | MERGE |

## Schemas

<details><summary><code>bronze/pv_hourly</code></summary>

- `Timestamp`: timestamp[us]
- `PV1_Current_A`: double
- `PV2_Current_A`: double
- `PV1_Voltage_V`: double
- `PV2_Voltage_V`: double
- `PV1_Power_W`: double
- `PV2_Power_W`: double
- `PV_Total_Power_W`: double
- `Solar_Radiation_Wm2`: double
- `Outdoor_Temp_C`: double
- `Dew_Point_C`: double
- `Wind_Speed_ms`: double
- `Wind_Dir_deg`: double
- `Pressure_hPa`: double
- `Humidity_pct`: double
- `UV_Index`: double
- `Wind_Gust_ms`: double
- `Rain_mm`: double
- `AQI_US`: double
- `PM25_ugm3`: double
- `PM10_ugm3`: double
- `PM1_ugm3`: double
- `Indoor_Temp_C`: double
- `Indoor_Humidity_pct`: double
- `Indoor_Pressure_Pa`: double
- `_source_file`: string
- `_ingested_at`: timestamp[us, tz=UTC]
- `_schema_version`: int8
- `_batch_id`: string
- `PV_imputed`: int8

</details>

<details><summary><code>demo/check_constraint</code></summary>

- `site_id`: string
- `ts_utc`: timestamp[us, tz=UTC]
- `ts_local`: timestamp[us]
- `month`: string
- `pv_fill`: string
- `pv_imputed`: bool
- `pv1_current_a`: double
- `pv2_current_a`: double
- `pv1_power_w`: double
- `pv2_power_w`: double
- `pv_total_w`: double
- `pv1_voltage_v`: double
- `pv2_voltage_v`: double
- `solar_radiation_wm2`: double
- `outdoor_temp_c`: double
- `dew_point_c`: double
- `wind_speed_ms`: double
- `wind_gust_ms`: double
- `wind_dir_deg`: double
- `pressure_hpa`: double
- `humidity_pct`: double
- `uv_index`: double
- `rain_mm_event_total`: double
- `rain_mm_hour`: double
- `aqi_us`: double
- `pm1_ugm3`: double
- `pm25_ugm3`: double
- `pm10_ugm3`: double
- `aq_extreme`: bool
- `indoor_temp_c`: double
- `indoor_humidity_pct`: double
- `indoor_pressure_hpa`: double
- `_batch_id`: string
- `_bronze_ingested_at`: timestamp[us, tz=UTC]

</details>

<details><summary><code>demo/erasure_register</code></summary>

- `request_id`: string
- `ticket`: string
- `subject`: string
- `table_path`: string
- `rows_deleted`: int64
- `delete_version`: int64
- `files_vacuumed`: int64
- `old_versions_readable`: bool
- `erased_at`: timestamp[us, tz=UTC]

</details>

<details><summary><code>demo/gdpr_bronze</code></summary>

- `Timestamp`: timestamp[us]
- `PV1_Current_A`: double
- `PV2_Current_A`: double
- `PV1_Voltage_V`: double
- `PV2_Voltage_V`: double
- `PV1_Power_W`: double
- `PV2_Power_W`: double
- `PV_Total_Power_W`: double
- `Solar_Radiation_Wm2`: double
- `Outdoor_Temp_C`: double
- `Dew_Point_C`: double
- `Wind_Speed_ms`: double
- `Wind_Dir_deg`: double
- `Pressure_hPa`: double
- `Humidity_pct`: double
- `UV_Index`: double
- `Wind_Gust_ms`: double
- `Rain_mm`: double
- `AQI_US`: double
- `PM25_ugm3`: double
- `PM10_ugm3`: double
- `PM1_ugm3`: double
- `Indoor_Temp_C`: double
- `Indoor_Humidity_pct`: double
- `Indoor_Pressure_Pa`: double
- `_source_file`: string
- `_ingested_at`: timestamp[us, tz=UTC]
- `_schema_version`: int8
- `_batch_id`: string
- `PV_imputed`: int8

</details>

<details><summary><code>demo/gdpr_gold</code></summary>

- `site_id`: string
- `month`: string
- `day`: date32[day]
- `energy_kwh`: double
- `specific_yield_kwh_kwp`: double
- `peak_w`: double
- `insolation_kwh_m2`: double
- `daylight_hours`: int64
- `hours_in_silver`: int64
- `daylight_temp_c`: double
- `rain_mm`: double
- `pm10_avg`: double
- `aq_extreme_day`: bool
- `quarantined_hours`: int64
- `missing_daylight_hours`: int64
- `inverter_outage`: bool

</details>

<details><summary><code>demo/gdpr_vacuum</code></summary>

- `site_id`: string
- `ts_utc`: timestamp[us, tz=UTC]
- `ts_local`: timestamp[us]
- `month`: string
- `pv_fill`: string
- `pv_imputed`: bool
- `pv1_current_a`: double
- `pv2_current_a`: double
- `pv1_power_w`: double
- `pv2_power_w`: double
- `pv_total_w`: double
- `pv1_voltage_v`: double
- `pv2_voltage_v`: double
- `solar_radiation_wm2`: double
- `outdoor_temp_c`: double
- `dew_point_c`: double
- `wind_speed_ms`: double
- `wind_gust_ms`: double
- `wind_dir_deg`: double
- `pressure_hpa`: double
- `humidity_pct`: double
- `uv_index`: double
- `rain_mm_event_total`: double
- `rain_mm_hour`: double
- `aqi_us`: double
- `pm1_ugm3`: double
- `pm25_ugm3`: double
- `pm10_ugm3`: double
- `aq_extreme`: bool
- `indoor_temp_c`: double
- `indoor_humidity_pct`: double
- `indoor_pressure_hpa`: double
- `_batch_id`: string
- `_bronze_ingested_at`: timestamp[us, tz=UTC]

</details>

<details><summary><code>demo/merge_correction</code></summary>

- `site_id`: string
- `ts_utc`: timestamp[us, tz=UTC]
- `ts_local`: timestamp[us]
- `month`: string
- `pv_fill`: string
- `pv_imputed`: bool
- `pv1_current_a`: double
- `pv2_current_a`: double
- `pv1_power_w`: double
- `pv2_power_w`: double
- `pv_total_w`: double
- `pv1_voltage_v`: double
- `pv2_voltage_v`: double
- `solar_radiation_wm2`: double
- `outdoor_temp_c`: double
- `dew_point_c`: double
- `wind_speed_ms`: double
- `wind_gust_ms`: double
- `wind_dir_deg`: double
- `pressure_hpa`: double
- `humidity_pct`: double
- `uv_index`: double
- `rain_mm_event_total`: double
- `rain_mm_hour`: double
- `aqi_us`: double
- `pm1_ugm3`: double
- `pm25_ugm3`: double
- `pm10_ugm3`: double
- `aq_extreme`: bool
- `indoor_temp_c`: double
- `indoor_humidity_pct`: double
- `indoor_pressure_hpa`: double
- `_batch_id`: string
- `_bronze_ingested_at`: timestamp[us, tz=UTC]

</details>

<details><summary><code>demo/merge_correction_bronze</code></summary>

- `Timestamp`: timestamp[us]
- `PV1_Current_A`: double
- `PV2_Current_A`: double
- `PV1_Voltage_V`: double
- `PV2_Voltage_V`: double
- `PV1_Power_W`: double
- `PV2_Power_W`: double
- `PV_Total_Power_W`: double
- `Solar_Radiation_Wm2`: double
- `Outdoor_Temp_C`: double
- `Dew_Point_C`: double
- `Wind_Speed_ms`: double
- `Wind_Dir_deg`: double
- `Pressure_hPa`: double
- `Humidity_pct`: double
- `UV_Index`: double
- `Wind_Gust_ms`: double
- `Rain_mm`: double
- `AQI_US`: double
- `PM25_ugm3`: double
- `PM10_ugm3`: double
- `PM1_ugm3`: double
- `Indoor_Temp_C`: double
- `Indoor_Humidity_pct`: double
- `Indoor_Pressure_Pa`: double
- `_source_file`: string
- `_ingested_at`: timestamp[us, tz=UTC]
- `_schema_version`: int8
- `_batch_id`: string
- `PV_imputed`: int8

</details>

<details><summary><code>demo/merge_correction_gold</code></summary>

- `site_id`: string
- `month`: string
- `days`: int64
- `energy_kwh`: double
- `insolation_kwh_m2`: double
- `pr_ghi`: double
- `availability`: double
- `imputed_hours`: int64
- `filled_hours`: int64
- `quarantined_hours`: int64

</details>

<details><summary><code>demo/optimize_zorder</code></summary>

- `site_id`: string
- `ts_utc`: timestamp[us, tz=UTC]
- `ts_local`: timestamp[us]
- `month`: string
- `pv_fill`: string
- `pv_imputed`: bool
- `pv1_current_a`: double
- `pv2_current_a`: double
- `pv1_power_w`: double
- `pv2_power_w`: double
- `pv_total_w`: double
- `pv1_voltage_v`: double
- `pv2_voltage_v`: double
- `solar_radiation_wm2`: double
- `outdoor_temp_c`: double
- `dew_point_c`: double
- `wind_speed_ms`: double
- `wind_gust_ms`: double
- `wind_dir_deg`: double
- `pressure_hpa`: double
- `humidity_pct`: double
- `uv_index`: double
- `rain_mm_event_total`: double
- `rain_mm_hour`: double
- `aqi_us`: double
- `pm1_ugm3`: double
- `pm25_ugm3`: double
- `pm10_ugm3`: double
- `aq_extreme`: bool
- `indoor_temp_c`: double
- `indoor_humidity_pct`: double
- `indoor_pressure_hpa`: double
- `_batch_id`: string
- `_bronze_ingested_at`: timestamp[us, tz=UTC]

</details>

<details><summary><code>demo/schema_evolution</code></summary>

- `Timestamp`: timestamp[us]
- `PV1_Current_A`: double
- `PV2_Current_A`: double
- `PV1_Voltage_V`: double
- `PV2_Voltage_V`: double
- `PV1_Power_W`: double
- `PV2_Power_W`: double
- `PV_Total_Power_W`: double
- `Solar_Radiation_Wm2`: double
- `Outdoor_Temp_C`: double
- `Dew_Point_C`: double
- `Wind_Speed_ms`: double
- `Wind_Dir_deg`: double
- `Pressure_hPa`: double
- `Humidity_pct`: double
- `UV_Index`: double
- `Wind_Gust_ms`: double
- `Rain_mm`: double
- `AQI_US`: double
- `PM25_ugm3`: double
- `PM10_ugm3`: double
- `PM1_ugm3`: double
- `Indoor_Temp_C`: double
- `Indoor_Humidity_pct`: double
- `Indoor_Pressure_Pa`: double
- `_batch_id`: string
- `_source_file`: string
- `_ingested_at`: timestamp[us, tz=UTC]
- `_schema_version`: int8
- `PV_imputed`: int8

</details>

<details><summary><code>demo/time_travel</code></summary>

- `Timestamp`: timestamp[us]
- `PV1_Current_A`: double
- `PV2_Current_A`: double
- `PV1_Voltage_V`: double
- `PV2_Voltage_V`: double
- `PV1_Power_W`: double
- `PV2_Power_W`: double
- `PV_Total_Power_W`: double
- `Solar_Radiation_Wm2`: double
- `Outdoor_Temp_C`: double
- `Dew_Point_C`: double
- `Wind_Speed_ms`: double
- `Wind_Dir_deg`: double
- `Pressure_hPa`: double
- `Humidity_pct`: double
- `UV_Index`: double
- `Wind_Gust_ms`: double
- `Rain_mm`: double
- `AQI_US`: double
- `PM25_ugm3`: double
- `PM10_ugm3`: double
- `PM1_ugm3`: double
- `Indoor_Temp_C`: double
- `Indoor_Humidity_pct`: double
- `Indoor_Pressure_Pa`: double
- `_batch_id`: string
- `_source_file`: string
- `_ingested_at`: timestamp[us, tz=UTC]
- `_schema_version`: int8

</details>

<details><summary><code>gold/daily_yield</code></summary>

- `site_id`: string
- `month`: string
- `day`: date32[day]
- `energy_kwh`: double
- `specific_yield_kwh_kwp`: double
- `peak_w`: double
- `insolation_kwh_m2`: double
- `daylight_hours`: int64
- `hours_in_silver`: int64
- `daylight_temp_c`: double
- `rain_mm`: double
- `pm10_avg`: double
- `aq_extreme_day`: bool
- `quarantined_hours`: int64
- `missing_daylight_hours`: int64
- `inverter_outage`: bool

</details>

<details><summary><code>gold/performance_ratio</code></summary>

- `site_id`: string
- `month`: string
- `days`: int64
- `energy_kwh`: double
- `insolation_kwh_m2`: double
- `pr_ghi`: double
- `availability`: double
- `imputed_hours`: int64
- `filled_hours`: int64
- `quarantined_hours`: int64

</details>

<details><summary><code>gold/weather_vs_pv</code></summary>

- `site_id`: string
- `month`: string
- `radiation_band_wm2`: int32
- `temp_band_c`: string
- `hours`: int64
- `avg_pv_w`: double
- `avg_radiation_wm2`: double
- `w_per_wm2`: double
- `avg_pm25`: double
- `avg_humidity_pct`: double

</details>

<details><summary><code>governance/health</code></summary>

- `checked_at`: timestamp[us, tz=UTC]
- `metric`: string
- `value`: double
- `threshold`: double
- `alert`: bool
- `message`: string

</details>

<details><summary><code>governance/lineage</code></summary>

- `run_id`: string
- `logged_at`: timestamp[us, tz=UTC]
- `step`: string
- `source_table`: string
- `source_version`: int64
- `target_table`: string
- `target_version`: int64
- `batches`: list<element: string>
- `rows`: int64
- `details`: string

</details>

<details><summary><code>governance/quality</code></summary>

- `run_id`: string
- `logged_at`: timestamp[us, tz=UTC]
- `batch_id`: string
- `rule`: string
- `rows_checked`: int64
- `rows_failed`: int64
- `fail_pct`: double
- `description`: string

</details>

<details><summary><code>silver/dim_site</code></summary>

- `site_id`: string
- `site_name`: string
- `city`: string
- `country`: string
- `timezone`: string
- `utc_offset_hours`: int64
- `capacity_w`: double
- `inverter`: string
- `source_system`: string

</details>

<details><summary><code>silver/pv_hourly</code></summary>

- `site_id`: string
- `ts_utc`: timestamp[us, tz=UTC]
- `ts_local`: timestamp[us]
- `month`: string
- `pv_fill`: string
- `pv_imputed`: bool
- `pv1_current_a`: double
- `pv2_current_a`: double
- `pv1_power_w`: double
- `pv2_power_w`: double
- `pv_total_w`: double
- `pv1_voltage_v`: double
- `pv2_voltage_v`: double
- `solar_radiation_wm2`: double
- `outdoor_temp_c`: double
- `dew_point_c`: double
- `wind_speed_ms`: double
- `wind_gust_ms`: double
- `wind_dir_deg`: double
- `pressure_hpa`: double
- `humidity_pct`: double
- `uv_index`: double
- `rain_mm_event_total`: double
- `rain_mm_hour`: double
- `aqi_us`: double
- `pm1_ugm3`: double
- `pm25_ugm3`: double
- `pm10_ugm3`: double
- `aq_extreme`: bool
- `indoor_temp_c`: double
- `indoor_humidity_pct`: double
- `indoor_pressure_hpa`: double
- `_batch_id`: string
- `_bronze_ingested_at`: timestamp[us, tz=UTC]

</details>

<details><summary><code>silver/quarantine</code></summary>

- `site_id`: string
- `ts_utc`: timestamp[us, tz=UTC]
- `ts_local`: timestamp[us]
- `month`: string
- `pv_fill`: string
- `pv_imputed`: bool
- `pv1_current_a`: double
- `pv2_current_a`: double
- `pv1_power_w`: double
- `pv2_power_w`: double
- `pv_total_w`: double
- `pv1_voltage_v`: double
- `pv2_voltage_v`: double
- `solar_radiation_wm2`: double
- `outdoor_temp_c`: double
- `dew_point_c`: double
- `wind_speed_ms`: double
- `wind_gust_ms`: double
- `wind_dir_deg`: double
- `pressure_hpa`: double
- `humidity_pct`: double
- `uv_index`: double
- `rain_mm_event_total`: double
- `rain_mm_hour`: double
- `aqi_us`: double
- `pm1_ugm3`: double
- `pm25_ugm3`: double
- `pm10_ugm3`: double
- `aq_extreme`: bool
- `indoor_temp_c`: double
- `indoor_humidity_pct`: double
- `indoor_pressure_hpa`: double
- `_batch_id`: string
- `_bronze_ingested_at`: timestamp[us, tz=UTC]
- `failed_rules`: list<element: string>
- `_quarantined_at`: timestamp[us, tz=UTC]

</details>
