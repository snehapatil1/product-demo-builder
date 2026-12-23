"""Review reads and approvals remain safe with concurrent writers."""
import importlib.util
import threading
from pathlib import Path

import config
import pytest
from core import storage, script_engine
from core.project_lock import project_lock
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '2_Review.py'


def setup_project(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('demo')
    storage.write_project('demo', {'demo_name': 'Demo'})
    storage.write_json('demo', 'script', {'status': 'draft', 'segments': [
        {'segment_id': 1, 'step_id': 1, 'narration': 'checked', 'supported': True, 'approved': False}]})


def test_approve_does_not_save_unchecked_widget_text(tmp_path, monkeypatch):
    setup_project(tmp_path, monkeypatch)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.selectbox(key='review_choice').select('demo').run(timeout=20)
    app.text_area(key='review_narration_1').set_value('unchecked claim').run(timeout=20)
    app.button(key='review_approve_1').click().run(timeout=20)
    seg = storage.read_json('demo', 'script')['segments'][0]
    assert seg['narration'] == 'checked'
    assert not seg['approved']
    assert app.text_area(key='review_narration_1').value == 'unchecked claim'
    assert any('save' in message.value.lower() for message in app.error)


def test_failed_accuracy_check_cannot_leave_old_support_flag(tmp_path, monkeypatch):
    setup_project(tmp_path, monkeypatch)
    def fail(pid):
        raise RuntimeError('check unavailable')
    monkeypatch.setattr(script_engine, 'check_accuracy', fail)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.selectbox(key='review_choice').select('demo').run(timeout=20)
    app.text_area(key='review_narration_1').set_value('new claim').run(timeout=20)
    app.button(key='review_save_1').click().run(timeout=20)
    seg = storage.read_json('demo', 'script')['segments'][0]
    assert seg['narration'] == 'new claim'
    assert seg['supported'] is False
    assert 'check' in seg['support_reason'].lower()


@pytest.mark.parametrize('action', ['review_approve_all', 'review_build'])
def test_bulk_actions_reject_unsaved_narration(tmp_path, monkeypatch, action):
    setup_project(tmp_path, monkeypatch)
    if action == 'review_build':
        script = storage.read_json('demo', 'script')
        script['segments'][0]['approved'] = True
        storage.write_json('demo', 'script', script)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.selectbox(key='review_choice').select('demo').run(timeout=20)
    app.text_area(key='review_narration_1').set_value('unchecked claim').run(timeout=20)
    app.button(key=action).click().run(timeout=20)
    script = storage.read_json('demo', 'script')
    assert script['status'] == 'draft'
    assert script['segments'][0]['approved'] is (action == 'review_build')
    assert any('save' in message.value.lower() for message in app.error)


def test_review_related_reads_hold_one_project_lock(tmp_path, monkeypatch):
    setup_project(tmp_path, monkeypatch)
    spec = importlib.util.spec_from_file_location('review_read_safety', PAGE)
    review = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(review)
    observations = []
    def probe():
        def contender():
            try:
                with project_lock('demo'):
                    observations.append('acquired')
            except RuntimeError:
                observations.append('busy')
        t = threading.Thread(target=contender)
        t.start(); t.join()
    original_read = storage.read_json
    def read(pid, kind, *args, **kwargs):
        if kind in ('script', 'steps', 'action_log', 'brief'):
            probe()
        return original_read(pid, kind, *args, **kwargs)
    monkeypatch.setattr(storage, 'read_json', read)
    # Exercise both audience fallback and the review display path without UI controls.
    review._current_audience('demo')
    monkeypatch.setattr(review, '_project_selector', lambda: 'demo')
    monkeypatch.setattr(review, '_sync_widgets_to_project', lambda pid: None)
    monkeypatch.setattr(review, '_run_controls', lambda pid: None)
    monkeypatch.setattr(review, '_segment_card', lambda pid, script, seg, steps: review._screenshot(pid, seg))
    monkeypatch.setattr(review, '_approval_bar', lambda *args: None)
    review._review_page()
    assert len(observations) >= 5
    assert all(value == 'busy' for value in observations)
