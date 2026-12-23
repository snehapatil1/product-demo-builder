"""Setup reads coordinate with concurrent project writers."""
import importlib.util
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
from core.project_lock import project_lock


def load_setup():
    spec = importlib.util.spec_from_file_location('setup_coordination', Path(__file__).parents[1] / 'pages' / '1_Setup.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_project(tmp_path):
    folder = tmp_path / 'demo'
    folder.mkdir()
    (folder / 'project.json').write_text(json.dumps({'project_id': 'demo', 'created_at': 'now'}))
    (folder / 'steps.json').write_text('[]')
    (folder / 'brief.json').write_text('{}')


def test_entire_load_excludes_other_project_writer(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    make_project(tmp_path)
    setup = load_setup()
    observations = []

    def probe():
        def contender():
            try:
                with project_lock('demo'):
                    observations.append('acquired')
            except RuntimeError:
                observations.append('busy')
        thread = threading.Thread(target=contender)
        thread.start()
        thread.join()

    snapshot = setup._snapshot
    def checked_snapshot(project_id):
        probe()
        return snapshot(project_id)
    monkeypatch.setattr(setup, '_snapshot', checked_snapshot)
    read_steps = setup.storage.read_steps
    def checked_steps(project_id):
        probe()
        return read_steps(project_id)
    monkeypatch.setattr(setup.storage, 'read_steps', checked_steps)
    setup._load_draft('demo')
    assert observations == ['busy', 'busy', 'busy']


def test_busy_switch_reports_retry_and_preserves_current_draft(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    make_project(tmp_path)
    setup = load_setup()
    draft = {'project_id': 'old'}
    state = {'setup_draft': draft, 'setup_choice': 'demo',
             'setup_requested_selection': {'project_id': 'demo'}}
    messages = []
    class Stopped(Exception):
        pass
    def stop():
        raise Stopped()
    monkeypatch.setattr(setup, 'st', SimpleNamespace(session_state=state, warning=messages.append, error=messages.append, stop=stop))
    monkeypatch.setattr(setup.storage, 'list_projects', lambda: [])
    ready = threading.Event()
    release = threading.Event()
    def holder():
        with project_lock('demo'):
            ready.set()
            release.wait(5)
    thread = threading.Thread(target=holder)
    thread.start()
    assert ready.wait(5)
    try:
        with pytest.raises(Stopped):
            setup._setup_page()
    finally:
        release.set()
        thread.join()
    assert state['setup_draft'] is draft
    assert state['setup_choice'] == 'old'
    assert any('busy' in message.lower() and 'retry' in message.lower() for message in messages)


def test_busy_initial_selection_reports_retry(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    make_project(tmp_path)
    setup = load_setup()
    messages = []
    class Stopped(Exception):
        pass
    class Widget:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def columns(self, *args, **kwargs): return [self, self]
        def container(self, *args, **kwargs): return self
        def selectbox(self, *args, **kwargs): return 'demo'
        def __getattr__(self, name): return lambda *args, **kwargs: None
    widget = Widget()
    state = {}
    def stop(): raise Stopped()
    fake = SimpleNamespace(session_state=state, warning=messages.append, error=messages.append,
                           stop=stop, columns=lambda *args, **kwargs: [widget, widget, widget],
                           title=widget.title, caption=widget.caption)
    monkeypatch.setattr(setup, 'st', fake)
    monkeypatch.setattr(setup.storage, 'list_projects', lambda: [])
    ready, release = threading.Event(), threading.Event()
    def holder():
        with project_lock('demo'):
            ready.set()
            release.wait(5)
    thread = threading.Thread(target=holder)
    thread.start()
    assert ready.wait(5)
    try:
        with pytest.raises(Stopped): setup._setup_page()
    finally:
        release.set()
        thread.join()
    assert 'setup_draft' not in state
    assert any('busy' in message.lower() and 'retry' in message.lower() for message in messages)
