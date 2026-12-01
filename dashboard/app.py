"""Energy Insights dashboard. Reads only the small summary tables, never the 2M-row readings table.

Run: streamlit run dashboard/app.py
DB URL comes from st.secrets["DATABASE_URL"] (Streamlit Cloud) or the DATABASE_URL env var / .env.
"""
from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dashboard.insights import build_insights, peak_hour, seasonal_avg  # noqa: E402

# ---- Palette (reference dataviz palette; one accent) --------------------------------------
ACCENT = "#257de0"
INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
CRITICAL = "#dc3c3d"
SUBMETER_COLORS = {"Heater / AC": "#257de0", "Other": "#f47230", "Laundry": "#00b894", "Kitchen": "#f2a600"}
SEQUENTIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"

st.set_page_config(page_title="Energy Insights", page_icon="⚡", layout="wide")


def db_url() -> str:
    load_dotenv()
    try:
        url = st.secrets["DATABASE_URL"]
    except Exception:
        url = os.getenv("DATABASE_URL", "")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
    return url


@st.cache_resource
def engine():
    return create_engine(db_url(), pool_pre_ping=True)


@st.cache_data(ttl=3600)
def read(sql: str) -> pd.DataFrame:
    with engine().connect() as conn:
        return pd.read_sql(text(sql), conn)


def style(fig: go.Figure, height: int = 360, y_title: str = "", x_title: str = "") -> go.Figure:
    fig.update_layout(
        height=height, template="plotly_white", font=dict(family=FONT, color=INK, size=13),
        margin=dict(l=10, r=10, t=10, b=10), hovermode="closest", barcornerradius=4,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None, font=dict(color=INK_2)),
        plot_bgcolor="#ffffff", paper_bgcolor="#ffffff",
    )
    fig.update_xaxes(title=x_title, gridcolor=GRID, linecolor=AXIS, tickfont=dict(color=INK_2),
                     title_font=dict(color=INK_2), showgrid=False)
    fig.update_yaxes(title=y_title, gridcolor=GRID, linecolor=AXIS, tickfont=dict(color=INK_2),
                     title_font=dict(color=INK_2), zeroline=False)
    return fig


# ---- Data -----------------------------------------------------------------------------------
try:
    daily_all = read("SELECT * FROM summary_daily ORDER BY day")
except Exception as exc:  # pragma: no cover - shown in the UI
    st.error(f"Could not reach the database. Run the pipeline first (python -m pipeline.run).\n\n{exc}")
    st.stop()

daily_all["day"] = pd.to_datetime(daily_all["day"]).dt.date
for c in ["kwh", "rolling_7day_kwh", "z_score", "coverage_pct"]:
    daily_all[c] = pd.to_numeric(daily_all[c])
hourly_all = read("SELECT * FROM summary_hourly")
hourly_all["day"] = pd.to_datetime(hourly_all["day"]).dt.date
sub_all = read("SELECT * FROM summary_submeter_monthly ORDER BY month_start")
sub_all["month_start"] = pd.to_datetime(sub_all["month_start"]).dt.date
sub_all[sub_all.columns[1:]] = sub_all[sub_all.columns[1:]].apply(pd.to_numeric)
last_run = read("""SELECT run_id, started_at, finished_at, status, rows_read, rows_loaded, rows_rejected,
                          quality_score FROM pipeline_runs WHERE status <> 'running'
                   ORDER BY run_id DESC LIMIT 1""")
checks = read("""SELECT check_name AS "Check", status AS "Status", rows_affected AS "Rows affected",
                        detail AS "Detail" FROM quality_checks
                 WHERE run_id = (SELECT max(run_id) FROM pipeline_runs WHERE status <> 'running')
                 ORDER BY check_order""")
rejected = read("SELECT reason, rows_rejected, first_ts, last_ts FROM summary_rejected")

