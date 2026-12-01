"""Data quality: pandera schema, hard-rule rejection and the markdown quality report.

Hard rules (row is moved to rejected_readings with a reason):
  invalid_voltage, negative_power, negative_submeter, submeter_exceeds_total,
  duplicate_timestamp.
Soft checks (reported, rows kept): null completeness, minute-timeline gaps, freshness.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandera.polars as pa
import polars as pl

from pipeline.transform import READING_COLS, TransformStats

VOLTAGE_MIN, VOLTAGE_MAX = 200.0, 260.0
SUBMETER_TOLERANCE_WH = 1.0  # sub-meters are whole Wh; total is kW to 3 dp -> rounding slack
MAX_NULL_PCT = 5.0

SUBMETERS = ["sub_metering_1", "sub_metering_2", "sub_metering_3"]
POWER_COLS = ["global_active_power", "global_reactive_power", "global_intensity"]

# Each rule is an expression that is True when the row VIOLATES it (nulls never violate).
HARD_RULES: dict[str, pl.Expr] = {
    "invalid_voltage": ~pl.col("voltage").is_between(VOLTAGE_MIN, VOLTAGE_MAX),
    "negative_power": pl.any_horizontal([pl.col(c) < 0 for c in POWER_COLS]),
    "negative_submeter": pl.any_horizontal([pl.col(c) < 0 for c in SUBMETERS]),
    "submeter_exceeds_total": pl.col("sub_metering_other") < -SUBMETER_TOLERANCE_WH,
}
RULE_LABELS = {
    "invalid_voltage": f"Validity: voltage within {VOLTAGE_MIN:.0f}-{VOLTAGE_MAX:.0f} V",
    "negative_power": "Validity: power and intensity >= 0",
    "negative_submeter": "Validity: sub-meter values >= 0",
    "submeter_exceeds_total": f"Consistency: sub-meters <= total energy (+{SUBMETER_TOLERANCE_WH:g} Wh)",
    "duplicate_timestamp": "Uniqueness: one reading per timestamp",
}


class ReadingSchema(pa.DataFrameModel):
    """Contract for rows accepted into the readings table."""

    ts: datetime = pa.Field(unique=True, nullable=False)
    global_active_power: float = pa.Field(ge=0, nullable=True)
    global_reactive_power: float = pa.Field(ge=0, nullable=True)
    voltage: float = pa.Field(ge=VOLTAGE_MIN, le=VOLTAGE_MAX, nullable=True)
    global_intensity: float = pa.Field(ge=0, nullable=True)
    sub_metering_1: float = pa.Field(ge=0, nullable=True)
    sub_metering_2: float = pa.Field(ge=0, nullable=True)
    sub_metering_3: float = pa.Field(ge=0, nullable=True)
    sub_metering_other: float = pa.Field(ge=-SUBMETER_TOLERANCE_WH, nullable=True)
    hour: pl.Int16 = pa.Field(ge=0, le=23)
    day_of_week: pl.Int16 = pa.Field(ge=0, le=6)
    month: pl.Int16 = pa.Field(ge=1, le=12)
    year: pl.Int16
    is_weekend: bool
    season: str = pa.Field(isin=["Winter", "Spring", "Summer", "Autumn"])
    has_nulls: bool

    class Config:
        strict = True


@dataclass(frozen=True)
class CheckResult:
    check: str
    status: str  # PASS | WARN | FAIL
    failed_rows: int
    detail: str


@dataclass
class QualityResult:
    accepted: pl.DataFrame
    rejected: pl.DataFrame
    checks: list[CheckResult] = field(default_factory=list)
    stats: TransformStats | None = None
    null_pct: dict[str, float] = field(default_factory=dict)
    missing_minutes: int = 0
    gap_count: int = 0
    longest_gap: tuple[datetime, datetime, int] | None = None
    longest_outage: tuple[datetime, datetime, int] | None = None
    latest_ts: datetime | None = None
    passed: bool = True

    @property
    def score(self) -> float:
        """% of rows that passed all hard rules."""
        total = self.accepted.height + self.rejected.height
        return 100.0 * self.accepted.height / total if total else 100.0


def split_rejected(df: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Return (accepted, rejected). Rejected rows carry a 'reason' listing every rule broken."""
    flagged = df.sort("ts", maintain_order=True).with_columns(
        [expr.fill_null(False).alias(f"_r_{name}") for name, expr in HARD_RULES.items()]
        + [pl.col("ts").is_first_distinct().not_().alias("_r_duplicate_timestamp")]
    )
    rule_cols = [c for c in flagged.columns if c.startswith("_r_")]
    reason = pl.concat_str(
        [pl.when(pl.col(c)).then(pl.lit(c[3:])) for c in rule_cols], separator="; ", ignore_nulls=True
    )
    flagged = flagged.with_columns(reason.alias("reason"))
    bad = pl.any_horizontal(rule_cols)
    accepted = flagged.filter(~bad).drop(*rule_cols, "reason")
    rejected = flagged.filter(bad).drop(rule_cols)
    return accepted, rejected


