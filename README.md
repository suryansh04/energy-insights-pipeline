# ⚡ Energy Insights Pipeline

An automated pipeline that cleans and quality-checks **2.07 million minute-level household energy readings**, analyses them in SQL and shows the results on a live dashboard. It re-runs every day.

**Live dashboard:** [energy-insights-pipeline.streamlit.app](https://energy-insights-pipeline-4eprhikrnxr843bvaglnfv.streamlit.app/) · **Data:** [UCI Individual Household Electric Power Consumption](https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption) (Dec 2006 – Nov 2010, one house near Paris)

![Dashboard screenshot](docs/dashboard.png)

## Architecture

```mermaid
flowchart LR
    subgraph GHA["GitHub Actions · daily cron 05:00 UTC"]
        direction LR
        A["Raw file<br/>2,075,259 rows<br/>household_power_consumption.txt"] --> B["Extract + Transform<br/>Polars"]
        B --> C{"Quality checks<br/>pandera + rules"}
        C -- "pass" --> D[("PostgreSQL<br/>readings")]
        C -- "hard-rule failures" --> R[("rejected_readings<br/>+ reason")]
        C -- "report" --> Q["quality_report.md<br/>quality_checks · pipeline_runs"]
        D --> V["8 SQL views<br/>CTEs · window functions"]
        V --> S[("Summary tables<br/>~37k rows")]
    end
    S --> E["Streamlit dashboard<br/>Plotly"]
    Q --> E
```

One command (`python -m pipeline.run`) runs every stage. The dashboard reads only the small summary tables, never the 2M-row table.

## Key insights

These numbers come from the full dataset. The dashboard recomputes them for any date range you pick.

1. **Evenings drive demand.** The busiest hour is 20:00–20:59, averaging **1.90 kW**. That is **74% above** the all-hours average of 1.09 kW. On weekends the evening peak is higher (2.05 kW at 19:00–20:00), and there is a broad midday plateau that weekdays lack.
2. **Winter almost doubles usage.** An average winter day uses **34.0 kWh** against **17.4 kWh** in summer, **95% more**. Spring (26.5) and autumn (27.2) sit in between.
3. **The water heater and AC are the biggest metered load** at **35.5%** of all energy. Laundry takes 7.1% and the kitchen 6.2%. More than half (**51.2%**) is not on any sub-meter: lighting, electronics and electric heating.
4. **Usage is flat year to year.** Average daily use went from **26.8 kWh in 2007** to **25.4 kWh in 2010** (−5.1%). The seasonal swing is far larger than any long-term trend.
5. **22 days (1.6%) are statistical anomalies** (|z| > 3 against the previous 30 days). The low ones cluster in late October, late February and August 2008. In August 2008 the house used about 6 kWh/day for most of the month, which looks like the household was away on holiday.

## Data quality summary

Every run writes [`reports/quality_report.md`](reports/quality_report.md) and stores the results in `quality_checks` and `pipeline_runs`.

| Check | Result |
|---|---|
| Rows read / accepted / rejected | 2,075,259 / 2,075,226 / **33** |
| Quality score (rows passing every hard rule) | **99.998%** |
| Validity: voltage 200–260 V, power ≥ 0, sub-meters ≥ 0 | ✅ no violations |
| Uniqueness: one row per timestamp | ✅ no duplicates |
| Consistency: sub-meters ≤ total energy (+1 Wh rounding tolerance) | ⚠️ 33 rows rejected with reason `submeter_exceeds_total` |
| Completeness: null readings | ✅ 1.25% of rows (25,979), kept and flagged with `has_nulls` |
| Completeness: minute timeline | ✅ no missing timestamps |
| Longest outage (consecutive null minutes) | ⚠️ 7,226 min (~5 days), 17–22 Aug 2010 |
| Freshness: latest timestamp | 2010-11-26 21:02 |

**Rules:**

- A row that breaks a hard rule goes to `rejected_readings` with a `reason`. Nothing is silently dropped.
- Rows with null readings stay and are flagged.
- If any check is FAIL (for example, rejected rows above `MAX_REJECT_PCT`, default 1%), nothing is loaded. The run is then logged as `failed` in `pipeline_runs`, and the GitHub Actions job fails.
- The 1 Wh tolerance is there because the sub-meters record whole Wh while total power has three decimals. 1,050 rows exceed the total by less than 2.4 Wh. Only the 33 rows that exceed it by more than 1 Wh are treated as real inconsistencies.

## SQL analysis

Each view lives in [`sql/views/`](sql/views/) and starts with a comment saying which question it answers and how.

| View | Question | Technique |
|---|---|---|
| `v_daily_usage` | kWh per day, plus coverage | CTE, `GROUP BY`, coverage flag |
| `v_hourly_profile` | avg kW by hour, weekday vs weekend | `CASE`, window `AVG() OVER (PARTITION BY)` |
| `v_monthly_trend` | kWh per month and month-over-month % | `LAG()` |
| `v_seasonal_usage` | avg daily kWh by season | CTE on a view, window over all rows |
| `v_submeter_share` | % kitchen / laundry / heater-AC / other per month | conditional aggregation |
| `v_peak_hours` | top 3 hours per month | `RANK() OVER (PARTITION BY month)` |
| `v_rolling_7day` | 7-day rolling average | `ROWS BETWEEN 6 PRECEDING AND CURRENT ROW` |
| `v_anomalies` | days more than 3σ from the 30-day rolling mean | rolling `AVG`/`STDDEV_SAMP`, z-score |

[`sql/summary_tables.sql`](sql/summary_tables.sql) turns the views into small `summary_*` tables after each load, so the dashboard queries about 37k rows instead of 2M.

## Run it locally

Prerequisites: Python 3.12 and Docker.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

docker compose up -d                 # Postgres 16 on localhost:5433
python scripts/download_data.py      # ~133 MB into data/ (gitignored)
python -m pipeline.run               # full pipeline: ~30 s on 2M rows
streamlit run dashboard/app.py       # http://localhost:8501
pytest                               # 32 tests (DB tests use energy_test)
```

The load is idempotent. A second `python -m pipeline.run` inserts 0 rows because it uses `ON CONFLICT DO NOTHING`. `--full-refresh` truncates the tables and reloads them inside one transaction.

## Deployment

1. **Supabase.** Create a project and copy the **Session pooler** connection string. GitHub runners are IPv4-only, and the direct connection is IPv6. The full dataset uses about 300 MB, which fits the free tier.
2. **GitHub.** Add the repository secret `DATABASE_URL`, then run the `pipeline` workflow once by hand. After that it runs daily at 05:00 UTC.
3. **Streamlit Community Cloud.** Deploy `dashboard/app.py` and add `DATABASE_URL` under *App settings → Secrets*:
   ```toml
   DATABASE_URL = "postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres"
   ```

## Project structure

```
pipeline/   extract.py · transform.py · quality.py · load.py · run.py · db.py · config.py
sql/        schema.sql · summary_tables.sql · views/01-08_*.sql
dashboard/  app.py · insights.py
scripts/    download_data.py · screenshot.py
tests/      test_transform.py · test_quality.py · test_load.py · test_sql_views.py · test_insights.py
reports/    quality_report.md (rewritten on every run)
.github/workflows/pipeline.yml
```

## Tech stack

| Layer | Tool |
|---|---|
| Language | Python 3.12 |
| ETL | Polars (2M rows read and transformed in under 1 s) |
| Database | PostgreSQL 16: Docker locally, Supabase live |
| DB access | SQLAlchemy 2 + psycopg 3 (`COPY` in 100k-row batches) |
| Data quality | pandera (polars) schema + rule-based quarantine |
| Analysis | SQL: CTEs, window functions, `LAG`, `RANK`, rolling frames |
| Dashboard | Streamlit + Plotly on Streamlit Community Cloud |
| Scheduling | GitHub Actions cron (daily) |
| Tests | pytest (unit + Postgres integration) |
| Config | `.env` + python-dotenv; secrets never committed |
