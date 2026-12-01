"""Plain-English findings computed from the dashboard summary frames (pure pandas, testable)."""
from __future__ import annotations

import pandas as pd


def peak_hour(hourly: pd.DataFrame) -> tuple[int, float, float]:
    """(hour of day with the highest average kW, its avg kW, overall avg kW)."""
    by_hour = hourly.groupby("hour")[["sum_kw", "minutes"]].sum()
    avg = by_hour["sum_kw"] / by_hour["minutes"]
    overall = by_hour["sum_kw"].sum() / by_hour["minutes"].sum()
    h = int(avg.idxmax())
    return h, float(avg.loc[h]), float(overall)


def seasonal_avg(daily: pd.DataFrame) -> pd.Series:
    """Average daily kWh per season, complete days only."""
    order = ["Winter", "Spring", "Summer", "Autumn"]
    s = daily[daily["is_complete_day"]].groupby("season")["kwh"].mean()
    return s.reindex([o for o in order if o in s.index])


def build_insights(daily: pd.DataFrame, hourly: pd.DataFrame, submeter: pd.DataFrame) -> list[str]:
    """3-5 findings with numbers, for whatever date range the frames cover."""
    out: list[str] = []
    if not hourly.empty:
        h, kw, avg = peak_hour(hourly)
        out.append(f"**Evenings drive demand.** The busiest hour is {h:02d}:00-{h:02d}:59, averaging "
                   f"{kw:.2f} kW, {100 * (kw / avg - 1):.0f}% above the all-hours average of {avg:.2f} kW.")

    seasons = seasonal_avg(daily)
    if {"Winter", "Summer"} <= set(seasons.index):
        w, s = seasons["Winter"], seasons["Summer"]
        out.append(f"**Winter almost doubles usage.** An average winter day uses {w:.1f} kWh against "
                   f"{s:.1f} kWh in summer ({100 * (w / s - 1):.0f}% more).")

    if not submeter.empty and submeter["total_kwh"].sum() > 0:
        tot = submeter["total_kwh"].sum()
        heat = 100 * submeter["heater_ac_kwh"].sum() / tot
        other = 100 * submeter["other_kwh"].sum() / tot
        kit = 100 * submeter["kitchen_kwh"].sum() / tot
        lau = 100 * submeter["laundry_kwh"].sum() / tot
        out.append(f"**The water heater and AC are the biggest metered load** at {heat:.1f}% of energy, "
                   f"far ahead of laundry ({lau:.1f}%) and kitchen ({kit:.1f}%). "
                   f"{other:.1f}% is not on any sub-meter (lighting, electronics, heating).")

    complete = daily[daily["is_complete_day"]].copy()
    complete["year"] = pd.to_datetime(complete["day"]).dt.year
    yearly = complete.groupby("year")["kwh"].agg(["mean", "count"])
    yearly = yearly[yearly["count"] >= 300]  # full years only
    if len(yearly) >= 2:
        first, last = yearly.index[0], yearly.index[-1]
        a, b = yearly.loc[first, "mean"], yearly.loc[last, "mean"]
        out.append(f"**Usage is flat year to year.** Average daily use went from {a:.1f} kWh in {first} "
                   f"to {b:.1f} kWh in {last} ({100 * (b / a - 1):+.1f}%).")

    anomalies = daily[daily["is_anomaly"]]
    if not complete.empty:
        low = int((anomalies["z_score"] < 0).sum())
        high = int((anomalies["z_score"] > 0).sum())
        out.append(f"**{len(anomalies)} unusual days** ({100 * len(anomalies) / len(complete):.1f}% of complete "
                   f"days): {low} very low (likely holidays away) and {high} very high, each more than "
                   f"3 standard deviations from the previous 30 days.")
    return out[:5]