def timeline_gaps(ts: pl.Series) -> tuple[int, int, tuple[datetime, datetime, int] | None]:
    """Missing minutes in the 1-minute timeline: (missing_minutes, gap_count, longest_gap).
    longest_gap = (last reading before gap, first reading after gap, minutes missing)."""
    s = ts.unique().sort()
    if s.len() < 2:
        return 0, 0, None
    gaps = pl.DataFrame({"prev": s[:-1], "next": s[1:]}).with_columns(
        ((pl.col("next") - pl.col("prev")).dt.total_minutes() - 1).alias("missing")
    ).filter(pl.col("missing") > 0)
    if gaps.is_empty():
        return 0, 0, None
    top = gaps.sort("missing", descending=True).row(0, named=True)
    return int(gaps["missing"].sum()), gaps.height, (top["prev"], top["next"], int(top["missing"]))


def longest_null_run(df: pl.DataFrame) -> tuple[datetime, datetime, int] | None:
    """Longest run of consecutive minutes whose readings are null (a meter outage).
    Returns (first null minute, last null minute, length in minutes)."""
    runs = (
        df.sort("ts").select("ts", "has_nulls")
        .with_columns(pl.col("has_nulls").rle_id().alias("run"))
        .filter(pl.col("has_nulls"))
        .group_by("run").agg(pl.col("ts").min().alias("start"), pl.col("ts").max().alias("end"),
                             pl.len().alias("minutes"))
    )
    if runs.is_empty():
        return None
    top = runs.sort("minutes", descending=True).row(0, named=True)
    return top["start"], top["end"], int(top["minutes"])


def schema_check(accepted: pl.DataFrame) -> CheckResult:
    """Validate accepted rows against the pandera contract."""
    name = "Schema: pandera contract on accepted rows"
    try:
        ReadingSchema.validate(accepted, lazy=True)
        return CheckResult(name, "PASS", 0, "types, ranges and uniqueness hold")
    except (pa.errors.SchemaErrors, pa.errors.SchemaError) as exc:
        return CheckResult(name, "FAIL", 0, str(exc).replace("\n", " ")[:300])


def hard_rule_checks(rejected: pl.DataFrame) -> list[CheckResult]:
    """PASS if a rule had no violations, WARN if violating rows were quarantined."""
    out = []
    for rule, label in RULE_LABELS.items():
        n = rejected.filter(pl.col("reason").str.contains(rule)).height
        detail = "no violations" if n == 0 else f"{n:,} rows moved to rejected_readings"
        out.append(CheckResult(label, "PASS" if n == 0 else "WARN", n, detail))
    return out


def run_checks(df: pl.DataFrame, stats: TransformStats | None = None,
               max_reject_pct: float = 1.0) -> QualityResult:
    """Apply hard rules, schema and soft checks; return everything the report and loader need."""
    accepted, rejected = split_rejected(df)
    res = QualityResult(accepted=accepted, rejected=rejected, stats=stats)
    total = max(df.height, 1)
    res.checks.extend(hard_rule_checks(rejected))

    res.null_pct = {c: 100.0 * df[c].null_count() / total for c in READING_COLS}
    worst = max(res.null_pct.values(), default=0.0)
    res.checks.append(CheckResult(
        f"Completeness: null readings <= {MAX_NULL_PCT:g}% per column",
        "PASS" if worst <= MAX_NULL_PCT else "FAIL", int(df["has_nulls"].sum()),
        f"worst column {worst:.2f}% null; rows kept and flagged (has_nulls)"))

    res.missing_minutes, res.gap_count, res.longest_gap = timeline_gaps(df["ts"])
    gap_detail = "no gaps" if not res.longest_gap else (
        f"{res.gap_count:,} gaps; longest {res.longest_gap[2]:,} min after "
        f"{res.longest_gap[0]:%Y-%m-%d %H:%M}")
    res.checks.append(CheckResult("Completeness: continuous minute timeline",
                                  "PASS" if res.missing_minutes == 0 else "WARN",
                                  res.missing_minutes, gap_detail))

    res.longest_outage = longest_null_run(df)
    outage = res.longest_outage
    res.checks.append(CheckResult(
        "Completeness: longest run of null-reading minutes", "PASS" if not outage else "WARN",
        outage[2] if outage else 0,
        "none" if not outage else f"{outage[2]:,} min (~{outage[2] / 1440:.1f} days) from "
        f"{outage[0]:%Y-%m-%d %H:%M} to {outage[1]:%Y-%m-%d %H:%M}"))

    res.latest_ts = df["ts"].max()
    res.checks.append(CheckResult(
        "Freshness: latest timestamp loaded", "PASS" if res.latest_ts else "FAIL", 0,
        f"{res.latest_ts:%Y-%m-%d %H:%M}" if res.latest_ts else "no data"))

    res.checks.append(schema_check(accepted))

    reject_pct = 100.0 * rejected.height / total
    res.checks.append(CheckResult(
        f"Threshold: rejected rows <= {max_reject_pct:g}%",
        "PASS" if reject_pct <= max_reject_pct else "FAIL", rejected.height,
        f"{reject_pct:.4f}% rejected"))
    res.passed = all(c.status != "FAIL" for c in res.checks)
    return res


