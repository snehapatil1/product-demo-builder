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
    # UI-only tests must never import or invoke model integrations.
    import core
    fake_engine = types.ModuleType('core.script_engine')
    monkeypatch.setitem(sys.modules, 'core.script_engine', fake_engine)
    monkeypatch.setattr(core, 'script_engine', fake_engine, raising=False)
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    storage.create_project('qa-demo')
    storage.write_project('qa-demo', {'demo_name': 'QA Demo'})
    storage.write_brief('qa-demo', {})
    monkeypatch.setattr(history, 'regeneration_ready', lambda pid: (True, ''), raising=False)
    monkeypatch.setattr(history, 'start_new_version', lambda pid, confirm_external_actions=False: 'failed', raising=False)
    return tmp_path


def button(app):
    return next(b for b in app.button if b.label == 'Create New Version')


def test_requires_explicit_consent(project):
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert button(app).disabled
    assert 'website' in app.checkbox[0].label.lower()
    assert 'cost' in app.checkbox[0].label.lower()
    app.checkbox[0].check().run(timeout=20)
    assert not button(app).disabled


def test_backend_not_ready_fails_closed(project, monkeypatch):
    monkeypatch.setattr(history, 'regeneration_ready', lambda pid: (False, 'Unsafe replay'), raising=False)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert app.checkbox[0].disabled
    assert button(app).disabled
    assert any('Unsafe replay' in w.value for w in app.warning)


def test_failure_is_shown_and_consent_required_again(project, monkeypatch):
    calls = []
    def start(pid, confirm_external_actions=False):
        calls.append((pid, confirm_external_actions))
        return 'Capture failed at step 2'
    monkeypatch.setattr(history, 'start_new_version', start)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    app.checkbox[0].check().run(timeout=20)
    button(app).click().run(timeout=20)
    assert calls == [('qa-demo', True)]
    assert any('Capture failed at step 2' in e.value for e in app.error)
