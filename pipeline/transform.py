"""Transform: type columns, merge timestamp, derive analysis columns."""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

READING_MAP = {
    "Global_active_power": "global_active_power",
    "Global_reactive_power": "global_reactive_power",
    "Voltage": "voltage",
    "Global_intensity": "global_intensity",
    "Sub_metering_1": "sub_metering_1",
    "Sub_metering_2": "sub_metering_2",
    "Sub_metering_3": "sub_metering_3",
}
READING_COLS = list(READING_MAP.values())


@dataclass(frozen=True)
class TransformStats:
    raw_rows: int
    clean_rows: int
    dropped_rows: int


def season_expr(month: pl.Expr) -> pl.Expr:
    """Meteorological seasons (northern hemisphere; the house is in France)."""
    return (
        pl.when(month.is_in([12, 1, 2])).then(pl.lit("Winter"))
        .when(month.is_in([3, 4, 5])).then(pl.lit("Spring"))
        .when(month.is_in([6, 7, 8])).then(pl.lit("Summer"))
        .otherwise(pl.lit("Autumn"))
    )


def add_timestamp(df: pl.DataFrame) -> pl.DataFrame:
    """Merge Date (dd/mm/yyyy) and Time (hh:mm:ss) into one naive timestamp."""
    ts = pl.concat_str([pl.col("Date"), pl.col("Time")], separator=" ").str.strptime(
        pl.Datetime("us"), "%d/%m/%Y %H:%M:%S", strict=False
    )
    return df.with_columns(ts.alias("ts")).drop("Date", "Time")


def cast_readings(df: pl.DataFrame) -> pl.DataFrame:
    """Rename to snake_case and cast every reading column to Float64."""
    return df.rename(READING_MAP).with_columns(
        [pl.col(c).cast(pl.Float64, strict=False) for c in READING_COLS]
    )


def add_derived(df: pl.DataFrame) -> pl.DataFrame:
    """Add sub_metering_other, calendar parts, weekend flag, season and null flag."""
    other = (
        pl.col("global_active_power") * 1000 / 60
        - (pl.col("sub_metering_1") + pl.col("sub_metering_2") + pl.col("sub_metering_3"))
    )
    month = pl.col("ts").dt.month()
    return df.with_columns(
        other.alias("sub_metering_other"),
        pl.col("ts").dt.hour().cast(pl.Int16).alias("hour"),
        (pl.col("ts").dt.weekday() - 1).cast(pl.Int16).alias("day_of_week"),  # 0=Mon..6=Sun
        month.cast(pl.Int16).alias("month"),
        pl.col("ts").dt.year().cast(pl.Int16).alias("year"),
        (pl.col("ts").dt.weekday() >= 6).alias("is_weekend"),
        season_expr(month).alias("season"),
        pl.any_horizontal([pl.col(c).is_null() for c in READING_COLS]).alias("has_nulls"),
    )


def transform(raw: pl.DataFrame) -> tuple[pl.DataFrame, TransformStats]:
    """Full transform. Only rows whose timestamp cannot be parsed are dropped;
    rows with null readings are kept and flagged (has_nulls)."""
    df = add_derived(cast_readings(add_timestamp(raw)))
    clean = df.filter(pl.col("ts").is_not_null())
    stats = TransformStats(raw.height, clean.height, raw.height - clean.height)
    cols = ["ts", *READING_COLS, "sub_metering_other", "hour", "day_of_week",
            "month", "year", "is_weekend", "season", "has_nulls"]
    return clean.select(cols), stats
