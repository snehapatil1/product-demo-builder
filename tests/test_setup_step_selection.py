"""Real-browser regressions for step selection with isolated project data."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def page(tmp_path):
    data = tmp_path / "projects"
    for name, count in [("alpha", 8), ("beta", 2)]:
        folder = data / name
        folder.mkdir(parents=True)
        files = {
            "project": {"project_id": name, "demo_name": name.title(), "created_at": "2026-01-01", "app_url": "https://example.com", "login_required": False},
            "brief": {"audience": "executive", "goal": "Show demo", "preset": "website_3min", "tone": "friendly"},
            "steps": [{"step_id": i, "instruction": f"{name} instruction {i}", "expected_screen": f"screen {i}"} for i in range(1, count + 1)],
        }
        for filename, content in files.items():
            (folder / f"{filename}.json").write_text(json.dumps(content), encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env.update(DATA_DIR=str(data), STREAMLIT_BROWSER_GATHER_USAGE_STATS="false")
    process = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"), "--server.headless=true", f"--server.port={port}"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1).close()
                break
            except OSError:
                time.sleep(.2)
        else:
            pytest.fail("Streamlit server did not start")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, channel=os.environ.get("SETUP_BROWSER_CHANNEL", "chrome"))
            page = browser.new_page(viewport={"width": 900, "height": 768})
            page.goto(f"http://127.0.0.1:{port}/Setup")
            page.locator(".demopro-header h1").wait_for(timeout=30000)
            page.locator('.st-key-setup_form_move [data-testid="stSelectbox"]').wait_for(timeout=60000)
            yield page
            browser.close()
    finally:
        process.terminate()
        process.wait(timeout=15)


def select_project(page, name):
    page.locator('.st-key-setup_choice').click()
    page.get_by_role('option', name=f'{name.title()} — {name}').click()
    from playwright.sync_api import expect
    expect(page.get_by_role('textbox', name='Demo name')).to_have_value(name.title(), timeout=30000)


def test_loaded_project_selects_first_step(page):
    selector = page.get_by_role('combobox', name='Selected step')
    assert selector.get_attribute('placeholder') == 'No steps yet'
    assert selector.input_value() == ''
    assert page.get_by_role('button', name='Delete step', exact=True).count() == 0
    select_project(page, 'alpha')
    assert selector.input_value() == 'Step 1'
    assert page.get_by_role('button', name='Move up', exact=True).is_disabled()
    assert page.get_by_role('button', name='Move down', exact=True).is_enabled()
    assert page.get_by_role('button', name='Delete step', exact=True).is_enabled()

    selector.click()
    page.get_by_role('option', name='Step 3', exact=True).click()
    from playwright.sync_api import expect
    expect(selector).to_have_value('Step 3')
    expect(page.get_by_role('button', name='Move up', exact=True)).to_be_enabled()
    page.get_by_role('button', name='Move down', exact=True).click()
    expect(selector).to_have_value('Step 4')
    page.get_by_role('button', name='Delete step', exact=True).click()
    expect(selector).to_have_value('Step 3')
    expect(page.get_by_role('button', name='Undo last step deletion')).to_be_visible()
    page.get_by_role('button', name='Undo last step deletion').click()
    expect(selector).to_have_value('Step 4')
