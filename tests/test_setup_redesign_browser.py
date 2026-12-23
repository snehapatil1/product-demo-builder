"""Exercise Setup presentation and guarded deletion with isolated project data."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

playwright = pytest.importorskip('playwright.sync_api')
ROOT = Path(__file__).resolve().parents[1]


def test_setup_layout_and_delete_confirmation(tmp_path):
    project = tmp_path / 'alpha'
    project.mkdir()
    for name, value in {
        'project': {'project_id': 'alpha', 'demo_name': 'Alpha', 'created_at': '2026-01-01', 'app_url': 'https://example.com', 'login_required': False},
        'brief': {'audience': 'executive', 'goal': 'Show demo', 'preset': 'website_3min', 'tone': 'friendly'},
        'steps': [{'step_id': 1, 'instruction': 'Click', 'expected_screen': 'Home'}],
    }.items():
        (project / f'{name}.json').write_text(json.dumps(value), encoding='utf-8')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, DATA_DIR=str(tmp_path), STREAMLIT_BROWSER_GATHER_USAGE_STATS='false')
    proc = subprocess.Popen([sys.executable, '-m', 'streamlit', 'run', str(ROOT / 'app.py'), '--server.headless=true', f'--server.port={port}'], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{port}/_stcore/health', timeout=1).close()
                break
            except OSError:
                time.sleep(.2)
        else:
            pytest.fail('server failed to start')
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, channel=os.environ.get('SETUP_BROWSER_CHANNEL', 'chrome'))
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            page.goto(f'http://127.0.0.1:{port}/Setup')
            page.locator('.demopro-header h1').wait_for(timeout=30000)
            page.locator('.demopro-brand').wait_for(timeout=30000)
            assert page.locator('.demopro-brand').count() == 1
            header = page.locator('.demopro-header').bounding_box()
            title = page.locator('.demopro-header h1').bounding_box()
            assert abs((header['x'] + header['width']/2) - (title['x'] + title['width']/2)) < 2
            assert page.get_by_role('link', name='Setup').is_visible()
            page.get_by_role('combobox', name='Open existing project', exact=True).click()
            page.get_by_text('Alpha — alpha', exact=True).click()
            page.get_by_text('Permanently deletes the project folder alpha', exact=False).wait_for()
            delete = page.get_by_role('button', name='Delete project', exact=True)
            assert delete.is_disabled()
            assert project.exists()
            confirmation = 'I understand that this permanently deletes the project and all its files'
            page.get_by_text(confirmation, exact=True).click()
            playwright.expect(page.get_by_role('checkbox', name=confirmation)).to_be_checked()
            playwright.expect(delete).to_be_enabled()
            delete.click()
            page.get_by_text('Project deleted: alpha').wait_for()
            assert not project.exists()
            assert not page.locator('[data-testid="stException"]').count()
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=15)
