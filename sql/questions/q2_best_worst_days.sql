-- Q2: What were the best and the worst production days of each month?
WITH ranked AS (
    SELECT month, day, energy_kwh, insolation_kwh_m2,
        row_number() OVER (PARTITION BY month ORDER BY energy_kwh DESC) AS best,
        row_number() OVER (PARTITION BY month ORDER BY energy_kwh ASC)  AS worst
    FROM daily_yield
)
SELECT month,
    max(day)        FILTER (WHERE best = 1)  AS best_day,
    max(energy_kwh) FILTER (WHERE best = 1)  AS best_kwh,
    max(day)        FILTER (WHERE worst = 1) AS worst_day,
    max(energy_kwh) FILTER (WHERE worst = 1) AS worst_kwh
FROM ranked
GROUP BY month
ORDER BY month;
