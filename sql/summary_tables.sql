-- Small pre-aggregated tables for the dashboard, rebuilt from the views after every load.
-- The dashboard reads these (tens of thousands of rows at most) instead of 2M raw readings.
-- The whole file runs in one transaction, so readers never see a half-built table.

DROP TABLE IF EXISTS summary_daily;
CREATE TABLE summary_daily AS
SELECT
    d.day, d.kwh, d.minutes_recorded, d.coverage_pct, d.is_complete_day, d.season, d.is_weekend,
    r.rolling_7day_kwh,
    a.z_score,
    (a.day IS NOT NULL) AS is_anomaly
FROM v_daily_usage d
JOIN v_rolling_7day r USING (day)
LEFT JOIN v_anomalies a USING (day)
ORDER BY d.day;

-- Day x hour grain so the heatmap and hourly profile can follow the dashboard date filter.
DROP TABLE IF EXISTS summary_hourly;
CREATE TABLE summary_hourly AS
SELECT
    ts::date                     AS day,
    hour,
    day_of_week,
    SUM(global_active_power)     AS sum_kw,
    COUNT(global_active_power)   AS minutes
FROM readings
GROUP BY 1, 2, 3
ORDER BY 1, 2;

DROP TABLE IF EXISTS summary_submeter_monthly;
CREATE TABLE summary_submeter_monthly AS SELECT * FROM v_submeter_share ORDER BY month_start;

DROP TABLE IF EXISTS summary_monthly;
CREATE TABLE summary_monthly AS SELECT * FROM v_monthly_trend ORDER BY month_start;

DROP TABLE IF EXISTS summary_peak_hours;
CREATE TABLE summary_peak_hours AS SELECT * FROM v_peak_hours ORDER BY month_start, peak_rank;

DROP TABLE IF EXISTS summary_seasonal;
CREATE TABLE summary_seasonal AS SELECT * FROM v_seasonal_usage ORDER BY season_order;

DROP TABLE IF EXISTS summary_hourly_profile;
CREATE TABLE summary_hourly_profile AS SELECT * FROM v_hourly_profile ORDER BY day_type, hour;

DROP TABLE IF EXISTS summary_rejected;
CREATE TABLE summary_rejected AS
SELECT reason, COUNT(*) AS rows_rejected, MIN(ts) AS first_ts, MAX(ts) AS last_ts
FROM rejected_readings
GROUP BY reason
ORDER BY rows_rejected DESC;
