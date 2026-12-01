"""Central settings read from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    database_url: str
    raw_data_path: Path
    max_reject_pct: float
    report_path: Path


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", "postgresql+psycopg://energy:energy@localhost:5433/energy"),
        raw_data_path=ROOT / os.getenv("RAW_DATA_PATH", "data/household_power_consumption.txt"),
        max_reject_pct=float(os.getenv("MAX_REJECT_PCT", "1.0")),
        report_path=ROOT / "reports" / "quality_report.md",
    )
