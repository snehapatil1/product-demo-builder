"""Edge regression tests against a disposable, offline, mocked Review server."""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture(scope='module')
def server_url(tmp_path_factory):
    root = tmp_path_factory.mktemp('review-layout')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = os.environ.copy()
    env.pop('PYTHONPATH', None)
    runner = Path(__file__).with_name('review_layout_qa_app.py')
    proc = subprocess.Popen([sys.executable, str(runner), str(root), str(port)],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                pytest.fail(f'Isolated Review QA server exited: {proc.returncode}')
            try:
                with urllib.request.urlopen(url + '/_stcore/health', timeout=1) as response:
                    if response.read() == b'ok':
                        break
            except (OSError, ValueError):
                time.sleep(0.25)
        else:
            pytest.fail('Isolated Review QA server did not start')
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


def test_switch_project_displays_selected_project_narration(server_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
        page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(server_url + '/') else route.abort())
        page.goto(server_url + '/Review', wait_until='domcontentloaded')
        page.get_by_role('heading', name='Review & Build').wait_for(timeout=60000)
        page.get_by_role('combobox').first.click()
        page.get_by_role('option').filter(has_text='Review QA fixture').first.click()
        page.get_by_role('textbox', name='Narration', exact=True).first.wait_for()
        page.get_by_role('combobox').first.click()
        page.get_by_role('option').filter(has_text='Second QA project').first.click()
        from playwright.sync_api import expect
        expect(page.get_by_role('textbox', name='Narration', exact=True).first).to_have_value('Second project narration', timeout=15000)
        browser.close()


def test_build_controls_follow_all_segments_without_next_step_prompt(server_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
        page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(server_url + '/') else route.abort())
        page.goto(server_url + '/Review', wait_until='domcontentloaded')
        page.get_by_role('heading', name='Review & Build').wait_for(timeout=60000)
        page.get_by_role('combobox').first.click()
        page.get_by_role('option').filter(has_text='Review QA fixture').first.click()
        page.locator('[data-testid="stExpander"] summary').first.click()
        page.locator('[data-testid="stExpanderDetails"]').get_by_role('textbox', name='Narration', exact=True).wait_for()
        assert page.get_by_text('Next step', exact=True).count() == 0
        assert page.locator('.st-key-review_approval').count() == 1
        assert page.locator('.st-key-review_approval').bounding_box()['y'] > page.locator('[data-testid="stExpander"]').last.bounding_box()['y']
        assert page.locator('.st-key-review_segment_1').count() == 1
        assert page.locator('.st-key-review_segment_2').count() == 1
        browser.close()


def test_expanding_step_two_shows_its_label_once(server_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
        page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(server_url + '/') else route.abort())
        page.goto(server_url + '/Review', wait_until='domcontentloaded')
        page.get_by_role('heading', name='Review & Build').wait_for(timeout=60000)
        page.get_by_role('combobox').first.click()
        page.get_by_role('option').filter(has_text='Review QA fixture').first.click()
        page.locator('[data-testid="stExpander"] summary').first.click()
        page.locator('[data-testid="stExpanderDetails"]').get_by_role('textbox', name='Narration', exact=True).wait_for()
        assert page.get_by_text('Segment 2 · Step 2', exact=True).count() == 1
        assert page.locator('.st-key-review_segment_2').count() == 1
        browser.close()


def test_record_rerun_keeps_one_approval_card(server_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
        page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(server_url + '/') else route.abort())
        page.goto(server_url + '/Review', wait_until='domcontentloaded')
        page.get_by_role('heading', name='Review & Build').wait_for(timeout=60000)
        page.get_by_role('combobox').first.click()
        page.get_by_role('option').filter(has_text='Review QA fixture').first.click()
        button = page.get_by_role('button', name='Record product', exact=True)
        button.wait_for(timeout=30000)
        page.evaluate('''() => {
          window.__duplicateApproval = 0;
          const inspect = () => { window.__duplicateApproval = Math.max(window.__duplicateApproval,
              document.querySelectorAll('.st-key-review_approval').length); };
          new MutationObserver(inspect).observe(document.body, {childList:true, subtree:true});
          inspect();
        }''')
        button.click()
        page.get_by_text('Recording finished:', exact=False).first.wait_for(timeout=30000)
        page.wait_for_timeout(1200)
        maximum = page.evaluate('window.__duplicateApproval')
        assert maximum == 1, f'Approval card appeared {maximum} times during the rerun'
        browser.close()
