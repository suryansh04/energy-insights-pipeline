from datetime import datetime

import pytest

from pipeline.extract import read_raw
from pipeline.transform import transform


def test_question_mark_becomes_null(sample_file):
    raw = read_raw(sample_file)
    assert raw.height == 3
    assert raw["Global_active_power"][2] is None
    assert raw["Sub_metering_3"][2] is None


def test_timestamp_merge(sample_file):
    df, _ = transform(read_raw(sample_file))
    assert df["ts"][0] == datetime(2006, 12, 16, 17, 24)
    assert df["ts"][1] == datetime(2006, 12, 16, 17, 25)


def test_derived_columns(sample_file):
    df, stats = transform(read_raw(sample_file))
    row = df.row(0, named=True)
    # 4.216 kW * 1000 / 60 = 70.2667 Wh, minus (0 + 1 + 17)
    assert row["sub_metering_other"] == pytest.approx(4.216 * 1000 / 60 - 18)
    assert row["hour"] == 17
    assert row["day_of_week"] == 5  # 16 Dec 2006 was a Saturday (0=Mon)
    assert row["is_weekend"] is True
    assert row["month"] == 12 and row["year"] == 2006
    assert row["season"] == "Winter"
    assert row["has_nulls"] is False


def test_null_rows_kept_and_flagged(sample_file):
    df, stats = transform(read_raw(sample_file))
    assert stats.raw_rows == 3 and stats.clean_rows == 3 and stats.dropped_rows == 0
    assert df["has_nulls"][2] is True
    assert df["sub_metering_other"][2] is None


def test_unparseable_timestamp_dropped(tmp_path):
    p = tmp_path / "bad.txt"
    p.write_text(
        "Date;Time;Global_active_power;Global_reactive_power;Voltage;Global_intensity;"
        "Sub_metering_1;Sub_metering_2;Sub_metering_3\n"
        "99/99/2006;17:24:00;1;0;240;4;0;0;0\n16/12/2006;17:24:00;1;0;240;4;0;0;0\n"
    )
    df, stats = transform(read_raw(p))
    assert stats.dropped_rows == 1 and df.height == 1
