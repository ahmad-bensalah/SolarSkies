-- Q7: How reliable is the data behind each month?
SELECT
    month,
    round(100 * availability, 1)   AS daylight_measured_pct,
    quarantined_hours,
    imputed_hours,
    filled_hours                   AS night_or_low_light_hours
FROM performance_ratio
ORDER BY month;
