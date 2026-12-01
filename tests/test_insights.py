from datetime import date, timedelta

import pandas as pd

from dashboard.insights import build_insights, peak_hour, seasonal_avg


def test_peak_hour():
    hourly = pd.DataFrame({"hour": [0, 1, 20], "sum_kw": [60.0, 60.0, 240.0], "minutes": [60, 60, 60]})
    h, kw, avg = peak_hour(hourly)
    assert (h, kw, avg) == (20, 4.0, 2.0)


def test_seasonal_avg_complete_days_only():
    daily = pd.DataFrame({"season": ["Winter", "Winter", "Summer"], "kwh": [30.0, 5.0, 15.0],
                          "is_complete_day": [True, False, True]})
    s = seasonal_avg(daily)
    assert list(s.index) == ["Winter", "Summer"] and s["Winter"] == 30.0


def test_build_insights_has_numbers():
    days = [date(2008, 1, 1) + timedelta(days=i) for i in range(365 * 2)]
    daily = pd.DataFrame({
        "day": days, "kwh": [30.0 if d.month in (12, 1, 2) else 15.0 for d in days],
        "is_complete_day": True, "is_anomaly": False, "z_score": None,
        "season": ["Winter" if d.month in (12, 1, 2) else "Summer" for d in days]})
    hourly = pd.DataFrame({"hour": [8, 20], "sum_kw": [60.0, 120.0], "minutes": [60, 60]})
    sub = pd.DataFrame({"total_kwh": [100.0], "heater_ac_kwh": [35.0], "other_kwh": [50.0],
                        "kitchen_kwh": [7.0], "laundry_kwh": [8.0]})
    lines = build_insights(daily, hourly, sub)
    assert 3 <= len(lines) <= 5
    assert any("100% more" in line for line in lines)
    assert any("35.0%" in line for line in lines)
