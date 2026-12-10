"""Capture the 4 README screenshots from the running app (rerun on 15 Dec with the real results).

  # real results (data/results/), app started here on a free port -> docs/screenshots/*.png
  .venv/bin/python scripts/screenshots.py

  # against the deployed app instead
  .venv/bin/python scripts/screenshots.py --url https://<app>.streamlit.app

  # dry run on the SYNTHETIC fake cohort (never written to docs/: output goes to a temp folder)
  .venv/bin/python scripts/screenshots.py --synthetic

Needs: pip install -r requirements-dev.txt && python -m playwright install chromium
"""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SHOTS = (  # (file name, url path of the st.navigation page); FABLE R8: hero, checker, exhibit, graveyard
    ("01_lie_detector", ""),
    ("02_check_backtest", "check"),
    ("03_trade_explorer", "trades"),
    ("04_graveyard", "universe"),
)
ALL_PAGES = SHOTS + (("05_survivorship", "survivorship"), ("06_wallet", "wallet"), ("07_method", "method"))


def _prepare(page, name: str, full_page: bool) -> None:
    """Per-shot set-up: the checker with the exhibit row selected; the trade explorer at its exhibit."""
    if full_page:
        return
    if name == "02_check_backtest":
        page.get_by_text("Demo: 10 pools", exact=False).first.scroll_into_view_if_needed()
        page.mouse.move(700, 500)
        page.mouse.wheel(0, 300)
        page.wait_for_timeout(800)
        grid = page.locator('[data-testid="stDataFrame"]').first  # the demo table (the legend's is inside an expander)
        box = grid.bounding_box()
        x, y = box["x"] + 16, box["y"] + 35 + 15  # row 1's selection box (header ~35 px, row ~31 px)
        page.mouse.move(x, y)
        page.wait_for_timeout(300)
        page.mouse.click(x, y)
        page.wait_for_timeout(1_500)
        page.get_by_text("Demo: 10 pools", exact=False).first.scroll_into_view_if_needed()
        page.wait_for_timeout(500)
    elif name == "03_trade_explorer":
        head = page.get_by_text("Exhibit: an impossible trade", exact=False).first
        head.evaluate("e => e.scrollIntoView({block: 'start'})")  # the page, not the blotter grid, scrolls
        page.evaluate("""() => { const m = document.querySelector('[data-testid="stMain"]');
                                 if (m) m.scrollBy(0, -70); }""")
        page.wait_for_timeout(800)
READY_TEXT = "Data by CoinGecko API"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_app(port: int, data_dir: Path | None) -> subprocess.Popen:
    env = {**os.environ}
    if data_dir is not None:
        env["GRAVEYARD_DATA_DIR"] = str(data_dir)
        env["COINGECKO_API_KEY"] = ""  # synthetic dry run: no live calls
    proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "streamlit_app.py"),
                             "--server.port", str(port), "--server.headless", "true",
                             "--browser.gatherUsageStats", "false"],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            if urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1).read() == b"ok":
                return proc
        except OSError:
            time.sleep(0.5)
    proc.kill()
    raise RuntimeError("streamlit did not start")


def capture(base_url: str, out: Path, width: int = 1440, height: int = 1000, shots=SHOTS,
            full_page: bool = False) -> list[Path]:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    files = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=2)
        for name, path in shots:
            page.set_viewport_size({"width": width, "height": height})
            page.goto(f"{base_url.rstrip('/')}/{path}", wait_until="networkidle")
            page.get_by_text(READY_TEXT, exact=False).first.wait_for(timeout=60_000)
            page.wait_for_timeout(2_500)  # let vega-lite charts finish drawing
            hero = next((fr for fr in page.frames if fr.locator("#next").count()), None)
            if hero is not None:  # page 1: show the hero in its final state (virtual clock, frame by frame)
                hero.evaluate("heroVirtual(); heroPlay(); heroStep(1.5); heroPlay();")
                for _ in range(12 * 30):
                    hero.evaluate("heroStep(1/30)")
                page.wait_for_timeout(300)
            _prepare(page, name, full_page)
            if full_page:  # Streamlit scrolls inside its main container: grow the viewport to the content height
                h = page.evaluate("""() => Math.max(...[...document.querySelectorAll(
                    '[data-testid="stMain"], [data-testid="stAppViewContainer"], section.main, body')]
                    .map(e => e.scrollHeight))""")
                page.set_viewport_size({"width": width, "height": int(min(max(h, height), 12000))})
                page.wait_for_timeout(1_500)
            f = out / f"{name}.png"
            page.screenshot(path=str(f))
            files.append(f)
            print(f"saved {f}")
        browser.close()
    return files


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="capture an already running/deployed app instead of starting one")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--synthetic", action="store_true", help="dry run on the fake cohort (output to a temp dir)")
    ap.add_argument("--all-pages", action="store_true", help="every page, full height (design review)")
    args = ap.parse_args()

    data_dir = None
    if args.synthetic:
        from tests.fixtures.fake_pipeline import run_fake_pipeline
        data_dir = Path(tempfile.mkdtemp(prefix="lie_detector_synthetic_"))
        run_fake_pipeline(data_dir, n_boot=50, n_alive=36, n_dead=44, n_tiny=2)
        out = args.out or data_dir / "screenshots"
        if (ROOT / "docs") in out.resolve().parents:
            sys.exit("refusing to write SYNTHETIC screenshots into docs/")
    else:
        out = args.out or ROOT / "docs" / "screenshots"

    proc = None
    try:
        if args.url:
            base = args.url
        else:
            port = _free_port()
            proc = _start_app(port, data_dir)
            base = f"http://127.0.0.1:{port}"
        if args.all_pages:
            capture(base, out, shots=ALL_PAGES, full_page=True)
        else:
            capture(base, out)
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
