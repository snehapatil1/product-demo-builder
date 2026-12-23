"""Public regeneration API must enforce consent and execute the verified path."""
from core import history


def test_missing_ffprobe_fails_before_project_access(monkeypatch):
    monkeypatch.setattr(history.shutil, 'which', lambda name: None)
    monkeypatch.setattr(history, '_project', lambda pid: (_ for _ in ()).throw(AssertionError('project accessed')))
    ready, reason = history.regeneration_ready('demo')
    assert ready is False
    assert 'ffprobe' in reason.lower()


def test_public_readiness_uses_project_safety_checks(monkeypatch):
    monkeypatch.setattr(history, '_experimental_regeneration_ready', lambda pid: (True, f'ready: {pid}'))
    assert history.regeneration_ready('demo') == (True, 'ready: demo')


def test_public_start_requires_confirmation_before_any_work(monkeypatch):
    calls = []
    monkeypatch.setattr(history, '_experimental_start_new_version', lambda pid: calls.append(pid))
    assert 'confirmation' in history.start_new_version('demo').lower()
    assert calls == []


def test_public_confirmed_start_runs_staged_transaction(monkeypatch):
    calls = []
    monkeypatch.setattr(history, '_experimental_start_new_version', lambda pid: calls.append(pid) or 'done')
    assert history.start_new_version('demo', confirm_external_actions=True) == 'done'
    assert calls == ['demo']
