-- Q5: How do rainy days compare with dry days of the same month?
WITH d AS (
    SELECT *, median(energy_kwh) OVER (PARTITION BY month) AS month_median_kwh
    FROM daily_yield
    WHERE NOT inverter_outage
)
SELECT
    CASE WHEN rain_mm >= 1 THEN 'rainy (>= 1 mm)' ELSE 'dry' END  AS day_type,
    count(*)                                                       AS days,
    round(avg(energy_kwh), 2)                                      AS avg_kwh,
    round(avg(energy_kwh / month_median_kwh), 3)                   AS energy_vs_month_median,
    round(avg(insolation_kwh_m2), 2)                               AS avg_insolation_kwh_m2
FROM d
GROUP BY 1
ORDER BY 1;
