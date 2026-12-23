"""Safety tests for the isolated replay worker."""
import json
from types import SimpleNamespace

import pytest

from core import history


@pytest.fixture(autouse=True)
def documents_ready(monkeypatch):
    """Treat the documentation index as current so no embeddings are requested."""
    from core import rag
    monkeypatch.setattr(rag, 'ensure_index', lambda project_id: False)


def _write_valid_media(stage):
    import shutil
    import subprocess
    from PIL import Image
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('ffmpeg and ffprobe required')
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    'color=black:s=64x64:r=10:d=1', '-c:v', 'libvpx-vp9', '-y',
                    str(stage / 'recording' / 'video.webm')], check=True)
    Image.new('RGB', (8, 8)).save(stage / 'screens' / 'step_01.png')


def test_confirmed_regeneration_publishes_valid_staged_artifacts(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    project = tmp_path / 'demo'
    project.mkdir()
    (project / 'output').mkdir()
    for name in ('recording', 'screens'):
        (project / name).mkdir()
        (project / name / 'old').write_text('old')
    for name in ('steps.json', 'action_log.json', 'script.json'):
        (project / name).write_text('{}')
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'action': 'wait'}]))
    (project / 'brief.json').write_text(json.dumps({'audience': 'new_user', 'preset': 'website_3min'}))
    monkeypatch.setattr(history, '_experimental_regeneration_ready', lambda pid: (True, 'ready'))
    monkeypatch.setattr(history, 'save_version', lambda pid: 1)
    def worker(root, pid):
        stage = root / pid
        _write_valid_media(stage)
        (stage / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'action': 'wait'}]))
        (stage / 'action_log.json').write_text('[{"step_id": 1, "status": "ok", "screenshot": "screens/step_01.png", "start_s": 0, "end_s": 1}]')
        draft = {'status': 'draft', 'audience': 'new_user', 'preset': 'website_3min', 'segments': [{'segment_id': 1, 'step_id': 1, 'start_s': 0, 'end_s': 1, 'narration': 'Open.', 'sources': [], 'supported': False, 'support_reason': '', 'approved': False}]}
        (stage / 'script.json').write_text(json.dumps(draft))
        return {'summary': {'steps_ok': 1, 'steps_failed': 0}, 'draft': draft}
    monkeypatch.setattr(history, '_run_replay_worker', worker)
    assert history._experimental_start_new_version('demo') == 'New version ready. Review and approve the script on the Review screen.'
    assert json.loads((project / 'script.json').read_text())['status'] == 'draft'
    assert (project / 'recording' / 'video.webm').exists()


def test_worker_uses_isolated_data_dir_and_returns_json(tmp_path, monkeypatch):
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=json.dumps({'summary': {'steps_ok': 1, 'steps_failed': 0}, 'draft': {'status': 'draft'}}), stderr='')
    monkeypatch.setattr(history.subprocess, 'run', run)
    result = history._run_replay_worker(tmp_path, 'demo')
    assert result['summary']['steps_ok'] == 1
    assert calls[0][1]['env']['DATA_DIR'] == str(tmp_path)
    assert calls[0][0][-1] == 'demo'
    assert calls[0][1]['cwd'] == str(history.Path(history.__file__).resolve().parent.parent)


def test_worker_failure_does_not_expose_subprocess_secrets(tmp_path, monkeypatch):
    monkeypatch.setattr(history.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=1, stdout='', stderr='secret'))
    with pytest.raises(RuntimeError, match='Replay worker failed') as error:
        history._run_replay_worker(tmp_path, 'demo')
    assert 'secret' not in str(error.value)


@pytest.mark.parametrize('operation', ['stage'])
def test_operations_respect_project_lock(tmp_path, monkeypatch, operation):
    import threading
    import config
    from core.project_lock import project_lock
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    project = tmp_path / 'demo'
    (project / 'output').mkdir(parents=True)
    entered = threading.Event()
    release = threading.Event()
    def hold():
        with project_lock('demo'):
            entered.set()
            release.wait(5)
    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert entered.wait(5)
        with pytest.raises(RuntimeError, match='busy'):
            if operation == 'save':
                history.save_version('demo')
            else:
                history._isolated_replay(project, 'demo', lambda *a: None, lambda *a: None)
        assert not (project / 'output' / 'versions').exists()
    finally:
        release.set()
        thread.join()


def test_save_waits_for_project_lock_then_completes(tmp_path, monkeypatch):
    import threading
    import config
    from core.project_lock import project_lock
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    (tmp_path / 'demo' / 'output').mkdir(parents=True)
    monkeypatch.setattr(history, '_save', lambda *args: 7)
    started, completed = threading.Event(), threading.Event()
    results = []
    def save():
        started.set()
        results.append(history.save_version('demo'))
        completed.set()
    with project_lock('demo'):
        thread = threading.Thread(target=save)
        thread.start()
        assert started.wait(2)
        assert not completed.wait(.2)
    thread.join(5)
    assert completed.is_set() and results == [7]


def test_interrupted_journal_creation_never_exposes_partial_record(tmp_path, monkeypatch):
    from core import regeneration_transaction as txmod
    project = tmp_path / 'demo'
    project.mkdir()
    tx = tmp_path / ('.regeneration-' + 'a' * 32)
    (tx / 'candidate').mkdir(parents=True)
    old = {name: None for name in txmod.NAMES}
    new = dict(old)
    def interrupted(record, stream, **kwargs):
        stream.write('{')
        raise OSError('interrupted write')
    monkeypatch.setattr(txmod.json, 'dump', interrupted)
    with pytest.raises(OSError, match='interrupted'):
        txmod.publish(project, tmp_path, tx, old, new)
    assert not (project / txmod.JOURNAL).exists()