ICON = {"PASS": "✅ PASS", "WARN": "⚠️ WARN", "FAIL": "❌ FAIL"}


def _counts_table(res: QualityResult) -> list[str]:
    s = res.stats
    rows = ["| Stage | Rows |", "|---|---:|"]
    if s:
        rows += [f"| Raw rows read | {s.raw_rows:,} |",
                 f"| Dropped (unparseable timestamp) | {s.dropped_rows:,} |",
                 f"| Clean rows after transform | {s.clean_rows:,} |"]
    rows += [f"| Accepted into `readings` | {res.accepted.height:,} |",
             f"| Rejected into `rejected_readings` | {res.rejected.height:,} |",
             f"| Accepted rows flagged with nulls | {int(res.accepted['has_nulls'].sum()):,} |"]
    return rows


def render_report(res: QualityResult, run_id: int | None = None,
                  generated_at: datetime | None = None) -> str:
    """Readable markdown report: summary, pass/fail table, completeness and rejections."""
    generated_at = generated_at or datetime.now()
    run = f" · Pipeline run #{run_id}" if run_id else ""
    lines = [
        "# Data Quality Report", "",
        f"Generated: {generated_at:%Y-%m-%d %H:%M:%S}{run}", "",
        f"**Overall: {'✅ PASSED' if res.passed else '❌ FAILED'}** · "
        f"Quality score **{res.score:.3f}%** (rows that passed every hard rule)", "",
        "## Row counts", "", *_counts_table(res), "",
        "## Checks", "", "| Check | Status | Rows affected | Detail |", "|---|---|---:|---|",
    ]
    lines += [f"| {c.check} | {ICON[c.status]} | {c.failed_rows:,} | {c.detail} |" for c in res.checks]
    lines += ["", "## Completeness: null % per column", "", "| Column | Null % |", "|---|---:|"]
    lines += [f"| {c} | {p:.3f}% |" for c, p in res.null_pct.items()]
    lines += ["", "## Timeline gaps", ""]
    if res.longest_gap:
        a, b, m = res.longest_gap
        lines += [f"- Missing minutes: **{res.missing_minutes:,}** across **{res.gap_count:,}** gaps",
                  f"- Longest gap: **{m:,} minutes** (~{m / 1440:.1f} days), "
                  f"from {a:%Y-%m-%d %H:%M} to {b:%Y-%m-%d %H:%M}"]
    else:
        lines.append("- No missing timestamps: every minute in the range has a row.")
    if res.longest_outage:
        a, b, m = res.longest_outage
        lines.append(f"- Longest run of null readings (meter outage): **{m:,} minutes** "
                     f"(~{m / 1440:.1f} days), from {a:%Y-%m-%d %H:%M} to {b:%Y-%m-%d %H:%M}")
    lines += ["", f"Latest timestamp loaded (freshness): **{res.latest_ts}**", "",
              "## Rejected rows by reason", ""]
    if res.rejected.is_empty():
        lines.append("No rows rejected.")
    else:
        by_reason = res.rejected.group_by("reason").len().sort("len", descending=True)
        lines += ["| Reason | Rows |", "|---|---:|"]
        lines += [f"| {r} | {n:,} |" for r, n in by_reason.iter_rows()]
    lines += ["", "## Rules", "",
              "- **Hard rules** move a row to `rejected_readings` with a `reason`; nothing is silently dropped.",
              "- **Null readings** are kept in `readings` and flagged with `has_nulls = true`.",
              "- **Missing minutes** are reported, not imputed.",
              "- The run is marked **failed** if any check is FAIL (e.g. rejected rows above the threshold).", ""]
    return "\n".join(lines)


def write_report(res: QualityResult, path: Path, run_id: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(res, run_id), encoding="utf-8")
    return path
