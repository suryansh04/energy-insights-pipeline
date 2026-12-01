from datetime import datetime, timedelta

from pipeline.quality import render_report, run_checks, split_rejected, timeline_gaps
from tests.conftest import make_clean

T0 = datetime(2008, 1, 1, 0, 0)


def good(i: int, **over) -> dict:
    """A valid reading i minutes after T0 (1.2 kW = 20 Wh/min; sub-meters 12 Wh)."""
    row = {"ts": T0 + timedelta(minutes=i), "global_active_power": 1.2, "global_reactive_power": 0.1,
           "voltage": 240.0, "global_intensity": 5.0, "sub_metering_1": 1.0,
           "sub_metering_2": 1.0, "sub_metering_3": 10.0}
    row.update(over)
    return row


def reasons(rows: list[dict]) -> list[str]:
    _, rej = split_rejected(make_clean(rows))
    return rej["reason"].to_list()


def test_clean_rows_pass():
    res = run_checks(make_clean([good(i) for i in range(5)]))
    assert res.rejected.height == 0 and res.passed
    assert res.score == 100.0


def test_negative_power_rejected():
    assert reasons([good(0), good(1, global_active_power=-0.5)]) == ["negative_power; submeter_exceeds_total"]


def test_bad_voltage_rejected():
    assert reasons([good(0), good(1, voltage=300.0), good(2, voltage=150.0)]) == ["invalid_voltage"] * 2


def test_negative_submeter_rejected():
    assert reasons([good(0, sub_metering_2=-1.0)]) == ["negative_submeter"]


def test_duplicate_timestamp_rejected():
    res = run_checks(make_clean([good(0), good(0), good(1)]))
    assert res.accepted.height == 2
    assert res.rejected["reason"].to_list() == ["duplicate_timestamp"]


def test_submeters_exceed_total_rejected():
    assert reasons([good(0, sub_metering_3=28.0)]) == ["submeter_exceeds_total"]  # 30 Wh > 20 Wh


def test_submeter_rounding_within_tolerance_kept():
    assert reasons([good(0, sub_metering_3=18.5)]) == []  # 20.5 Wh vs 20 Wh, inside 1 Wh tolerance


def test_null_rows_kept_and_flagged():
    res = run_checks(make_clean([good(0), good(1, voltage=None, global_active_power=None)]))
    assert res.accepted.height == 2
    assert res.accepted["has_nulls"].to_list() == [False, True]


def test_timeline_gap_detected():
    missing, count, longest = timeline_gaps(make_clean([good(0), good(1), good(10)])["ts"])
    assert (missing, count, longest[2]) == (8, 1, 8)


def test_longest_null_run():
    rows = [good(0), good(1, voltage=None), good(2, voltage=None), good(3), good(4, voltage=None)]
    res = run_checks(make_clean(rows))
    assert res.longest_outage[2] == 2
    assert res.longest_outage[0] == T0 + timedelta(minutes=1)


def test_schema_passes_on_accepted():
    res = run_checks(make_clean([good(0), good(1, voltage=999.0)]))
    schema = next(c for c in res.checks if c.check.startswith("Schema"))
    assert schema.status == "PASS"


def test_threshold_fails_run():
    res = run_checks(make_clean([good(i) for i in range(10)] + [good(20, voltage=999.0)]), max_reject_pct=1.0)
    assert not res.passed


def test_report_renders():
    md = render_report(run_checks(make_clean([good(0), good(1, voltage=999.0)])))
    assert "Data Quality Report" in md and "invalid_voltage" in md and "| Check |" in md
