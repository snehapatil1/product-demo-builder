from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest
import config
from core import storage, script_engine

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '2_Review.py'

@pytest.fixture
def projects(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(script_engine, 'check_accuracy', lambda project_id: [])
    for pid in ('one', 'two'):
        storage.create_project(pid)
        storage.write_project(pid, {'demo_name': pid})
        storage.write_json(pid, 'script', {'status': 'draft', 'segments': [
            {'segment_id': 1, 'step_id': 1, 'narration': f'{pid} original', 'supported': True, 'approved': False}
        ]})
    return tmp_path

def session(pid='one'):
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.selectbox(key='review_choice').select(pid).run(timeout=20)
    assert not app.exception
    return app

def button(app, key):
    return app.button(key=key)

@pytest.mark.parametrize('action', ['review_save_1', 'review_approve_1'])
def test_stale_editor_cannot_overwrite_other_session(projects, action):
    a, b = session(), session()
    a.text_area(key='review_narration_1').set_value('A unsaved').run(timeout=20)
    b.text_area(key='review_narration_1').set_value('B saved').run(timeout=20)
    button(b, 'review_save_1').click().run(timeout=20)
    button(a, action).click().run(timeout=20)
    assert storage.read_json('one', 'script')['segments'][0]['narration'] == 'B saved'
    assert a.text_area(key='review_narration_1').value == 'A unsaved'
    assert any('changed' in e.value.lower() for e in a.error)
    button(a, 'review_refresh_1').click().run(timeout=20)
    assert a.text_area(key='review_narration_1').value == 'B saved'
    a.selectbox(key='review_choice').select('two').run(timeout=20)
    assert a.text_area(key='review_narration_1').value == 'two original'
    button(a, 'review_approve_1').click().run(timeout=20)
    assert storage.read_json('two', 'script')['segments'][0]['approved'] is True
    assert not a.exception


def test_stale_editor_rejects_changed_segment_with_same_narration(projects):
    a = session()
    a.text_area(key='review_narration_1').set_value('A unsaved').run(timeout=20)
    current = storage.read_json('one', 'script')
    current['segments'][0]['support_reason'] = 'Changed by another session'
    storage.write_json('one', 'script', current)
    button(a, 'review_save_1').click().run(timeout=20)
    assert storage.read_json('one', 'script') == current
    assert a.text_area(key='review_narration_1').value == 'A unsaved'
    assert any('changed' in e.value.lower() for e in a.error)
