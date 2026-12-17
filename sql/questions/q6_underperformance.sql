-- Q6: Which days lost production to an inverter outage or ran far below normal?
-- Outage: 3+ daylight hours with sun but no PV reading (quarantined).
-- Underperformance: sunny day (> 3 kWh/m2) yielding under half its month's median per unit of sunlight.
WITH d AS (
    SELECT *, energy_kwh / nullif(insolation_kwh_m2, 0) AS ratio,
        median(energy_kwh / nullif(insolation_kwh_m2, 0)) FILTER (WHERE NOT inverter_outage)
            OVER (PARTITION BY month) AS month_median
    FROM daily_yield
)
SELECT day,
    CASE WHEN inverter_outage THEN 'inverter outage' ELSE 'underperformance' END AS issue,
    energy_kwh,
    missing_daylight_hours,
    round(ratio, 3)        AS kwh_per_kwh_m2,
    round(month_median, 3) AS month_median
FROM d
WHERE inverter_outage OR (insolation_kwh_m2 > 3 AND ratio < 0.5 * month_median)
ORDER BY day;
