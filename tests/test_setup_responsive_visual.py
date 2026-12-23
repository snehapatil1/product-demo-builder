"""Browser regression for Setup's responsive heading and toolbar."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("setup-visual-data")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env.update(DATA_DIR=str(data), STREAMLIT_BROWSER_GATHER_USAGE_STATS="false")
    process = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
                                "--server.headless=true", f"--server.port={port}"],
                               cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1)
                break
            except OSError:
                time.sleep(.2)
        else:
            pytest.fail("Streamlit server did not start")
        yield f"http://127.0.0.1:{port}/Setup"
    finally:
        process.terminate()
        process.wait(timeout=15)


@pytest.mark.parametrize("width", [1440, 1366, 900])
def test_heading_and_controls_fit(server, width):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, channel=os.environ.get("SETUP_BROWSER_CHANNEL", "chrome"))
        page = browser.new_page(viewport={"width": width, "height": 768})
        page.goto(server, wait_until="domcontentloaded")
        page.locator(".demopro-header h1").wait_for(timeout=30000)
        page.get_by_role("button", name="Add step", exact=True).click()
        page.get_by_role("button", name="Delete step", exact=True).wait_for()
        page.wait_for_timeout(500)
        screenshot_dir = os.environ.get("SETUP_SCREENSHOT_DIR")
        if screenshot_dir:
            Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(screenshot_dir) / f"setup_{width}x768.png"), full_page=True)
        metrics = page.evaluate('''() => {
          const rect = e => { const r = e.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top,bottom:r.bottom}; };
          const main = rect(document.querySelector('[data-testid=stMain]'));
                    const titleRange = document.createRange();
                    titleRange.selectNodeContents(document.querySelector('.demopro-header h1'));
                    const title = rect(titleRange);
          const buttons = [...document.querySelectorAll('.st-key-setup_steps_toolbar button, .st-key-setup_new_project button')]
            .filter(e => e.querySelector('p')).map(e => {
              const p = e.querySelector('p'), b = rect(e), t = rect(p);
              return {label:p.innerText, button:b, text:t, clipped:p.scrollWidth > p.clientWidth + 1};
            });
          return {main,title,buttons};
        }''')
        browser.close()
    assert abs(sum(metrics["main"][k] - metrics["title"][k] for k in ("left", "right"))) <= 4, metrics
    expected = {"New Project", "Paste numbered steps", "Add step", "Move up", "Move down", "Delete step"}
    assert expected <= {b["label"] for b in metrics["buttons"]}, metrics
    for button in metrics["buttons"]:
        assert not button["clipped"], button
        assert button["text"]["left"] >= button["button"]["left"] - 1, button
        assert button["text"]["right"] <= button["button"]["right"] + 1, button
        assert button["button"]["left"] >= -1 and button["button"]["right"] <= width + 1, button
