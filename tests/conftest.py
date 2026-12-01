from __future__ import annotations

import polars as pl
import pytest

SAMPLE_TXT = """Date;Time;Global_active_power;Global_reactive_power;Voltage;Global_intensity;Sub_metering_1;Sub_metering_2;Sub_metering_3
16/12/2006;17:24:00;4.216;0.418;234.840;18.400;0.000;1.000;17.000
16/12/2006;17:25:00;5.360;0.436;233.630;23.000;0.000;1.000;16.000
16/12/2006;17:26:00;?;?;?;?;?;?;
"""


@pytest.fixture
def sample_file(tmp_path):
    p = tmp_path / "sample.txt"
    p.write_text(SAMPLE_TXT)
    return p


def make_clean(rows: list[dict]) -> pl.DataFrame:
    """Build a transformed-shape frame from minimal dicts (ts + readings)."""
    from pipeline.transform import READING_COLS, add_derived

    df = pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us")))
    for c in READING_COLS:
        if c not in df.columns:
            df = df.with_columns(pl.lit(0.0).alias(c))
        df = df.with_columns(pl.col(c).cast(pl.Float64))
    return add_derived(df)
