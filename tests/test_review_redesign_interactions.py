"""Exercise Review against isolated files and mocked capture/LLM/render calls."""
import sys
from types import ModuleType
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest
import config
from core import storage

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '2_Review.py'

@pytest.fixture
def review(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('sample')
    storage.write_json('sample', 'project', {'demo_name': 'Sample'})
    storage.write_json('sample', 'steps', [{'step_id': 1, 'instruction': 'Open sample'}])
    storage.write_json('sample', 'script', {'status': 'draft', 'audience': 'executive', 'segments': [
        {'segment_id': 1, 'step_id': 1, 'narration': 'Original', 'sources': ['guide.md'], 'supported': True, 'approved': False}]})
    calls = []
    capture = ModuleType('core.capture')
    capture.run_capture = lambda project_id, replay: (calls.append(('capture', project_id, replay)) or {'steps_ok': 1, 'steps_failed': 0})
    engine = ModuleType('core.script_engine')
    engine.check_accuracy = lambda project_id: (calls.append(('check', project_id)) or [])
    engine.rewrite_segment = lambda project_id, segment_id, request=None: calls.append(('rewrite', project_id, segment_id, request))
    engine.write_script = lambda project_id, audience=None: (calls.append(('write', project_id, audience)) or {'audience': audience or 'executive'})
    assembler = ModuleType('core.assembler')
    assembler.render = lambda project_id: (calls.append(('render', project_id)) or 'mock video')
    from core import rag
    monkeypatch.setattr(rag, 'ensure_index', lambda project_id: False)
    for name, module in [('capture', capture), ('script_engine', engine), ('assembler', assembler)]:
        monkeypatch.setitem(sys.modules, 'core.' + name, module)
        monkeypatch.setattr('core.' + name, module, raising=False)
    at = AppTest.from_file(str(PAGE), default_timeout=20).run()
    assert not at.exception
    at.selectbox(key='review_choice').select('sample').run()
    assert not at.exception
    return at, calls


def test_review_starts_on_saved_setup_project_without_overriding_selection(review):
    _, _calls = review
    at = AppTest.from_file(str(PAGE), default_timeout=20)
    at.session_state['setup_draft'] = {'project_id': 'sample'}
    at.run()
    assert at.selectbox(key='review_choice').value == 'sample'
    at.selectbox(key='review_choice').select(None).run()
    assert at.selectbox(key='review_choice').value is None
    assert at.session_state['setup_draft'] == {'project_id': 'sample'}


def test_record_replay_and_audience_are_preserved(review):
    at, calls = review
    at.checkbox(key='review_replay').check().run()
    at.button(key='review_record').click().run()
    assert ('capture', 'sample', True) in calls
    at.selectbox(key='review_audience').select('technical').run()
    at.button(key='review_audience_write').click().run()
    assert ('write', 'sample', 'technical') in calls
    assert not at.exception


def test_following_step_is_expandable_and_still_editable(review):
    at, _ = review
    script = storage.read_json('sample', 'script')
    script['segments'].append(dict(script['segments'][0], segment_id=2, step_id=2))
    storage.write_json('sample', 'script', script)
    at.run()
    assert any(b.label == 'Segment 2 · Step 2' for b in at.expander)
    assert not any('Next step' in m.value for m in at.markdown)
    assert at.text_area(key='review_narration_2').value == 'Original'
    assert at.button(key='review_build').disabled


def test_edit_rewrite_approval_and_build(review):
    at, calls = review
    assert at.button(key='review_build').disabled
    at.text_area(key='review_narration_1').set_value('Changed narration').run()
    at.button(key='review_save_1').click().run()
    assert storage.read_json('sample', 'script')['segments'][0]['narration'] == 'Changed narration'
    assert ('check', 'sample') in calls
    at.text_input(key='review_request_1').set_value('shorter').run()
    at.button(key='review_rewrite_1').click().run()
    assert ('rewrite', 'sample', 1, 'shorter') in calls
    at.button(key='review_approve_1').click().run()
    assert storage.read_json('sample', 'script')['segments'][0]['approved']
    assert not at.button(key='review_build').disabled
    at.button(key='review_build').click().run()
    assert ('render', 'sample') in calls
    assert storage.read_json('sample', 'script')['status'] == 'approved'
    assert not at.exception
