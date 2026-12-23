import json
from pathlib import Path

import pytest

from core import history


def test_isolated_replay_preserves_source_on_partial_failure(tmp_path):
    project = tmp_path / 'demo_1'
    project.mkdir()
    (project / 'script.json').write_bytes(b'old script')
    (project / 'recording').mkdir()
    (project / 'recording' / 'video.mp4').write_bytes(b'old video')
    before = {p.relative_to(project): p.read_bytes() for p in project.rglob('*') if p.is_file()}

    def replay(root, project_id):
        staged = root / project_id
        assert staged != project
        (staged / 'script.json').write_bytes(b'partial')
        (staged / 'recording' / 'video.mp4').write_bytes(b'partial')
        return {'steps_ok': 1, 'steps_failed': 1, 'first_failure': 'broken'}

    def generate(root, project_id):
        pytest.fail('generation must not run after partial replay')

    with pytest.raises(ValueError, match='broken'):
        history._isolated_replay(project, 'demo_1', replay, generate)
    assert {p.relative_to(project): p.read_bytes() for p in project.rglob('*') if p.is_file()} == before


def test_isolated_replay_validates_success_and_does_not_publish(tmp_path):
    project = tmp_path / 'demo_1'
    project.mkdir()
    (project / 'script.json').write_bytes(b'old')
    draft = {'status': 'draft', 'segments': [{'step_id': 1}]}

    def replay(root, pid):
        assert pid == 'demo_1'
        return {'steps_ok': 1, 'steps_failed': 0, 'first_failure': ''}

    def generate(root, pid):
        (root / pid / 'script.json').write_text(json.dumps(draft), encoding='utf-8')
        return draft

    result = history._isolated_replay(project, 'demo_1', replay, generate)
    assert result['draft'] == draft
    assert (project / 'script.json').read_bytes() == b'old'


def test_generation_failure_does_not_touch_original(tmp_path):
    project = tmp_path / 'demo_1'
    project.mkdir()
    (project / 'script.json').write_bytes(b'approved')

    def generate(root, pid):
        (root / pid / 'script.json').write_bytes(b'partial draft')
        raise RuntimeError('accuracy failed')

    with pytest.raises(RuntimeError, match='accuracy failed'):
        history._isolated_replay(project, 'demo_1',
                                 lambda root, pid: {'steps_ok': 1, 'steps_failed': 0}, generate)
    assert (project / 'script.json').read_bytes() == b'approved'


def test_invalid_draft_is_rejected(tmp_path):
    project = tmp_path / 'demo_1'
    project.mkdir()

    def generate(root, pid):
        draft = {'status': 'approved', 'segments': []}
        (root / pid / 'script.json').write_text(json.dumps(draft), encoding='utf-8')
        return draft

    with pytest.raises(ValueError, match='draft script'):
        history._isolated_replay(project, 'demo_1',
                                 lambda root, pid: {'steps_ok': 1, 'steps_failed': 0}, generate)


def test_start_new_version_reports_blockers_without_writes(tmp_path, monkeypatch):
    project = tmp_path / 'demo_1'
    project.mkdir()
    (project / 'script.json').write_bytes(b'approved')
    monkeypatch.setattr(history.storage, 'project_path', lambda pid: project)
    message = history.start_new_version('demo_1')
    assert 'confirmation' in message.lower()
    assert 'irreversible' in message
    assert 'No snapshot' in message
    assert list(project.iterdir()) == [project / 'script.json']
    assert (project / 'script.json').read_bytes() == b'approved'