def test_replay_rejects_mismatched_step_ids(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    project = tmp_path / 'demo'
    (project / 'output').mkdir(parents=True)
    for name in ('recording', 'screens'):
        (project / name).mkdir()
    for name in ('steps.json', 'action_log.json', 'script.json'):
        (project / name).write_text('{}')
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'action': 'wait'}]))
    (project / 'brief.json').write_text(json.dumps({'audience': 'new_user', 'preset': 'website_3min'}))
    monkeypatch.setattr(history, '_experimental_regeneration_ready', lambda pid: (True, 'ready'))
    monkeypatch.setattr(history, 'save_version', lambda pid: 1)
    def worker(root, pid):
        stage = root / pid
        _write_valid_media(stage)
        (stage / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'action': 'wait'}]))
        (stage / 'action_log.json').write_text('[{"step_id": 999, "status": "ok", "screenshot": "screens/step_01.png"}]')
        draft = {'status': 'draft', 'segments': [{'step_id': 999}]}
        (stage / 'script.json').write_text(json.dumps(draft))
        return {'summary': {'steps_ok': 1, 'steps_failed': 0}, 'draft': draft}
    monkeypatch.setattr(history, '_run_replay_worker', worker)
    with pytest.raises(ValueError, match='inconsistent'):
        history._experimental_start_new_version('demo')
    assert json.loads((project / 'steps.json').read_text())[0]['instruction'] == 'Open'


def test_publication_recovers_after_interrupted_rename(tmp_path, monkeypatch):
    from core import regeneration_transaction as txmod
    project = tmp_path / 'demo'
    project.mkdir()
    (project / 'script.json').write_text('old')
    tx = tmp_path / ('.regeneration-' + 'b' * 32)
    candidate = tx / 'candidate'
    candidate.mkdir(parents=True)
    (candidate / 'script.json').write_text('new')
    old = {n: txmod.digest(project / n) for n in txmod.NAMES}
    new = {n: txmod.digest(candidate / n) for n in txmod.NAMES}
    real_rename = txmod.os.rename
    def interrupted(src, dst):
        if src == candidate / 'script.json':
            raise KeyboardInterrupt()
        return real_rename(src, dst)
    monkeypatch.setattr(txmod.os, 'rename', interrupted)
    with pytest.raises(KeyboardInterrupt):
        txmod.publish(project, tmp_path, tx, old, new)
    assert (project / 'script.json').read_text() == 'old'
    assert not (project / txmod.JOURNAL).exists()


def test_recovery_preserves_conflicting_live_edit(tmp_path):
    from core import regeneration_transaction as txmod
    project = tmp_path / 'demo'
    project.mkdir()
    tx = tmp_path / ('.regeneration-' + 'c' * 32)
    (tx / 'candidate').mkdir(parents=True)
    (tx / 'backup').mkdir()
    (tx / 'backup' / 'script.json').write_text('old')
    (project / 'script.json').write_text('external edit')
    old = {n: None for n in txmod.NAMES}
    new = dict(old)
    old['script.json'] = txmod.digest(tx / 'backup' / 'script.json')
    (tx / 'candidate' / 'script.json').write_text('new')
    new['script.json'] = txmod.digest(tx / 'candidate' / 'script.json')
    (project / txmod.JOURNAL).write_text(json.dumps({'transaction': tx.name, 'old': old, 'new': new}))
    with pytest.raises(ValueError, match='live artifact edited'):
        txmod.recover(project, tmp_path)
    assert (project / 'script.json').read_text() == 'external edit'
    assert (tx / 'backup' / 'script.json').read_text() == 'old'
    assert (project / txmod.JOURNAL).exists()


def test_changed_brief_during_staged_replay_blocks_publication(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    project = tmp_path / 'demo'
    (project / 'output').mkdir(parents=True)
    (project / 'brief.json').write_text('original brief')
    for name in ('recording', 'screens'):
        (project / name).mkdir()
    for name in ('steps.json', 'action_log.json', 'script.json'):
        (project / name).write_text('{}')
    (project / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'action': 'wait'}]))
    (project / 'brief.json').write_text(json.dumps({'audience': 'new_user', 'preset': 'website_3min'}))
    monkeypatch.setattr(history, '_experimental_regeneration_ready', lambda pid: (True, 'ready'))
    monkeypatch.setattr(history, 'save_version', lambda pid: 1)
    def worker(root, pid):
        stage = root / pid
        (project / 'brief.json').write_text('concurrent edit')
        _write_valid_media(stage)
        (stage / 'steps.json').write_text(json.dumps([{'step_id': 1, 'instruction': 'Open', 'action': 'wait'}]))
        (stage / 'action_log.json').write_text('[{"step_id": 1, "status": "ok", "screenshot": "screens/step_01.png", "start_s": 0, "end_s": 1}]')
        draft = {'status': 'draft', 'audience': 'new_user', 'preset': 'website_3min', 'segments': [{'segment_id': 1, 'step_id': 1, 'start_s': 0, 'end_s': 1, 'narration': 'Open.', 'sources': [], 'supported': False, 'support_reason': '', 'approved': False}]}
        (stage / 'script.json').write_text(json.dumps(draft))
        return {'summary': {'steps_ok': 1, 'steps_failed': 0}, 'draft': draft}
    monkeypatch.setattr(history, '_run_replay_worker', worker)
    with pytest.raises(ValueError, match='changed'):
        history._experimental_start_new_version('demo')
    assert (project / 'brief.json').read_text() == 'concurrent edit'
    assert (project / 'script.json').read_text() == '{}'
