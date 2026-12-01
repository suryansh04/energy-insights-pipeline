-- v_seasonal_usage
-- Question: how much energy does an average day use in each season?
-- How: built on v_daily_usage, using complete days only so outages do not drag averages down.
-- A window function over all seasons shows each season relative to the average season.
DROP VIEW IF EXISTS v_seasonal_usage CASCADE;
CREATE VIEW v_seasonal_usage AS
WITH seasonal AS (
    SELECT
        season,
        AVG(kwh)    AS avg_daily_kwh,
        COUNT(*)    AS days
    FROM v_daily_usage
    WHERE is_complete_day
    GROUP BY season
)
SELECT
    season,
    ROUND(avg_daily_kwh, 2)                                               AS avg_daily_kwh,
    days,
    ROUND(100.0 * (avg_daily_kwh / AVG(avg_daily_kwh) OVER () - 1), 1)    AS pct_vs_avg_season,
    CASE season WHEN 'Winter' THEN 1 WHEN 'Spring' THEN 2
                WHEN 'Summer' THEN 3 ELSE 4 END                            AS season_order
FROM seasonal;
