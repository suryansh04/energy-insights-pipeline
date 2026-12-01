-- v_daily_usage
-- Question: how many kWh did the house use each day?
-- How: each reading is the average kW over one minute, so kWh = SUM(kW) / 60. A CTE aggregates
-- per calendar day; recorded minutes are counted so days hit by meter outages can be
-- recognised (coverage_pct, is_complete_day) and excluded from statistics they would skew.
DROP VIEW IF EXISTS v_daily_usage CASCADE;
CREATE VIEW v_daily_usage AS
WITH per_day AS (
    SELECT
        ts::date                          AS day,
        SUM(global_active_power) / 60.0   AS kwh,
        COUNT(global_active_power)        AS minutes_recorded,
        MIN(season)                       AS season
    FROM readings
    GROUP BY ts::date
)
SELECT
    day,
    ROUND(kwh::numeric, 3)                       AS kwh,
    minutes_recorded,
    ROUND(100.0 * minutes_recorded / 1440, 1)    AS coverage_pct,
    minutes_recorded >= 1296                     AS is_complete_day,  -- at least 90% of minutes
    season,
    EXTRACT(ISODOW FROM day) IN (6, 7)           AS is_weekend
FROM per_day;
