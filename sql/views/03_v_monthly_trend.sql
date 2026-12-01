-- v_monthly_trend
-- Question: how does monthly consumption move, and how much does it change month over month?
-- How: monthly kWh in a CTE, then LAG() fetches the previous month to compute the % change.
-- days_recorded marks partial months (the data starts and ends mid-month).
DROP VIEW IF EXISTS v_monthly_trend CASCADE;
CREATE VIEW v_monthly_trend AS
WITH monthly AS (
    SELECT
        date_trunc('month', ts)::date     AS month_start,
        SUM(global_active_power) / 60.0   AS kwh,
        CEIL(COUNT(*) / 1440.0)::int      AS days_recorded  -- 1440 minutes per day; avoids a 2M-row DISTINCT sort
    FROM readings
    GROUP BY 1
),
with_prev AS (
    SELECT *, LAG(kwh) OVER (ORDER BY month_start) AS prev_kwh
    FROM monthly
)
SELECT
    month_start,
    ROUND(kwh::numeric, 1)                                                AS kwh,
    days_recorded,
    ROUND(prev_kwh::numeric, 1)                                           AS prev_month_kwh,
    ROUND((100.0 * (kwh - prev_kwh) / NULLIF(prev_kwh, 0))::numeric, 1)   AS mom_change_pct
FROM with_prev;
