"""Download the UCI Individual Household Electric Power Consumption dataset (id 235)."""
from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

import requests
from dotenv import load_dotenv

URL = "https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip"
FILE_NAME = "household_power_consumption.txt"


def download(dest: Path) -> Path:
    """Download and unzip the raw file into dest's folder. Skips if it already exists."""
    if dest.exists():
        print(f"Already present: {dest}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {URL} ...")
    resp = requests.get(URL, timeout=300)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        member = next(n for n in zf.namelist() if n.endswith(FILE_NAME))
        dest.write_bytes(zf.read(member))
    print(f"Saved {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
    return dest


def main() -> int:
    load_dotenv()
    download(Path(os.getenv("RAW_DATA_PATH", f"data/{FILE_NAME}")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
