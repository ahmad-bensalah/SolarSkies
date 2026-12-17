-- Q3: At the same sunlight, how much output does heat cost?
-- Output per W/m2 of radiation by temperature band, April-August only: in winter the tilted panels
-- gain over the flat sensor, which would mix the season into the temperature effect.
SELECT
    radiation_band_wm2,
    temp_band_c,
    sum(hours)                                         AS hours,
    round(sum(w_per_wm2 * hours) / sum(hours), 3)      AS w_per_wm2
FROM weather_vs_pv
WHERE radiation_band_wm2 BETWEEN 400 AND 800 AND month >= '2026-04'
GROUP BY radiation_band_wm2, temp_band_c
HAVING sum(hours) >= 10
ORDER BY radiation_band_wm2,
    CASE temp_band_c WHEN '<20' THEN 1 WHEN '20-30' THEN 2 WHEN '30-40' THEN 3 ELSE 4 END;
