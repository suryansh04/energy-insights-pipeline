-- v_hourly_profile
-- Question: what does a typical day look like, hour by hour, on weekdays vs weekends?
-- How: average kW per hour of day, split by a CASE-derived day type. A window function then
-- compares each hour with the average hour of the same day type (index 1.0 = average hour).
DROP VIEW IF EXISTS v_hourly_profile CASCADE;
CREATE VIEW v_hourly_profile AS
WITH by_hour AS (
    SELECT
        CASE WHEN is_weekend THEN 'Weekend' ELSE 'Weekday' END  AS day_type,
        hour,
        AVG(global_active_power)                                AS avg_kw,
        COUNT(global_active_power)                              AS minutes
    FROM readings
    GROUP BY 1, 2
)
SELECT
    day_type,
    hour,
    ROUND(avg_kw::numeric, 3)                                                 AS avg_kw,
    ROUND((avg_kw / AVG(avg_kw) OVER (PARTITION BY day_type))::numeric, 2)    AS index_vs_day_avg,
    minutes
FROM by_hour;
