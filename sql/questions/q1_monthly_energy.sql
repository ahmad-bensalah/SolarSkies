-- Q1: How much energy does the plant produce each month, and per kWp per day?
SELECT
    month,
    energy_kwh,
    round(energy_kwh / days, 2)               AS kwh_per_day,
    round(energy_kwh / days / 1.0, 2)         AS kwh_per_kwp_day,   -- 1 kWp plant
    insolation_kwh_m2
FROM performance_ratio
ORDER BY month;
