"""Dashboard workflow in a real browser with isolated data and only loopback access."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_preview_search_and_setup_handoff(tmp_path):
    pw = pytest.importorskip('playwright.sync_api')
    shutil.copytree(ROOT / 'tests/fixtures/sample_project', tmp_path / 'demo_20261110_1430')
    (tmp_path / 'other').mkdir()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'
    env = dict(os.environ, DATA_DIR=str(tmp_path), STREAMLIT_BROWSER_GATHER_USAGE_STATS='false')
    proc = subprocess.Popen([sys.executable, '-m', 'streamlit', 'run', 'app.py', '--server.headless=true',
                             '--server.address=127.0.0.1', f'--server.port={port}'], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                with urlopen(origin + '/_stcore/health', timeout=1):
                    break
            except OSError:
                time.sleep(.25)
        with pw.sync_playwright() as driver:
            browser = driver.chromium.launch(channel=os.getenv('DASHBOARD_BROWSER_CHANNEL', 'chrome'))
            page = browser.new_page(viewport={'width': 1440, 'height': 900}, reduced_motion='no-preference')
            page.route('http**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
            page.goto(origin)
            img = page.locator('[class*="st-key-dashboard_preview_"] img:visible')
            img.wait_for()
            def assert_preview(mime):
                page.wait_for_function('mime => Array.from(document.querySelectorAll(\'[class*="st-key-dashboard_preview_"] img\')).some(i => i.offsetWidth && i.naturalWidth && i.currentSrc.endsWith("."+mime))', arg=mime)
            assert_preview('gif')
            assert img.bounding_box()['width'] > 400
            assert page.get_by_role('button', name='See How It Works').count() == 0
            page.emulate_media(reduced_motion='reduce')
            assert_preview('png')
            page.set_viewport_size({'width': 390, 'height': 844})
            assert img.bounding_box()['width'] <= 390
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.set_viewport_size({'width': 1440, 'height': 900})
            search = page.get_by_label('Search projects')
            search.fill('not-a-match'); search.press('Enter')
            page.get_by_text('No matching projects.').wait_for()
            search.fill(' IN REVIEW '); search.press('Enter')
            page.get_by_text('demo_20261110_1430', exact=True).wait_for()
            page.get_by_role('button', name='Open', exact=True).click()
            page.wait_for_url('**/Setup')
            page.get_by_text('Permanently deletes the project folder demo_20261110_1430', exact=False).wait_for()
            page.get_by_role('link', name='Dashboard', exact=True).click()
            page.get_by_role('button', name='New project', exact=True).click()
            page.get_by_role('button', name='Discard changes and switch').click()
            pw.expect(page.get_by_role('textbox', name='Demo name')).to_have_value('')
            assert not page.locator('[data-testid="stException"]').count()
            assert sorted(p.name for p in tmp_path.iterdir()) == ['demo_20261110_1430', 'other']
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=15)
