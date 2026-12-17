-- Q8: How does the performance ratio change over the year?
-- pr_ghi uses horizontal radiation; the panels are tilted, so winter values exceed 1 (tilt and azimuth unknown).
SELECT
    month,
    pr_ghi,
    energy_kwh,
    insolation_kwh_m2,
    CASE WHEN pr_ghi > 1 THEN 'tilt gain (winter sun)' ELSE 'normal range' END AS reading
FROM performance_ratio
ORDER BY month;
