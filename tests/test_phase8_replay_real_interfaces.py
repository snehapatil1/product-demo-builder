"""Offline integration of the real replay and narration interfaces on a disposable copy.

The fake browser makes no external requests and its screenshot/video bytes are
synthetic; this does not verify Chromium, video validity, or publication.
"""
import json
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
from core import capture, history, script_engine


class FakePage:
    def __init__(self, video):
        self.video = SimpleNamespace(path=lambda: str(video))
        self.url = 'http://127.0.0.1/offline'

    def add_init_script(self, script):
        pass

    def goto(self, url, **kwargs):
        assert url == 'http://127.0.0.1/offline'

    def wait_for_load_state(self, *args, **kwargs):
        pass

    def screenshot(self, path):
        Path(path).write_bytes(b'synthetic screenshot')

    def evaluate(self, script):
        return []


class FakeBrowser:
    def new_context(self, **kwargs):
        video = Path(kwargs['record_video_dir']) / 'synthetic.webm'
        video.write_bytes(b'synthetic video')
        page = FakePage(video)
        return SimpleNamespace(new_page=lambda: page, close=lambda: None)

    def close(self):
        pass


class FakePlaywright:
    def __enter__(self):
        return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kw: FakeBrowser()))

    def __exit__(self, *args):
        pass


@pytest.mark.parametrize('scenario', ['success', 'capture_failure', 'generation_failure'])
def test_real_interfaces_in_disposable_replay(tmp_path, monkeypatch, scenario):
    pid = 'offline_demo'
    project = tmp_path / pid
    project.mkdir()
    files = {
        'project.json': {'app_url': 'http://127.0.0.1/offline'},
        'steps.json': [{'step_id': 1, 'instruction': 'Wait', 'expected_screen': 'Ready',
                        'action': 'wait', 'target': None, 'value': None}],
        'brief.json': {'audience': 'new_user', 'preset': 'social_60s'},
        'script.json': {'status': 'approved', 'segments': [{'narration': 'original'}]},
    }
    for name, data in files.items():
        (project / name).write_text(json.dumps(data), encoding='utf-8')
    (project / 'original.bin').write_bytes(b'original data')
    snapshot = lambda: {p.relative_to(project): p.read_bytes() for p in project.rglob('*') if p.is_file()}
    before = snapshot()
    original_data_dir = config.DATA_DIR

    def no_network(*args, **kwargs):
        raise AssertionError('Network access prohibited in offline test')

    monkeypatch.setattr(socket.socket, 'connect', no_network)
    monkeypatch.setattr(socket.socket, 'connect_ex', no_network)
    monkeypatch.setattr(socket, 'create_connection', no_network)
    monkeypatch.setattr(capture, 'sync_playwright', FakePlaywright)
    monkeypatch.setattr(capture, 'SETTLE_S', 0)
    monkeypatch.setattr(capture, 'verify_step', lambda *args: {
        'matches': scenario != 'capture_failure', 'reason': 'offline mismatch'})
    monkeypatch.setattr(capture, 'plan_step', lambda *args, **kwargs: {
        'action': 'wait', 'target': None, 'value': None})
    monkeypatch.setattr(script_engine.rag, 'retrieve_for_step', lambda *args: [])

    def chat(*args, **kwargs):
        if scenario == 'generation_failure':
            raise ValueError('offline model failure')
        return {'segments': [{'segment_id': 1, 'narration': 'The screen is ready.', 'sources': []}]}

    monkeypatch.setattr(script_engine.llm_client, 'chat', chat)
    called_generate = []

    def replay(root, project_id):
        with monkeypatch.context() as scoped:
            scoped.setattr(config, 'DATA_DIR', root)
            summary = capture.run_capture(project_id, replay=True)
            staged = root / project_id
            assert (staged / 'screens' / 'step_01.png').read_bytes() == b'synthetic screenshot'
            assert (staged / 'recording' / 'video.webm').read_bytes() == b'synthetic video'
            log = json.loads((staged / 'action_log.json').read_text(encoding='utf-8'))
            assert log[0]['status'] == ('failed' if scenario == 'capture_failure' else 'ok')
            assert json.loads((staged / 'steps.json').read_text(encoding='utf-8'))[0]['action'] == 'wait'
            return summary

    def generate(root, project_id):
        called_generate.append(True)
        with monkeypatch.context() as scoped:
            scoped.setattr(config, 'DATA_DIR', root)
            draft = script_engine.write_script(project_id)
            assert json.loads((root / project_id / 'script.json').read_text(encoding='utf-8')) == draft
            return draft

    try:
        if scenario == 'success':
            result = history._isolated_replay(project, pid, replay, generate)
            assert result['summary']['steps_ok'] == 1
            assert result['summary']['steps_failed'] == 0
            draft = result['draft']
            assert draft['status'] == 'draft' and draft['audience'] == 'new_user'
            assert len(draft['segments']) == 1
            segment = draft['segments'][0]
            assert segment['step_id'] == 1 and segment['narration'] == 'The screen is ready.'
            assert segment['approved'] is False and segment['supported'] is False
            assert called_generate == [True]
        elif scenario == 'capture_failure':
            with pytest.raises(ValueError, match='Replay incomplete.*offline mismatch'):
                history._isolated_replay(project, pid, replay, generate)
            assert not called_generate
        else:
            with pytest.raises(ValueError, match='offline model failure'):
                history._isolated_replay(project, pid, replay, generate)
            assert called_generate == [True]
    finally:
        assert config.DATA_DIR == original_data_dir
        assert snapshot() == before
