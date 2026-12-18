"""Dashboard screenshots for the README (docs/images/), taken with headless Chrome.

Starts its own API on a spare port serving the committed results and the built dashboard
(`make ui-build` first), so the images show exactly what `make demo` shows. No new dependency:
Chrome's own --screenshot flag does the capture. Set CHROME to the browser binary if it is not
found.

    uv run python scripts/screenshots.py
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
)
# (file, query string, theme, width, height)
VIEWS = (
    ("dashboard-overview.png", "site=phoenix&carbon=0&share=0.3", "dark", 1440, 2350),
    ("dashboard-full.png", "site=the_dalles&carbon=0&share=0.3", "light", 1440, 4100),
)


def chrome() -> str:
    for c in (os.environ.get("CHROME"), *CANDIDATES):
        if c and (Path(c).exists() or shutil.which(c)):
            return c
    sys.exit("Chrome not found: set CHROME to the browser binary")


def wait(url: str, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            urllib.request.urlopen(url, timeout=1)
            return
        except OSError:
            time.sleep(0.3)
    sys.exit(f"API did not start: {url}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "images")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args(argv)
    if not (REPO / "ui" / "dist" / "index.html").exists():
        sys.exit("ui/dist is missing: run `make ui-build` first")
    args.out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HEATSHIFT_UI_DIR": str(REPO / "ui" / "dist")}
    api = subprocess.Popen(
        [sys.executable, "-m", "heatshift.api", "--port", str(args.port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{args.port}"
    try:
        wait(f"{base}/api/health")
        browser = chrome()
        with tempfile.TemporaryDirectory() as profile:
            for name, query, theme, width, height in VIEWS:
                flags = ["--force-dark-mode", "--blink-settings=preferredColorScheme=0"]
                cmd = [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--hide-scrollbars",
                    "--no-first-run",
                    f"--user-data-dir={profile}",
                    f"--window-size={width},{height}",
                    "--virtual-time-budget=10000",
                    f"--screenshot={args.out / name}",
                    *(flags if theme == "dark" else []),
                    f"{base}/?{query}",
                ]
                subprocess.run(cmd, check=True, capture_output=True)
                print(f"wrote {args.out / name}")
    finally:
        api.terminate()
        api.wait(timeout=10)


if __name__ == "__main__":
    main()
