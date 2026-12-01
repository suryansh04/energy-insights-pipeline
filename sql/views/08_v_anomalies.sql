-- v_anomalies
-- Question: which days were unusually high or low compared with the recent norm?
-- How: for each complete day, take the mean and standard deviation of the previous 30 complete
-- days (window frame ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING), compute a z-score and keep
-- days with |z| > 3. Outage days are excluded so they do not show up as false alarms.
DROP VIEW IF EXISTS v_anomalies CASCADE;
CREATE VIEW v_anomalies AS
WITH stats AS (
    SELECT
        day,
        kwh,
        AVG(kwh)         OVER w   AS mean_30d,
        STDDEV_SAMP(kwh) OVER w   AS sd_30d,
        COUNT(*)         OVER w   AS n_prior
    FROM v_daily_usage
    WHERE is_complete_day
    WINDOW w AS (ORDER BY day ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING)
),
scored AS (
    SELECT *, (kwh - mean_30d) / NULLIF(sd_30d, 0) AS z_score
    FROM stats
    WHERE n_prior >= 20
)
SELECT
    day,
    kwh,
    ROUND(mean_30d, 3)                                  AS mean_30d,
    ROUND(sd_30d, 3)                                    AS sd_30d,
    ROUND(z_score, 2)                                   AS z_score,
    CASE WHEN z_score > 0 THEN 'High' ELSE 'Low' END    AS direction
FROM scored
WHERE ABS(z_score) > 3;