# ---- Sidebar filter -------------------------------------------------------------------------
lo, hi = daily_all["day"].min(), daily_all["day"].max()
st.sidebar.header("Filters")
picked = st.sidebar.date_input("Date range", value=(lo, hi), min_value=lo, max_value=hi)
start, end = (picked if isinstance(picked, tuple) and len(picked) == 2 else (lo, hi))
st.sidebar.caption(f"Data covers {lo:%d %b %Y} to {hi:%d %b %Y}: one reading per minute, "
                   "one house near Paris (UCI dataset 235).")

daily = daily_all[(daily_all["day"] >= start) & (daily_all["day"] <= end)]
hourly = hourly_all[(hourly_all["day"] >= start) & (hourly_all["day"] <= end)]
month_lo = date(start.year, start.month, 1)
sub = sub_all[(sub_all["month_start"] >= month_lo) & (sub_all["month_start"] <= end)]
if daily.empty:
    st.warning("No data in the selected range.")
    st.stop()

# ---- Header & KPIs --------------------------------------------------------------------------
st.title("⚡ Household Energy Insights")
st.caption(f"{start:%d %b %Y} – {end:%d %b %Y} · {len(daily):,} days · "
           "2M minute-level readings cleaned, quality-checked and analysed in PostgreSQL")

complete = daily[daily["is_complete_day"]]
ph, ph_kw, _ = peak_hour(hourly) if not hourly.empty else (0, 0.0, 0.0)
anom_pct = 100 * daily["is_anomaly"].sum() / max(len(complete), 1)
score = float(last_run["quality_score"].iloc[0]) if not last_run.empty else float("nan")

k = st.columns(5)
k[0].metric("Total energy", f"{daily['kwh'].sum():,.0f} kWh")
k[1].metric("Average day", f"{complete['kwh'].mean():.1f} kWh", help="Complete days only (>= 90% of minutes)")
k[2].metric("Peak hour", f"{ph:02d}:00", help=f"Hour of day with the highest average power: {ph_kw:.2f} kW")
k[3].metric("Anomaly days", f"{anom_pct:.1f}%",
            help=f"{int(daily['is_anomaly'].sum())} complete days with |z| > 3 vs the previous 30 days")
k[4].metric("Data quality score", f"{score:.3f}%", help="% of rows that passed every hard quality rule")

# ---- Trend ----------------------------------------------------------------------------------
st.subheader("Daily usage trend")
fig = go.Figure()
fig.add_scatter(x=daily["day"], y=daily["kwh"], name="Daily kWh", mode="lines",
                line=dict(color="#9dc8f7", width=1), hovertemplate="%{x|%d %b %Y}: %{y:.1f} kWh<extra></extra>")
fig.add_scatter(x=daily["day"], y=daily["rolling_7day_kwh"], name="7-day rolling average", mode="lines",
                line=dict(color=ACCENT, width=2), hovertemplate="7-day avg: %{y:.1f} kWh<extra></extra>")
an = daily[daily["is_anomaly"]]
fig.add_scatter(x=an["day"], y=an["kwh"], name="Anomaly (|z| > 3)", mode="markers",
                marker=dict(color=CRITICAL, size=9, line=dict(color="#ffffff", width=2)),
                customdata=an["z_score"],
                hovertemplate="⚠ %{x|%d %b %Y}: %{y:.1f} kWh (z = %{customdata:.1f})<extra></extra>")
st.plotly_chart(style(fig, 380, "Energy (kWh per day)", "Date"), width="stretch")

