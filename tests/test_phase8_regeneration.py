"""Regeneration must reject missing prerequisites and require consent."""
import pytest
from core import history


def test_confirmation_required_before_any_replay(monkeypatch):
    monkeypatch.setattr(history, '_project', lambda project_id: (_ for _ in ()).throw(AssertionError('accessed project')))
    result = history.start_new_version('demo', confirm_external_actions=False)
    assert 'confirm' in result.lower()


def test_regeneration_readiness_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(history, '_project', lambda project_id: tmp_path)
    ready, reason = history.regeneration_ready('demo')
    assert ready is False
    assert reason


def test_confirmed_request_rejects_invalid_prerequisites(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    project = tmp_path / 'demo'
    project.mkdir()
    monkeypatch.setattr(history, '_experimental_regeneration_ready', lambda pid: (False, 'Unsafe replay'))
    with pytest.raises(ValueError, match='Unsafe replay'):
        history.start_new_version('demo', confirm_external_actions=True)
    assert list(project.iterdir()) == []
