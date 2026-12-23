"""Replay preflight rejects invalid stored actions before browser side effects."""
from unittest.mock import MagicMock, Mock
from types import SimpleNamespace

import pytest

from core import capture


@pytest.mark.parametrize('bad_step', [
    {}, {'action': None}, {'action': ''}, {'action': 'CLICK', 'target': 'x'},
    {'action': 'unknown', 'target': 'x'}, {'action': []},
    {'action': 'click'}, {'action': 'navigate', 'target': '  '},
    {'action': 'type', 'value': 'hello'}, {'action': 'select', 'target': 'x'},
    {'action': 'type', 'target': 'x', 'value': 123},
    {'action': 'click', 'target': 123}, {'action': 'wait', 'value': []},
    None,
])
def test_invalid_later_replay_step_rejected_before_browser(tmp_path, monkeypatch, bad_step):
    monkeypatch.setattr(capture.storage, 'read_project', lambda _: {'app_url': 'http://offline.invalid'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda _: [
        {'action': 'click', 'target': 'Submit', 'value': None}, bad_step])
    monkeypatch.setattr(capture.storage, 'project_path', lambda _: tmp_path / 'demo')
    browser = Mock(side_effect=AssertionError('browser started'))
    planner = Mock(side_effect=AssertionError('planner called'))
    monkeypatch.setattr(capture, 'sync_playwright', browser)
    monkeypatch.setattr(capture, 'plan_step', planner)
    with pytest.raises(ValueError, match='[Rr]eplay'):
        capture._run_capture_once('demo', replay=True)
    browser.assert_not_called()
    planner.assert_not_called()
    assert not (tmp_path / 'demo').exists()


@pytest.mark.parametrize('stored', [
    {'action': 'wait', 'target': None, 'value': None},
    {'action': 'type', 'target': 'label=Search', 'value': 'query'},
    {'action': 'select', 'target': 'label=Choice', 'value': 'Option'},
    {'action': 'navigate', 'target': 'http://offline.invalid', 'value': None},
])
def test_valid_replay_uses_exact_stored_action(tmp_path, monkeypatch, stored, capsys):
    monkeypatch.setattr(capture.storage, 'read_project', lambda _: {'app_url': 'http://offline.invalid'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda _: [stored.copy()])
    monkeypatch.setattr(capture.storage, 'project_path', lambda _: tmp_path / 'demo')
    monkeypatch.setattr(capture.storage, 'write_steps', Mock())
    monkeypatch.setattr(capture.storage, 'write_action_log', Mock())
    page = SimpleNamespace(url='http://offline.invalid', video=None, add_init_script=Mock(), goto=Mock(), screenshot=Mock())
    context = SimpleNamespace(new_page=lambda: page, close=Mock())
    browser = SimpleNamespace(new_context=lambda **kw: context, close=Mock())
    manager = MagicMock()
    manager.__enter__ = Mock(return_value=SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kw: browser)))
    manager.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(capture, 'sync_playwright', lambda: manager)
    planner = Mock(side_effect=AssertionError('planner called'))
    monkeypatch.setattr(capture, 'plan_step', planner)
    perform = Mock(side_effect=lambda page, pos, plan, step: pos)
    monkeypatch.setattr(capture, '_perform_action', perform)
    monkeypatch.setattr(capture, '_settle', Mock())
    monkeypatch.setattr(capture, 'verify_step', lambda *args: {'matches': True})
    assert capture._run_capture_once('demo', replay=True)['steps_ok'] == 1
    assert perform.call_args.args[2] == stored
    if stored.get('value'):
        assert stored['value'] not in capsys.readouterr().out
    planner.assert_not_called()
