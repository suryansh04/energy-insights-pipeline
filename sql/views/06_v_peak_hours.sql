-- v_peak_hours
-- Question: in each month, which three hours of the day use the most power?
-- How: average kW per (month, hour of day) in a CTE, then RANK() partitioned by month and
-- ordered by usage; keep rank <= 3.
DROP VIEW IF EXISTS v_peak_hours CASCADE;
CREATE VIEW v_peak_hours AS
WITH month_hour AS (
    SELECT
        date_trunc('month', ts)::date     AS month_start,
        hour,
        AVG(global_active_power)          AS avg_kw,
        SUM(global_active_power) / 60.0   AS kwh
    FROM readings
    GROUP BY 1, 2
),
ranked AS (
    SELECT *, RANK() OVER (PARTITION BY month_start ORDER BY avg_kw DESC) AS peak_rank
    FROM month_hour
)
SELECT
    month_start,
    peak_rank,
    hour,
    ROUND(avg_kw::numeric, 3)   AS avg_kw,
    ROUND(kwh::numeric, 1)      AS kwh
FROM ranked
WHERE peak_rank <= 3;
