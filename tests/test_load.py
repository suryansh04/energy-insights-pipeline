from pipeline.db import scalar
from pipeline.run import run_pipeline

HEADER = ("Date;Time;Global_active_power;Global_reactive_power;Voltage;Global_intensity;"
          "Sub_metering_1;Sub_metering_2;Sub_metering_3")
# 30 good minutes, 1 all-null minute (kept, flagged), 1 bad-voltage minute (rejected) -> 32 rows
GOOD = [f"1/1/2008;00:{m:02d}:00;1.200;0.100;240.00;5.0;1.000;1.000;10.000" for m in range(30)]
SAMPLE = "\n".join([HEADER, *GOOD, "1/1/2008;00:30:00;?;?;?;?;?;?;",
                    "1/1/2008;00:31:00;1.200;0.100;300.00;5.0;1.000;1.000;10.000"]) + "\n"
N_LOADED = 31


def _run(engine, tmp_path, **kw) -> bool:
    raw = tmp_path / "raw.txt"
    raw.write_text(SAMPLE)
    return run_pipeline(raw, engine, tmp_path / "report.md", max_reject_pct=50.0, **kw)


def test_load_counts_and_run_log(clean_db, tmp_path):
    assert _run(clean_db, tmp_path)
    assert scalar(clean_db, "SELECT count(*) FROM readings") == N_LOADED
    assert scalar(clean_db, "SELECT count(*) FROM readings WHERE has_nulls") == 1
    assert scalar(clean_db, "SELECT reason FROM rejected_readings") == "invalid_voltage"
    assert scalar(clean_db, "SELECT status FROM pipeline_runs") == "success"
    assert scalar(clean_db, "SELECT count(*) FROM quality_checks") > 5


def test_pipeline_is_idempotent(clean_db, tmp_path):
    _run(clean_db, tmp_path)
    _run(clean_db, tmp_path)
    _run(clean_db, tmp_path, full_refresh=True)
    assert scalar(clean_db, "SELECT count(*) FROM readings") == N_LOADED
    assert scalar(clean_db, "SELECT count(*) FROM rejected_readings") == 1
    assert scalar(clean_db, "SELECT count(*) FROM pipeline_runs WHERE status = 'success'") == 3


def test_quality_failure_marks_run_failed(clean_db, tmp_path):
    raw = tmp_path / "raw.txt"
    raw.write_text(SAMPLE)
    ok = run_pipeline(raw, clean_db, tmp_path / "report.md", max_reject_pct=1.0)
    assert not ok
    assert scalar(clean_db, "SELECT status FROM pipeline_runs") == "failed"
    assert scalar(clean_db, "SELECT count(*) FROM readings") == 0


def test_incremental_run_adds_only_new_minutes(clean_db, tmp_path):
    _run(clean_db, tmp_path)
    raw = tmp_path / "raw.txt"
    raw.write_text(SAMPLE + "1/1/2008;00:32:00;1.200;0.100;240.00;5.0;1.000;1.000;10.000\n")
    assert run_pipeline(raw, clean_db, tmp_path / "report.md", max_reject_pct=50.0)
    assert scalar(clean_db, "SELECT count(*) FROM readings") == N_LOADED + 1
    assert scalar(clean_db, "SELECT rows_loaded FROM pipeline_runs ORDER BY run_id DESC LIMIT 1") == 1
