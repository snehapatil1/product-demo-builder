from pathlib import Path
import config
from core import history, storage
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parents[1] / 'pages' / '3_Output.py'

def test_missing_output_has_actionable_readiness_without_path(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('empty')
    storage.write_project('empty', {'demo_name': 'Empty'})
    (storage.project_path('empty') / 'output').rmdir()
    ready, reason = history.regeneration_ready('empty')
    assert not ready
    assert 'build' in reason.lower() and 'video' in reason.lower()
    assert str(tmp_path) not in reason
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert next(b for b in app.button if b.label == 'Create New Version').disabled
    assert any('build' in w.value.lower() and 'video' in w.value.lower() for w in app.warning)
    assert str(tmp_path) not in ' '.join(w.value for w in app.warning)

def test_stale_project_has_safe_readiness(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    ready, reason = history.regeneration_ready('gone')
    assert not ready
    assert 'project' in reason.lower() and str(tmp_path) not in reason

def test_readiness_exception_does_not_expose_path(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('demo')
    storage.write_project('demo', {'demo_name': 'Demo'})
    def fail(_): raise OSError(3, 'secret diagnostic', str(tmp_path / 'private'))
    monkeypatch.setattr(history, 'regeneration_ready', fail)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert next(b for b in app.button if b.label == 'Create New Version').disabled
    assert str(tmp_path) not in ' '.join(w.value for w in app.warning)
    assert 'secret diagnostic' not in ' '.join(w.value for w in app.warning)


def test_switching_project_checks_the_new_selected_id(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    for pid in ('first', 'second'):
        storage.create_project(pid)
        storage.write_project(pid, {'demo_name': pid.title()})
    calls = []
    def ready(pid):
        calls.append(pid)
        return (pid == 'second', 'Ready' if pid == 'second' else 'First has no video')
    monkeypatch.setattr(history, 'regeneration_ready', ready)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    project = next(s for s in app.selectbox if s.label == 'Select Project')
    project.select('second').run(timeout=20)
    assert not app.exception
    assert calls[-1] == 'second'
    assert not app.checkbox[0].disabled
    app.checkbox[0].check().run(timeout=20)
    assert not next(b for b in app.button if b.label == 'Create New Version').disabled
    project = next(s for s in app.selectbox if s.label == 'Select Project')
    project.select('first').run(timeout=20)
    assert calls[-1] == 'first'
    assert next(b for b in app.button if b.label == 'Create New Version').disabled


def test_malformed_manifest_is_reported_without_its_path(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('broken')
    storage.write_project('broken', {'demo_name': 'Broken'})
    root = storage.project_path('broken')
    (root / 'output' / 'render_manifest.json').write_text('{ malformed', encoding='utf8')
    ready, reason = history.regeneration_ready('broken')
    assert not ready and str(tmp_path) not in reason and 'winerror' not in reason.lower()
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert next(b for b in app.button if b.label == 'Create New Version').disabled
    assert not any(str(tmp_path) in w.value or 'WinError' in w.value for w in app.warning)


def test_stale_selection_falls_back_to_existing_project(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('remaining')
    storage.write_project('remaining', {'demo_name': 'Remaining'})
    calls = []
    monkeypatch.setattr(history, 'regeneration_ready', lambda pid: (calls.append(pid) or False, 'Not ready'))
    app = AppTest.from_file(str(PAGE))
    app.session_state['output_project'] = 'removed'
    app.run(timeout=20)
    assert not app.exception
    assert calls[-1] == 'remaining'


def test_returned_readiness_path_is_hidden(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('demo')
    storage.write_project('demo', {'demo_name': 'Demo'})
    monkeypatch.setattr(history, 'regeneration_ready', lambda pid: (False, r"[WinError 3] C:\\private\\output"))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert not any('WinError' in w.value or 'private' in w.value for w in app.warning)
