-- Q4: Do dusty days (high PM10) produce less for the same sunlight?
-- Each day's yield per unit of sunlight is compared with its own month's median (removes the season).
WITH d AS (
    SELECT *, energy_kwh / insolation_kwh_m2 AS ratio,
        median(energy_kwh / insolation_kwh_m2) OVER (PARTITION BY month) AS month_median
    FROM daily_yield
    WHERE insolation_kwh_m2 > 2 AND NOT inverter_outage AND pm10_avg IS NOT NULL
), t AS (
    SELECT *, ntile(3) OVER (PARTITION BY month ORDER BY pm10_avg) AS pm10_tercile FROM d
)
SELECT
    CASE pm10_tercile WHEN 1 THEN 'cleanest third' WHEN 2 THEN 'middle third' ELSE 'dustiest third' END AS pm10_level,
    count(*)                                         AS days,
    round(avg(pm10_avg), 1)                          AS avg_pm10,
    round(avg(ratio / month_median), 3)              AS yield_vs_month_median,
    count(*) FILTER (WHERE aq_extreme_day)           AS extreme_aq_days
FROM t
GROUP BY pm10_tercile
ORDER BY pm10_tercile;
