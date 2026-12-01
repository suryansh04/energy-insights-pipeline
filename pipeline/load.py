"""Load: write accepted and rejected rows to Postgres with COPY, idempotently.

Rows are COPYed in batches into a temp staging table, then merged with
INSERT ... ON CONFLICT DO NOTHING, all inside one transaction. Running the
load twice therefore never creates duplicates. --full-refresh truncates the
tables first (same transaction) for a clean rebuild.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import polars as pl
from sqlalchemy import Connection, Engine, text

from pipeline.quality import CheckResult, QualityResult

BATCH_SIZE = 100_000

READING_TABLE_COLS = [
    "ts", "global_active_power", "global_reactive_power", "voltage", "global_intensity",
    "sub_metering_1", "sub_metering_2", "sub_metering_3", "sub_metering_other",
    "hour", "day_of_week", "month", "year", "is_weekend", "season", "has_nulls", "run_id",
]
REJECTED_TABLE_COLS = [
    "ts", "global_active_power", "global_reactive_power", "voltage", "global_intensity",
    "sub_metering_1", "sub_metering_2", "sub_metering_3", "sub_metering_other", "reason", "run_id",
]


@dataclass(frozen=True)
class LoadResult:
    readings_inserted: int
    rejected_inserted: int


def copy_frame(conn: Connection, table: str, df: pl.DataFrame, batch_size: int = BATCH_SIZE) -> None:
    """Stream a frame into table via COPY ... FROM STDIN (CSV), batch_size rows at a time."""
    cols = ", ".join(df.columns)
    raw = conn.connection.driver_connection  # psycopg 3 connection
    with raw.cursor() as cur, cur.copy(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv)") as cp:
        for offset in range(0, df.height, batch_size):
            batch = df.slice(offset, batch_size)
            cp.write(batch.write_csv(include_header=False, datetime_format="%Y-%m-%d %H:%M:%S",
                                     null_value="").encode())


def merge_via_staging(conn: Connection, table: str, df: pl.DataFrame, conflict: str) -> int:
    """COPY into a temp copy of table, then insert new rows only. Returns rows inserted."""
    stage = f"stage_{table}"
    conn.exec_driver_sql(f"CREATE TEMP TABLE {stage} (LIKE {table} INCLUDING DEFAULTS) ON COMMIT DROP")
    if df.height:
        copy_frame(conn, stage, df)
    cols = ", ".join(df.columns)
    result = conn.exec_driver_sql(
        f"INSERT INTO {table} ({cols}) SELECT {cols} FROM {stage} ON CONFLICT {conflict} DO NOTHING"
    )
    return result.rowcount


def outside_loaded_range(conn: Connection, df: pl.DataFrame) -> pl.DataFrame:
    """Readings are an append-only time series: only rows before the earliest or after the latest
    loaded timestamp can be new. Filtering client-side means a daily re-run sends ~0 rows over
    the network; ON CONFLICT still guards against duplicates."""
    lo, hi = conn.exec_driver_sql("SELECT min(ts), max(ts) FROM readings").one()
    if lo is None:
        return df
    return df.filter((pl.col("ts") < lo) | (pl.col("ts") > hi))


def load(engine: Engine, qr: QualityResult, run_id: int, full_refresh: bool = False) -> LoadResult:
    """Load accepted rows into readings and rejected rows into rejected_readings atomically."""
    readings = qr.accepted.with_columns(pl.lit(run_id).alias("run_id")).select(READING_TABLE_COLS)
    rejected = qr.rejected.with_columns(pl.lit(run_id).alias("run_id")).select(REJECTED_TABLE_COLS)
    with engine.begin() as conn:
        # Hosted Postgres (e.g. Supabase) sets a statement timeout; a 2M-row COPY needs longer.
        conn.exec_driver_sql("SET LOCAL statement_timeout = 0")
        if full_refresh:
            conn.exec_driver_sql("TRUNCATE readings, rejected_readings")
        empty = conn.exec_driver_sql("SELECT NOT EXISTS (SELECT 1 FROM readings)").scalar()
        if empty:
            copy_frame(conn, "readings", readings)  # fast path: no staging needed for an empty table
            n_read = readings.height
        else:
            n_read = merge_via_staging(conn, "readings", outside_loaded_range(conn, readings), "(ts)")
        n_rej = merge_via_staging(conn, "rejected_readings", rejected, "(ts, reason)")
    return LoadResult(n_read, n_rej)


def start_run(engine: Engine) -> int:
    with engine.begin() as conn:
        return conn.execute(text("INSERT INTO pipeline_runs (status) VALUES ('running') RETURNING run_id")).scalar_one()


def finish_run(engine: Engine, run_id: int, status: str, *, rows_read: int | None = None,
               rows_loaded: int | None = None, rows_rejected: int | None = None,
               quality_score: float | None = None, message: str | None = None,
               report_md: str | None = None) -> None:
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE pipeline_runs
               SET finished_at = :finished, status = :status, rows_read = :rows_read,
                   rows_loaded = :rows_loaded, rows_rejected = :rows_rejected,
                   quality_score = :score, message = :message, report_md = :report
             WHERE run_id = :run_id"""),
            dict(finished=datetime.now(), status=status, rows_read=rows_read, rows_loaded=rows_loaded,
                 rows_rejected=rows_rejected, score=quality_score, message=message,
                 report=report_md, run_id=run_id))


def save_checks(engine: Engine, run_id: int, checks: list[CheckResult]) -> None:
    rows = [dict(run_id=run_id, i=i, name=c.check, status=c.status, n=c.failed_rows, detail=c.detail)
            for i, c in enumerate(checks)]
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM quality_checks WHERE run_id = :run_id"), {"run_id": run_id})
        if rows:
            conn.execute(text("""
                INSERT INTO quality_checks (run_id, check_order, check_name, status, rows_affected, detail)
                VALUES (:run_id, :i, :name, :status, :n, :detail)"""), rows)
