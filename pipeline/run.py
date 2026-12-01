"""Run the full pipeline: extract -> transform -> quality -> load -> refresh views/summaries.

Usage:
    python -m pipeline.run                # incremental, idempotent load
    python -m pipeline.run --full-refresh # truncate and reload inside one transaction
    python -m pipeline.run --refresh-analytics  # rebuild views/summaries even if no new rows
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from sqlalchemy import Engine

from pipeline.config import get_settings
from pipeline.db import SQL_DIR, apply_schema, get_engine, run_sql_file, scalar
from pipeline.extract import read_raw
from pipeline.load import finish_run, load, save_checks, start_run
from pipeline.quality import render_report, run_checks
from pipeline.transform import transform

log = logging.getLogger("pipeline")


def refresh_analytics(engine: Engine) -> None:
    """(Re)create every analysis view, then rebuild the small dashboard summary tables."""
    for view in sorted((SQL_DIR / "views").glob("*.sql")):
        run_sql_file(engine, view)
    summaries = SQL_DIR / "summary_tables.sql"
    if summaries.exists():
        run_sql_file(engine, summaries)


def run_pipeline(raw_path: Path, engine: Engine, report_path: Path,
                 max_reject_pct: float, full_refresh: bool = False, force_refresh: bool = False) -> bool:
    """Execute every stage, log the run in pipeline_runs and return True on success."""
    apply_schema(engine)
    run_id = start_run(engine)
    log.info("run %s started", run_id)
    try:
        t0 = time.perf_counter()
        df, stats = transform(read_raw(raw_path))
        log.info("extract+transform: %s raw -> %s clean rows (%.1fs)", f"{stats.raw_rows:,}",
                 f"{stats.clean_rows:,}", time.perf_counter() - t0)

        qr = run_checks(df, stats, max_reject_pct)
        report = render_report(qr, run_id)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
        save_checks(engine, run_id, qr.checks)
        log.info("quality: %s accepted, %s rejected, score %.3f%%, %s", f"{qr.accepted.height:,}",
                 f"{qr.rejected.height:,}", qr.score, "PASSED" if qr.passed else "FAILED")

        if not qr.passed:
            finish_run(engine, run_id, "failed", rows_read=stats.raw_rows, rows_loaded=0,
                       rows_rejected=qr.rejected.height, quality_score=qr.score,
                       message="quality checks failed; nothing loaded", report_md=report)
            log.error("run %s failed quality gate; see %s", run_id, report_path)
            return False

        t1 = time.perf_counter()
        lr = load(engine, qr, run_id, full_refresh)
        log.info("load: %s readings, %s rejected rows inserted (%.1fs)", f"{lr.readings_inserted:,}",
                 f"{lr.rejected_inserted:,}", time.perf_counter() - t1)

        changed = lr.readings_inserted + lr.rejected_inserted > 0
        missing = scalar(engine, "SELECT to_regclass('summary_daily') IS NULL")
        if changed or missing or full_refresh or force_refresh:
            t2 = time.perf_counter()
            refresh_analytics(engine)
            log.info("views and summary tables refreshed (%.1fs)", time.perf_counter() - t2)
        else:
            log.info("no new rows: views and summary tables already up to date")
        finish_run(engine, run_id, "success", rows_read=stats.raw_rows, rows_loaded=lr.readings_inserted,
                   rows_rejected=qr.rejected.height, quality_score=qr.score,
                   message="full refresh" if full_refresh else "incremental", report_md=report)
        log.info("run %s succeeded in %.1fs", run_id, time.perf_counter() - t0)
        return True
    except Exception as exc:
        finish_run(engine, run_id, "failed", message=f"{type(exc).__name__}: {exc}"[:1000])
        log.exception("run %s crashed", run_id)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-refresh", action="store_true", help="truncate tables and reload")
    parser.add_argument("--refresh-analytics", action="store_true",
                        help="rebuild views and summary tables even when no new rows were loaded")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    s = get_settings()
    if not s.raw_data_path.exists():
        log.error("raw file missing: %s (run python scripts/download_data.py)", s.raw_data_path)
        return 2
    ok = run_pipeline(s.raw_data_path, get_engine(s.database_url), s.report_path,
                      s.max_reject_pct, args.full_refresh, args.refresh_analytics)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