# ---- When & where ---------------------------------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("When is power used?")
    hm = hourly.groupby(["day_of_week", "hour"])[["sum_kw", "minutes"]].sum().reset_index()
    hm["avg_kw"] = hm["sum_kw"] / hm["minutes"]
    grid = hm.pivot(index="day_of_week", columns="hour", values="avg_kw").reindex(range(7))
    fig = go.Figure(go.Heatmap(
        z=grid.values, x=[f"{h:02d}" for h in grid.columns], y=DAYS, colorscale=SEQUENTIAL, xgap=2, ygap=2,
        colorbar=dict(title=dict(text="kW", font=dict(color=INK_2)), thickness=12),
        hovertemplate="%{y} %{x}:00 · %{z:.2f} kW average<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(tickangle=0, dtick=3)
    st.plotly_chart(style(fig, 360, "Day of week", "Hour of day"), width="stretch")
    st.caption("Average power (kW) by hour of day and weekday.")

with right:
    st.subheader("Where is power used?")
    parts = {"Heater / AC": "heater_ac_pct", "Other": "other_pct", "Laundry": "laundry_pct",
             "Kitchen": "kitchen_pct"}
    fig = go.Figure()
    for name, col in parts.items():
        fig.add_bar(x=sub["month_start"], y=sub[col], name=name, marker_color=SUBMETER_COLORS[name],
                    marker_line=dict(color="#ffffff", width=1),
                    hovertemplate=f"{name}: " + "%{y:.1f}% · %{x|%b %Y}<extra></extra>")
    fig.update_layout(barmode="stack", bargap=0.15)
    st.plotly_chart(style(fig, 360, "Share of monthly energy (%)", "Month"), width="stretch")
    st.caption("“Other” = whole-house energy not covered by a sub-meter.")

left, right = st.columns(2)
with left:
    st.subheader("Seasons")
    seasons = seasonal_avg(daily)
    fig = go.Figure(go.Bar(x=seasons.index, y=seasons.values, marker_color=ACCENT, width=0.55,
                           text=[f"{v:.1f}" for v in seasons.values], textposition="outside",
                           hovertemplate="%{x}: %{y:.1f} kWh per day<extra></extra>"))
    st.plotly_chart(style(fig, 340, "Average daily energy (kWh)", "Season"), width="stretch")

with right:
    st.subheader("Typical day: weekday vs weekend")
    prof = hourly.assign(day_type=hourly["day_of_week"].map(lambda d: "Weekend" if d >= 5 else "Weekday"))
    prof = prof.groupby(["day_type", "hour"])[["sum_kw", "minutes"]].sum().reset_index()
    prof["avg_kw"] = prof["sum_kw"] / prof["minutes"]
    fig = go.Figure()
    for dt, color in [("Weekday", ACCENT), ("Weekend", "#f47230")]:
        p = prof[prof["day_type"] == dt]
        fig.add_scatter(x=p["hour"], y=p["avg_kw"], name=dt, mode="lines", line=dict(color=color, width=2),
                        hovertemplate=f"{dt} " + "%{x:02d}:00 · %{y:.2f} kW<extra></extra>")
    fig.update_layout(hovermode="x unified")
    st.plotly_chart(style(fig, 340, "Average power (kW)", "Hour of day"), width="stretch")

# ---- Insights -------------------------------------------------------------------------------
st.subheader("Key insights")
with st.container(border=True):
    for line in build_insights(daily, hourly, sub):
        st.markdown(f"- {line}")

# ---- Data quality ---------------------------------------------------------------------------
st.subheader("Data quality (last pipeline run)")
if not last_run.empty:
    r = last_run.iloc[0]
    status = "✅ success" if r["status"] == "success" else "❌ failed"
    st.caption(f"Run #{r['run_id']} · {status} · finished {pd.to_datetime(r['finished_at']):%d %b %Y %H:%M} · "
               f"{int(r['rows_read'] or 0):,} rows read · {int(r['rows_rejected'] or 0):,} rejected")
icons = {"PASS": "✅ PASS", "WARN": "⚠️ WARN", "FAIL": "❌ FAIL"}
c1, c2 = st.columns([3, 2])
with c1:
    st.dataframe(checks.assign(Status=checks["Status"].map(icons)), hide_index=True, width="stretch",
                 height=36 * (len(checks) + 1) + 3)
with c2:
    st.markdown("**Rejected rows by reason**")
    if rejected.empty:
        st.write("No rows rejected.")
    else:
        st.dataframe(rejected.rename(columns={"reason": "Reason", "rows_rejected": "Rows",
                                              "first_ts": "First", "last_ts": "Last"}),
                     hide_index=True, width="stretch")
    st.caption("Hard-rule failures are stored in `rejected_readings` with a reason, never silently dropped. "
               "Rows with missing readings are kept and flagged.")
