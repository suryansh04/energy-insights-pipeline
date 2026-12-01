-- v_submeter_share
-- Question: where does the energy go each month: kitchen, laundry, water heater/AC or other?
-- How: sum each sub-meter (Wh -> kWh) per month over minutes where every reading exists, then
-- divide by the monthly total. "Other" is whole-house energy not covered by a sub-meter.
DROP VIEW IF EXISTS v_submeter_share CASCADE;
CREATE VIEW v_submeter_share AS
WITH monthly AS (
    SELECT
        date_trunc('month', ts)::date      AS month_start,
        SUM(sub_metering_1) / 1000.0       AS kitchen_kwh,
        SUM(sub_metering_2) / 1000.0       AS laundry_kwh,
        SUM(sub_metering_3) / 1000.0       AS heater_ac_kwh,
        SUM(sub_metering_other) / 1000.0   AS other_kwh,
        SUM(global_active_power) / 60.0    AS total_kwh
    FROM readings
    WHERE NOT has_nulls
    GROUP BY 1
)
SELECT
    month_start,
    ROUND(total_kwh::numeric, 1)                                     AS total_kwh,
    ROUND(kitchen_kwh::numeric, 1)                                   AS kitchen_kwh,
    ROUND(laundry_kwh::numeric, 1)                                   AS laundry_kwh,
    ROUND(heater_ac_kwh::numeric, 1)                                 AS heater_ac_kwh,
    ROUND(other_kwh::numeric, 1)                                     AS other_kwh,
    ROUND((100 * kitchen_kwh   / NULLIF(total_kwh, 0))::numeric, 1)  AS kitchen_pct,
    ROUND((100 * laundry_kwh   / NULLIF(total_kwh, 0))::numeric, 1)  AS laundry_pct,
    ROUND((100 * heater_ac_kwh / NULLIF(total_kwh, 0))::numeric, 1)  AS heater_ac_pct,
    ROUND((100 * other_kwh     / NULLIF(total_kwh, 0))::numeric, 1)  AS other_pct
FROM monthly;
