-- Core tables for the Energy Insights pipeline. Safe to run repeatedly.

-- One row per minute. The primary key gives a unique B-tree index on ts.
CREATE TABLE IF NOT EXISTS readings (
    ts                     TIMESTAMP        PRIMARY KEY,
    global_active_power    DOUBLE PRECISION,   -- kW
    global_reactive_power  DOUBLE PRECISION,   -- kW
    voltage                DOUBLE PRECISION,   -- V
    global_intensity       DOUBLE PRECISION,   -- A
    sub_metering_1         DOUBLE PRECISION,   -- Wh, kitchen
    sub_metering_2         DOUBLE PRECISION,   -- Wh, laundry room
    sub_metering_3         DOUBLE PRECISION,   -- Wh, water heater + AC
    sub_metering_other     DOUBLE PRECISION,   -- Wh, everything else
    hour                   SMALLINT  NOT NULL,
    day_of_week            SMALLINT  NOT NULL, -- 0 = Monday
    month                  SMALLINT  NOT NULL,
    year                   SMALLINT  NOT NULL,
    is_weekend             BOOLEAN   NOT NULL,
    season                 TEXT      NOT NULL,
    has_nulls              BOOLEAN   NOT NULL,
    run_id                 INTEGER
);
-- Explicit timestamp index for range scans (BRIN is tiny and ideal for append-only time series).
CREATE INDEX IF NOT EXISTS idx_readings_ts_brin ON readings USING BRIN (ts);

-- Rows that broke a hard quality rule. Never silently dropped.
CREATE TABLE IF NOT EXISTS rejected_readings (
    id                     BIGSERIAL PRIMARY KEY,
    ts                     TIMESTAMP NOT NULL,
    global_active_power    DOUBLE PRECISION,
    global_reactive_power  DOUBLE PRECISION,
    voltage                DOUBLE PRECISION,
    global_intensity       DOUBLE PRECISION,
    sub_metering_1         DOUBLE PRECISION,
    sub_metering_2         DOUBLE PRECISION,
    sub_metering_3         DOUBLE PRECISION,
    sub_metering_other     DOUBLE PRECISION,
    reason                 TEXT      NOT NULL,
    run_id                 INTEGER,
    rejected_at            TIMESTAMP NOT NULL DEFAULT now(),
    UNIQUE (ts, reason)
);
CREATE INDEX IF NOT EXISTS idx_rejected_ts ON rejected_readings (ts);

-- Audit log: one row per pipeline run.
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id          SERIAL PRIMARY KEY,
    started_at      TIMESTAMP NOT NULL DEFAULT now(),
    finished_at     TIMESTAMP,
    rows_read       BIGINT,
    rows_loaded     BIGINT,
    rows_rejected   BIGINT,
    quality_score   DOUBLE PRECISION,
    status          TEXT NOT NULL DEFAULT 'running'
                    CHECK (status IN ('running', 'success', 'failed')),
    message         TEXT,
    report_md       TEXT
);

-- Pass/fail results of each quality check, per run (feeds the dashboard).
CREATE TABLE IF NOT EXISTS quality_checks (
    run_id          INTEGER NOT NULL REFERENCES pipeline_runs (run_id) ON DELETE CASCADE,
    check_order     SMALLINT NOT NULL,
    check_name      TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('PASS', 'WARN', 'FAIL')),
    rows_affected   BIGINT NOT NULL,
    detail          TEXT,
    PRIMARY KEY (run_id, check_order)
);
