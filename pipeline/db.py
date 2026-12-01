"""Database helpers: engine creation and running .sql files."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, text

from pipeline.config import ROOT

SQL_DIR = ROOT / "sql"


def normalise_url(url: str) -> str:
    """Accept postgres:// or postgresql:// URLs (e.g. from Supabase) and force the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def get_engine(url: str) -> Engine:
    return create_engine(normalise_url(url), pool_pre_ping=True)


def run_sql_file(engine: Engine, path: Path) -> None:
    """Execute a .sql file (may contain several statements) in one transaction."""
    sql = path.read_text(encoding="utf-8")
    with engine.begin() as conn:
        # Raw psycopg execute with no params: '%' in SQL/comments is not treated as a placeholder.
        with conn.connection.driver_connection.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = 0")  # summary rebuilds scan 2M rows
            cur.execute("SET LOCAL work_mem = '64MB'")      # keep sorts/hashes in memory on small hosts
            cur.execute(sql)


def apply_schema(engine: Engine) -> None:
    run_sql_file(engine, SQL_DIR / "schema.sql")


def scalar(engine: Engine, sql: str, **params: object) -> object:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()
