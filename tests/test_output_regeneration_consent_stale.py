from pathlib import Path
import sys
import types

import pytest
from streamlit.testing.v1 import AppTest
import config
from core import history, storage

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '3_Output.py'

@pytest.fixture
def project(tmp_path, monkeypatch):
    import core
    engine = types.ModuleType('core.script_engine')
    monkeypatch.setitem(sys.modules, 'core.script_engine', engine)
    monkeypatch.setattr(core, 'script_engine', engine, raising=False)
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('qa-demo')
    storage.write_project('qa-demo', {'demo_name': 'QA Demo'})
    storage.write_brief('qa-demo', {})
    monkeypatch.setattr(history, 'regeneration_ready', lambda pid: (True, ''))
    return tmp_path

def test_failed_attempt_requires_fresh_consent(project, monkeypatch):
    monkeypatch.setattr(history, 'start_new_version', lambda *a, **k: 'Capture failed')
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.checkbox[0].check().run(timeout=20)
    next(b for b in app.button if b.label == 'Create New Version').click().run(timeout=20)
    assert not app.exception
    assert not app.checkbox[0].value
    assert next(b for b in app.button if b.label == 'Create New Version').disabled
    assert any('Capture failed' in e.value for e in app.error)


def test_exception_requires_fresh_consent(project, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('Replay failed')
    monkeypatch.setattr(history, 'start_new_version', fail)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.checkbox[0].check().run(timeout=20)
    next(b for b in app.button if b.label == 'Create New Version').click().run(timeout=20)
    assert not app.exception
    assert not app.checkbox[0].value
    assert next(b for b in app.button if b.label == 'Create New Version').disabled
    assert any('Could not create a new version' in e.value for e in app.error)



def test_success_requires_fresh_consent(project, monkeypatch):
    import streamlit as st
    monkeypatch.setattr(st, 'switch_page', lambda page: None)
    monkeypatch.setattr(history, 'start_new_version', lambda *a, **k: 'New version ready. Review and approve the script on the Review screen.')
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.checkbox[0].check().run(timeout=20)
    next(b for b in app.button if b.label == 'Create New Version').click().run(timeout=20)
    assert not app.exception
    assert not app.checkbox[0].value
    assert next(b for b in app.button if b.label == 'Create New Version').disabled


def test_current_export_with_different_script_is_marked_stale(project):
    import hashlib
    import json
    root = storage.project_path('qa-demo')
    output = root / 'output'
    output.mkdir(exist_ok=True)
    (root / 'script.json').write_bytes(b'new script')
    video, captions = b'video', b'captions'
    (output / 'demo_social_60s.mp4').write_bytes(video)
    (output / 'captions_social_60s.srt').write_bytes(captions)
    sha = lambda value: hashlib.sha256(value).hexdigest()
    manifest = {'schema_version': 1, 'presets': {'social_60s': {
        'video': 'demo_social_60s.mp4', 'captions': 'captions_social_60s.srt',
        'video_sha256': sha(video), 'captions_sha256': sha(captions),
        'script_sha256': sha(b'old script'), 'audience': 'Test', 'duration_s': 1}}}
    (output / 'render_manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert any('stale' in w.value.lower() for w in app.warning)
    (root / 'script.json').write_bytes(b'old script')
    app.run(timeout=20)
    assert not any('stale' in w.value.lower() for w in app.warning)
