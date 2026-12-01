-- v_rolling_7day
-- Question: what is the underlying trend in daily usage once day-to-day noise is smoothed out?
-- How: a window frame (ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) over v_daily_usage gives the
-- 7-day rolling average. The timeline has no missing days, so 7 rows = 7 calendar days.
DROP VIEW IF EXISTS v_rolling_7day CASCADE;
CREATE VIEW v_rolling_7day AS
SELECT
    day,
    kwh,
    ROUND(AVG(kwh) OVER w, 3)   AS rolling_7day_kwh,
    COUNT(*) OVER w             AS days_in_window
FROM v_daily_usage
WINDOW w AS (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW);
