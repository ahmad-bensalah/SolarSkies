-- Q8: How does the performance ratio change over the year?
-- pr_ghi uses horizontal radiation. Winter values exceed 1, and the panel tilt does not explain it: pr_poa on the
-- panel plane stays at 1.5 or more in January for any tilt from 30 to 90 degrees. Open question for the data
-- owner (docs/data-dictionary.md, question 6): a sensor reading low in winter, or a plant larger than 1 kWp.
SELECT
    month,
    pr_ghi,
    energy_kwh,
    insolation_kwh_m2,
    CASE WHEN pr_ghi > 1 THEN 'above 1: open question' ELSE 'normal range' END AS reading
FROM performance_ratio
ORDER BY month;
