"""Offline regression tests for action retry behavior in capture and replay."""
from types import SimpleNamespace

import pytest

import config
from core import capture


class FakePlaywright:
    def __enter__(self):
        page = SimpleNamespace(url='http://offline.invalid', video=None, add_init_script=lambda *_: None,
                               goto=lambda *a, **k: None,
                               screenshot=lambda **k: None)
        context = SimpleNamespace(new_page=lambda: page, close=lambda: None)
        browser = SimpleNamespace(new_context=lambda **k: context, close=lambda: None)
        return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **k: browser))

    def __exit__(self, *args):
        pass


@pytest.fixture
def setup_capture(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    steps = [{'step_id': 1, 'instruction': 'Submit', 'action': 'click',
              'target': 'Submit', 'value': None},
             {'step_id': 2, 'instruction': 'Next', 'action': 'click',
              'target': 'Next', 'value': None}]
    logs = []
    monkeypatch.setattr(capture.storage, 'read_project', lambda pid: {'app_url': 'http://offline.invalid'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda pid: steps)
    monkeypatch.setattr(capture.storage, 'project_path', lambda pid: tmp_path / pid)
    monkeypatch.setattr(capture.storage, 'write_steps', lambda *args: None)
    monkeypatch.setattr(capture.storage, 'write_action_log', lambda pid, log: logs.extend(log))
    monkeypatch.setattr(capture, 'sync_playwright', FakePlaywright)
    monkeypatch.setattr(capture, '_settle', lambda page: None)
    monkeypatch.setattr(capture, '_collect_page_elements', lambda page: [])
    return steps, logs


def test_replay_mismatch_does_not_repeat_action(setup_capture, monkeypatch):
    _, logs = setup_capture
    actions = []
    plans = []
    monkeypatch.setattr(capture, '_perform_action', lambda page, pos, plan, step: actions.append(plan['target']) or pos)
    monkeypatch.setattr(capture, 'verify_step', lambda *args: {'matches': False, 'reason': 'mismatch'})
    monkeypatch.setattr(capture, 'plan_step', lambda *args, **kwargs: plans.append(1) or {'action': 'click', 'target': 'Submit', 'value': None})
    result = capture.run_capture('demo', replay=True)
    assert actions == ['Submit']
    assert plans == []
    assert result['steps_failed'] == 1 and 'mismatch' in result['first_failure']
    assert len(logs) == 1 and logs[0]['status'] == 'failed'


@pytest.mark.parametrize('failure', ['action', 'settle', 'verification'])
def test_replay_stops_after_uncertain_failure(setup_capture, monkeypatch, failure):
    _, logs = setup_capture
    actions, plans = [], []

    def perform(page, pos, plan, step):
        actions.append(plan['target'])
        if failure == 'action':
            raise RuntimeError('uncertain action')
        return pos

    def settle(page):
        if failure == 'settle':
            raise RuntimeError('uncertain settle')

    def verify(*args):
        raise capture.LLMClientError('uncertain verification')

    monkeypatch.setattr(capture, '_perform_action', perform)
    monkeypatch.setattr(capture, '_settle', settle)
    monkeypatch.setattr(capture, 'verify_step', verify)
    monkeypatch.setattr(capture, 'plan_step', lambda *a, **k: plans.append(1))
    result = capture.run_capture('demo', replay=True)
    assert actions == ['Submit'] and plans == []
    assert result['steps_failed'] == 1 and 'uncertain' in result['first_failure']
    assert len(logs) == 1 and logs[0]['status'] == 'failed'


def test_normal_capture_still_replans_and_retries(setup_capture, monkeypatch):
    steps, logs = setup_capture
    del steps[1:]
    actions, plans, checks = [], [], []
    plan = {'action': 'click', 'target': 'Submit', 'value': None}
    monkeypatch.setattr(capture, 'plan_step', lambda *a, **k: plans.append(k.get('error')) or plan.copy())
    monkeypatch.setattr(capture, '_perform_action', lambda page, pos, plan, step: actions.append(plan['target']) or pos)
    def verify(*args):
        checks.append(1)
        return {'matches': len(checks) == 2, 'reason': 'mismatch'}
    monkeypatch.setattr(capture, 'verify_step', verify)
    result = capture.run_capture('demo', replay=False)
    assert actions == ['Submit', 'Submit']
    assert len(plans) == 2 and 'mismatch' in plans[1]
    assert result['steps_ok'] == 1 and logs[0]['status'] == 'ok'


def test_replay_missing_action_is_rejected_before_planning(setup_capture, monkeypatch):
    steps, logs = setup_capture
    del steps[0]['action']
    actions, plans = [], []
    monkeypatch.setattr(capture, 'plan_step', lambda *a, **k: plans.append(1))
    monkeypatch.setattr(capture, '_perform_action', lambda *a: actions.append(1))
    with pytest.raises(ValueError, match='missing or malformed stored action'):
        capture.run_capture('demo', replay=True)
    assert actions == [] and plans == [] and logs == []
