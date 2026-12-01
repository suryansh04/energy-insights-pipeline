"""Load a small known sample into the test database and check view outputs."""
from datetime import datetime, timedelta

import pytest

from pipeline.db import apply_schema, scalar
from pipeline.load import load, start_run
from pipeline.quality import run_checks
from pipeline.run import refresh_analytics
from tests.conftest import make_clean


def day_rows(day: datetime, kw: float, sub3_wh: float = 0.0) -> list[dict]:
    """1440 minutes at a constant kW (so the day uses kw * 24 kWh)."""
    return [{"ts": day + timedelta(minutes=m), "global_active_power": kw, "global_reactive_power": 0.1,
             "voltage": 240.0, "global_intensity": 5.0, "sub_metering_1": 0.0, "sub_metering_2": 0.0,
             "sub_metering_3": sub3_wh} for m in range(1440)]


@pytest.fixture
def loaded(clean_db):
    """Jan 31 2008 at 1.2 kW (28.8 kWh), Feb 1 2008 at 2.4 kW (57.6 kWh, 5 Wh/min on heater)."""
    rows = day_rows(datetime(2008, 1, 31), 1.2) + day_rows(datetime(2008, 2, 1), 2.4, sub3_wh=5.0)
    _load(clean_db, rows)
    return clean_db


def _load(engine, rows: list[dict]) -> None:
    apply_schema(engine)
    qr = run_checks(make_clean(rows), max_reject_pct=100)
    load(engine, qr, start_run(engine))
    refresh_analytics(engine)


def q(engine, sql: str):
    return scalar(engine, sql)


def test_daily_usage(loaded):
    assert float(q(loaded, "SELECT kwh FROM v_daily_usage WHERE day = '2008-01-31'")) == pytest.approx(28.8)
    assert float(q(loaded, "SELECT kwh FROM v_daily_usage WHERE day = '2008-02-01'")) == pytest.approx(57.6)
    assert q(loaded, "SELECT bool_and(is_complete_day) FROM v_daily_usage") is True


def test_monthly_trend_lag(loaded):
    assert float(q(loaded, "SELECT mom_change_pct FROM v_monthly_trend WHERE month_start = '2008-02-01'")) == 100.0
    assert q(loaded, "SELECT mom_change_pct FROM v_monthly_trend WHERE month_start = '2008-01-01'") is None


def test_rolling_7day(loaded):
    assert float(q(loaded, "SELECT rolling_7day_kwh FROM v_rolling_7day WHERE day = '2008-02-01'")) \
        == pytest.approx(43.2)


def test_submeter_share(loaded):
    # Feb: 40 Wh/min total, 5 Wh/min heater -> 12.5% heater, 87.5% other
    row = "SELECT {} FROM v_submeter_share WHERE month_start = '2008-02-01'"
    assert float(q(loaded, row.format("heater_ac_pct"))) == 12.5
    assert float(q(loaded, row.format("other_pct"))) == 87.5
    assert float(q(loaded, row.format("total_kwh"))) == pytest.approx(57.6)


def test_seasonal_and_hourly(loaded):
    assert float(q(loaded, "SELECT avg_daily_kwh FROM v_seasonal_usage WHERE season = 'Winter'")) \
        == pytest.approx(43.2)
    # 31 Jan 2008 was Thursday, 1 Feb Friday -> weekday only, flat 1.8 kW average every hour
    assert q(loaded, "SELECT count(*) FROM v_hourly_profile") == 24
    assert float(q(loaded, "SELECT avg(avg_kw) FROM v_hourly_profile")) == pytest.approx(1.8)


def test_peak_hours_rank(loaded):
    # Flat usage: every hour ties at rank 1 per month
    assert q(loaded, "SELECT max(peak_rank) FROM v_peak_hours") == 1


def test_anomaly_detected(clean_db):
    start = datetime(2008, 3, 1)
    rows: list[dict] = []
    for d in range(25):
        rows += day_rows(start + timedelta(days=d), 0.40 if d % 2 else 0.44)
    rows += day_rows(start + timedelta(days=25), 2.0)  # 48 kWh spike
    _load(clean_db, rows)
    assert q(clean_db, "SELECT count(*) FROM v_anomalies") == 1
    assert str(q(clean_db, "SELECT day FROM v_anomalies")) == "2008-03-26"
    assert q(clean_db, "SELECT direction FROM v_anomalies") == "High"
    assert q(clean_db, "SELECT count(*) FROM summary_daily WHERE is_anomaly") == 1


def test_summary_tables_built(loaded):
    for t in ["summary_daily", "summary_hourly", "summary_submeter_monthly", "summary_monthly",
              "summary_peak_hours", "summary_seasonal", "summary_hourly_profile", "summary_rejected"]:
        assert q(loaded, f"SELECT to_regclass('{t}') IS NOT NULL") is True
    assert q(loaded, "SELECT count(*) FROM summary_daily") == 2
