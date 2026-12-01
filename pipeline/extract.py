"""Extract: read the raw semicolon-separated UCI file with Polars."""
from __future__ import annotations

from pathlib import Path

import polars as pl

RAW_COLUMNS = [
    "Date", "Time", "Global_active_power", "Global_reactive_power", "Voltage",
    "Global_intensity", "Sub_metering_1", "Sub_metering_2", "Sub_metering_3",
]


def read_raw(path: Path | str) -> pl.DataFrame:
    """Read the raw file as strings, treating '?' (and empty) as null."""
    return pl.read_csv(
        path,
        separator=";",
        null_values=["?", ""],
        infer_schema=False,  # everything as Utf8; transform does the typing
        columns=RAW_COLUMNS,
    )
