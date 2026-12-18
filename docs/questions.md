# SolarSkies: business questions

Answered with DuckDB on the Gold tables. Regenerate: `uv run python -m solarskies.analysis`.

## Q1. How much energy does the plant produce each month, and per kWp per day?

SQL: [`sql/questions/q1_monthly_energy.sql`](../sql/questions/q1_monthly_energy.sql)

| month | energy_kwh | kwh_per_day | kwh_per_kwp_day | insolation_kwh_m2 |
|---|---|---|---|---|
| 2026-01 | 100.84 | 3.25 | 3.25 | 59.69 |
| 2026-02 | 101.55 | 3.63 | 3.63 | 69.545 |
| 2026-03 | 111.986 | 3.61 | 3.61 | 98.022 |
| 2026-04 | 130.975 | 4.37 | 4.37 | 140.934 |
| 2026-05 | 146.729 | 4.73 | 4.73 | 173.146 |
| 2026-06 | 144.219 | 4.81 | 4.81 | 184.794 |
| 2026-07 | 143.625 | 4.63 | 4.63 | 177.68 |
| 2026-08 | 140.785 | 4.54 | 4.54 | 163.395 |

## Q2. What were the best and the worst production days of each month?

SQL: [`sql/questions/q2_best_worst_days.sql`](../sql/questions/q2_best_worst_days.sql)

| month | best_day | best_kwh | worst_day | worst_kwh |
|---|---|---|---|---|
| 2026-01 | 2026-01-23 | 4.8035 | 2026-01-04 | 0.774 |
| 2026-02 | 2026-02-27 | 5.266 | 2026-02-25 | 0.0 |
| 2026-03 | 2026-03-18 | 5.5575 | 2026-03-03 | 1.303 |
| 2026-04 | 2026-04-18 | 5.5255 | 2026-04-05 | 0.0 |
| 2026-05 | 2026-05-03 | 5.601 | 2026-05-15 | 2.3445 |
| 2026-06 | 2026-06-18 | 5.2695 | 2026-06-15 | 3.1875 |
| 2026-07 | 2026-07-06 | 5.36 | 2026-07-21 | 3.1885 |
| 2026-08 | 2026-08-19 | 4.9725 | 2026-08-27 | 3.9029 |

## Q3. At the same sunlight, how much output does heat cost?

SQL: [`sql/questions/q3_heat_effect.sql`](../sql/questions/q3_heat_effect.sql)

| radiation_band_wm2 | temp_band_c | hours | w_per_wm2 |
|---|---|---|---|
| 400 | <20 | 22 | 0.721 |
| 400 | 20-30 | 161 | 0.765 |
| 400 | 30-40 | 162 | 0.837 |
| 400 | 40+ | 13 | 0.956 |
| 600 | 20-30 | 273 | 0.867 |
| 600 | 30-40 | 350 | 0.843 |
| 600 | 40+ | 21 | 0.86 |
| 800 | 20-30 | 29 | 0.812 |
| 800 | 30-40 | 33 | 0.783 |

## Q4. Do dusty days (high PM10) produce less for the same sunlight?

SQL: [`sql/questions/q4_dust_effect.sql`](../sql/questions/q4_dust_effect.sql)

| pm10_level | days | avg_pm10 | yield_vs_month_median | extreme_aq_days |
|---|---|---|---|---|
| cleanest third | 75 | 13.8 | 0.976 | 0 |
| middle third | 70 | 26.0 | 1.009 | 0 |
| dustiest third | 69 | 65.5 | 1.026 | 2 |

## Q5. How do rainy days compare with dry days of the same month?

SQL: [`sql/questions/q5_rain_effect.sql`](../sql/questions/q5_rain_effect.sql)

| day_type | days | avg_kwh | energy_vs_month_median | avg_insolation_kwh_m2 |
|---|---|---|---|---|
| dry | 200 | 4.42 | 0.962 | 4.67 |
| rainy (>= 1 mm) | 34 | 3.5 | 0.811 | 3.42 |

## Q6. Which days lost production to an inverter outage or ran far below normal?

SQL: [`sql/questions/q6_underperformance.sql`](../sql/questions/q6_underperformance.sql)

| day | issue | energy_kwh | missing_daylight_hours | kwh_per_kwh_m2 | month_median |
|---|---|---|---|---|---|
| 2026-01-02 | inverter outage | 2.144 | 3 | 1.596 | 1.69 |
| 2026-02-23 | inverter outage | 2.444 | 4 | 1.086 | 1.47 |
| 2026-02-24 | inverter outage | 0.0 | 9 | 0.0 | 1.47 |
| 2026-02-25 | inverter outage | 0.0 | 9 | 0.0 | 1.47 |
| 2026-02-26 | inverter outage | 4.1545 | 3 | 1.583 | 1.47 |
| 2026-04-04 | inverter outage | 0.0 | 11 | 0.0 | 0.941 |
| 2026-04-05 | inverter outage | 0.0 | 11 | 0.0 | 0.941 |
| 2026-04-06 | inverter outage | 4.9885 | 3 | 1.127 | 0.941 |
| 2026-06-05 | inverter outage | 4.8975 | 3 | 0.862 | 0.77 |

## Q7. How reliable is the data behind each month?

SQL: [`sql/questions/q7_data_reliability.sql`](../sql/questions/q7_data_reliability.sql)

| month | daylight_measured_pct | quarantined_hours | imputed_hours | night_or_low_light_hours |
|---|---|---|---|---|
| 2026-01 | 98.3 | 8 | 0 | 379 |
| 2026-02 | 89.9 | 25 | 0 | 345 |
| 2026-03 | 100.0 | 1 | 0 | 336 |
| 2026-04 | 92.5 | 26 | 0 | 306 |
| 2026-05 | 100.0 | 1 | 0 | 269 |
| 2026-06 | 99.2 | 5 | 0 | 244 |
| 2026-07 | 99.7 | 17 | 22 | 256 |
| 2026-08 | 99.1 | 18 | 15 | 309 |

## Q8. How does the performance ratio change over the year?

SQL: [`sql/questions/q8_performance_ratio.sql`](../sql/questions/q8_performance_ratio.sql)

| month | pr_ghi | energy_kwh | insolation_kwh_m2 | reading |
|---|---|---|---|---|
| 2026-01 | 1.6894 | 100.84 | 59.69 | above 1: open question |
| 2026-02 | 1.4602 | 101.55 | 69.545 | above 1: open question |
| 2026-03 | 1.1425 | 111.986 | 98.022 | above 1: open question |
| 2026-04 | 0.9293 | 130.975 | 140.934 | normal range |
| 2026-05 | 0.8474 | 146.729 | 173.146 | normal range |
| 2026-06 | 0.7804 | 144.219 | 184.794 | normal range |
| 2026-07 | 0.8083 | 143.625 | 177.68 | normal range |
| 2026-08 | 0.8616 | 140.785 | 163.395 | normal range |
