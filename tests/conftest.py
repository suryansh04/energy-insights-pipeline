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


def _test_db_url() -> str:
    from pipeline.config import get_settings  # noqa: F401  (loads .env)
    import os

    return os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://energy:energy@localhost:5433/energy_test")


@pytest.fixture(scope="session")
def test_engine():
    """Fresh test database (created if missing). Skips DB tests if Postgres is unreachable."""
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from pipeline.db import get_engine, normalise_url

    url = make_url(normalise_url(_test_db_url()))
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            exists = conn.exec_driver_sql(
                "SELECT 1 FROM pg_database WHERE datname = %s", (url.database,)).scalar()
            if not exists:
                conn.exec_driver_sql(f'CREATE DATABASE "{url.database}"')
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"test database unavailable: {exc}")
    finally:
        admin.dispose()
    engine = get_engine(url.render_as_string(hide_password=False))
    yield engine
    engine.dispose()


@pytest.fixture
def clean_db(test_engine):
    """Drop everything so each DB test starts from an empty schema."""
    with test_engine.begin() as conn:
        conn.exec_driver_sql("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    return test_engine


def make_clean(rows: list[dict]) -> pl.DataFrame:
    """Build a transformed-shape frame from minimal dicts (ts + readings)."""
    from pipeline.transform import READING_COLS, add_derived

    df = pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us")))
    for c in READING_COLS:
        if c not in df.columns:
            df = df.with_columns(pl.lit(0.0).alias(c))
        df = df.with_columns(pl.col(c).cast(pl.Float64))
    return add_derived(df)
