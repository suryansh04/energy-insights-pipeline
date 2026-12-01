"""Capture a full-page screenshot of the running dashboard for the README.

Needs: pip install playwright && python -m playwright install chromium
Usage: python scripts/screenshot.py [url] [out.png]
"""
from __future__ import annotations

import sys

from playwright.sync_api import sync_playwright


def capture(url: str, out: str) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=1)
        page.goto(url, wait_until="networkidle")
        page.wait_for_selector("text=Key insights", timeout=90_000)
        page.wait_for_timeout(4000)  # let Plotly finish drawing
        # Streamlit scrolls inside its main container; expand it so the full page is captured.
        page.add_style_tag(content="[data-testid='stAppViewContainer'],[data-testid='stMain']"
                                   "{overflow:visible!important;height:auto!important}"
                                   " .stApp{position:static!important;height:auto!important}")
        page.wait_for_timeout(1500)
        page.screenshot(path=out, full_page=True)
        browser.close()


if __name__ == "__main__":
    capture(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8599",
            sys.argv[2] if len(sys.argv) > 2 else "docs/dashboard.png")
