"""Exercise the real dashboard and Setup handoff with disposable projects."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect, sync_playwright

import config
from core import storage

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def saved_dashboard(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    for pid, name in [('alpha', 'First sample'), ('beta', 'Second sample')]:
        storage.create_project(pid)
        storage.write_project(pid, dict(project_id=pid, demo_name=name, created_at='2026-01-01'))
        storage.write_steps(pid, [])
        storage.write_brief(pid, {})
    storage.write_script('beta', {'segments': [{'approved': False}], 'status': 'draft'})
    def contents():
        return {p.relative_to(tmp_path): p.read_bytes() if p.is_file() else None for p in tmp_path.rglob('*')}
    before = contents()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = dict(os.environ, DATA_DIR=str(tmp_path), STREAMLIT_BROWSER_GATHER_USAGE_STATS='false')
    proc = subprocess.Popen([sys.executable, '-m', 'streamlit', 'run', 'app.py', '--server.headless=true', '--server.address=127.0.0.1', f'--server.port={port}'], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with urlopen(url + '/_stcore/health', timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            pytest.fail('Streamlit failed to start')
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=15)
        assert contents() == before


def test_dashboard_navigation_search_preview_and_draft_protection(saved_dashboard):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv('SETUP_BROWSER_CHANNEL', 'msedge'), args=['--disable-background-networking'])
        page = browser.new_page(reduced_motion='reduce', viewport={'width': 1440, 'height': 900})
        page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(saved_dashboard + '/') else route.abort())
        page.goto(saved_dashboard)
        create = page.get_by_role('button', name='Create a Demo', exact=True)
        expect(create).to_be_visible(timeout=30000)
        stages = page.locator('.st-key-dashboard_screens a:not([href^="#"])')
        expect(stages).to_have_count(4)
        assert [item.get_attribute('href').rsplit('/', 1)[-1] for item in stages.all()] == ['Setup', 'Review', 'Review', 'Output']
        search = page.get_by_role('textbox', name='Search projects')
        assert page.get_by_role('button', name='See How It Works').count() == 0
        new = page.get_by_role('button', name='New project')
        assert abs(new.bounding_box()['y'] - search.bounding_box()['y']) < 8
        expect(page.get_by_text('Add the URL, instructions, documentation and demo brief.')).to_be_visible()
        if capture := os.getenv('DASHBOARD_CAPTURE'):
            page.locator('.st-key-dashboard_preview_still img').evaluate('(img) => img.decode()')
            page.screenshot(path=capture)
            page.set_viewport_size({'width': 1440, 'height': 1068})
            page.screenshot(path=str(Path(capture).with_stem('dashboard-1440x1068')))
        for query, name in [('FIRST', 'First sample'), ('BETA', 'Second sample'), ('in review', 'Second sample')]:
            search.fill(query)
            search.press('Enter')
            expect(page.get_by_role('button', name='Open', exact=True)).to_have_count(1)
            expect(page.get_by_text(name, exact=True)).to_be_visible()
        page.get_by_role('button', name='Open', exact=True).click()
        field = page.get_by_role('textbox', name='Demo name')
        expect(field).to_have_value('Second sample', timeout=60000)
        field.fill('Unsaved changes')
        field.press('Enter')
        expect(page.get_by_text('Input changes do not rebuild recordings', exact=False)).to_be_visible(timeout=30000)
        dashboard = page.get_by_role('link', name='Dashboard', exact=True)
        dashboard.click()
        create.click()
        page.get_by_role('button', name='Keep editing').click()
        expect(field).to_have_value('Unsaved changes')
        dashboard.click()
        create.click()
        page.get_by_role('button', name='Discard changes and switch').click()
        expect(field).to_have_value('')
        browser.close()
