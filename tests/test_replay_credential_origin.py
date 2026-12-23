from types import SimpleNamespace

import pytest
from core import capture


def test_replay_stops_after_initial_cross_origin_redirect(tmp_path, monkeypatch):
    performed = []
    page = SimpleNamespace(url='https://other.example/', video=None, add_init_script=lambda *a: None,
                           goto=lambda *a, **k: None)
    context = SimpleNamespace(new_page=lambda: page, close=lambda: None)
    browser = SimpleNamespace(new_context=lambda **k: context, close=lambda: None)
    class Manager:
        def __enter__(self): return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **k: browser))
        def __exit__(self, *args): pass
    monkeypatch.setattr(capture, 'sync_playwright', Manager)
    monkeypatch.setattr(capture.storage, 'read_project', lambda _: {'app_url': 'https://example.com'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda _: [{'action': 'click', 'target': 'button'}])
    monkeypatch.setattr(capture.storage, 'project_path', lambda _: tmp_path)
    monkeypatch.setattr(capture.storage, 'write_steps', lambda *a: None)
    monkeypatch.setattr(capture.storage, 'write_action_log', lambda *a: None)
    monkeypatch.setattr(capture, '_perform_action', lambda *a: performed.append('clicked'))
    result = capture._run_capture_once('demo', replay=True)
    assert not performed and result['steps_failed'] == 1
    assert 'origin' in result['first_failure']


def test_replay_stops_after_action_redirect_before_verification(tmp_path, monkeypatch):
    checked = []
    page = SimpleNamespace(url='https://example.com/', video=None, add_init_script=lambda *a: None,
                           goto=lambda *a, **k: None)
    context = SimpleNamespace(new_page=lambda: page, close=lambda: None)
    browser = SimpleNamespace(new_context=lambda **k: context, close=lambda: None)
    class Manager:
        def __enter__(self): return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **k: browser))
        def __exit__(self, *args): pass
    monkeypatch.setattr(capture, 'sync_playwright', Manager)
    monkeypatch.setattr(capture.storage, 'read_project', lambda _: {'app_url': 'https://example.com'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda _: [{'action': 'click', 'target': 'button'}])
    monkeypatch.setattr(capture.storage, 'project_path', lambda _: tmp_path)
    monkeypatch.setattr(capture.storage, 'write_steps', lambda *a: None)
    monkeypatch.setattr(capture.storage, 'write_action_log', lambda *a: None)
    monkeypatch.setattr(capture, '_perform_action', lambda page, pos, *a: setattr(page, 'url', 'https://other.example/') or pos)
    monkeypatch.setattr(capture, '_settle', lambda *a: None)
    monkeypatch.setattr(capture, 'verify_step', lambda *a: checked.append(True))
    result = capture._run_capture_once('demo', replay=True)
    assert checked == [] and result['steps_failed'] == 1
    assert 'origin' in result['first_failure']


def test_cross_origin_navigation_rejected_before_browser(tmp_path, monkeypatch):
    monkeypatch.setattr(capture.storage, 'read_project', lambda _: {'app_url': 'https://example.com'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda _: [{'action': 'navigate', 'target': 'https://evil.example/login', 'value': None}])
    monkeypatch.setattr(capture, 'sync_playwright', lambda: pytest.fail('browser launched'))
    with pytest.raises(ValueError, match='origin'):
        capture.run_capture('demo', replay=True)


def test_redirect_after_focus_blocks_credential_typing(monkeypatch):
    typed = []
    page = SimpleNamespace(url='https://example.com/login', mouse=SimpleNamespace(click=lambda *a: setattr(page, 'url', 'https://evil.example/')), keyboard=SimpleNamespace(type=lambda *a, **k: typed.append(a)))
    monkeypatch.setattr(capture, '_interactive_box', lambda *a: {'x': 0, 'y': 0, 'width': 1, 'height': 1})
    monkeypatch.setattr(capture, '_smooth_move', lambda page, pos, x, y: pos)
    token = capture._replay_credential_origin.set(('https', 'example.com', 443))
    try:
        with pytest.raises(ValueError, match='origin'):
            capture._perform_action(page, (0, 0), {'action': 'type', 'target': 'field', 'value': '{{DEMO_PASSWORD}}'}, {})
    finally:
        capture._replay_credential_origin.reset(token)
    assert not typed


@pytest.mark.parametrize('url,expected', [
    ('https://EXAMPLE.com:443/path', ('https', 'example.com', 443)),
    ('http://example.com', ('http', 'example.com', 80)),
    ('https://example.com:444', ('https', 'example.com', 444)),
    ('http://[::1]:8080/', ('http', '::1', 8080)),
])
def test_origin_effective_port(url, expected):
    assert capture._url_origin(url) == expected


@pytest.mark.parametrize('target,allowed', [
    ('https://EXAMPLE.com:443/login', True),
    ('https://example.com:444/login', False),
    ('http://example.com/login', False),
    ('https://example.com.evil/login', False),
    ('https://example.com@evil/login', False),
])
def test_navigation_origin(target, allowed):
    steps = [{'action': 'navigate', 'target': target, 'value': None}]
    if allowed:
        capture.validate_replay_steps(steps, 'https://example.com')
    else:
        with pytest.raises(ValueError, match='origin'):
            capture.validate_replay_steps(steps, 'https://example.com')


def test_same_origin_credential_type(monkeypatch):
    typed = []
    page = SimpleNamespace(url='https://EXAMPLE.com:443/', mouse=SimpleNamespace(click=lambda *a: None), keyboard=SimpleNamespace(type=lambda value, **k: typed.append(value)))
    monkeypatch.setattr(capture.config, 'DEMO_USERNAME', 'test-user')
    monkeypatch.setattr(capture, '_interactive_box', lambda *a: {'x': 0, 'y': 0, 'width': 1, 'height': 1})
    monkeypatch.setattr(capture, '_smooth_move', lambda page, pos, x, y: pos)
    token = capture._replay_credential_origin.set(('https', 'example.com', 443))
    try:
        capture._perform_action(page, (0, 0), {'action': 'type', 'target': 'field', 'value': '{{DEMO_USERNAME}}'}, {})
    finally:
        capture._replay_credential_origin.reset(token)
    assert typed == ['test-user']


@pytest.mark.parametrize('destination,success', [('https://evil.example/', False), ('https://example.com:443/', True), ('https://example.com:444/', False)])
def test_initial_redirect_credential_replay(tmp_path, monkeypatch, destination, success):
    typed = []
    page = SimpleNamespace(url='about:blank', video=None, add_init_script=lambda *a: None,
                           screenshot=lambda **k: None, mouse=SimpleNamespace(click=lambda *a: None),
                           keyboard=SimpleNamespace(type=lambda value, **k: typed.append(value)))
    page.goto = lambda *a, **k: setattr(page, 'url', destination)
    context = SimpleNamespace(new_page=lambda: page, close=lambda: None)
    browser = SimpleNamespace(new_context=lambda **k: context, close=lambda: None)
    class Manager:
        def __enter__(self): return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **k: browser))
        def __exit__(self, *args): pass
    monkeypatch.setattr(capture, 'sync_playwright', Manager)
    monkeypatch.setattr(capture.storage, 'read_project', lambda _: {'app_url': 'https://example.com'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda _: [{'action': 'type', 'target': 'field', 'value': 'ordinary text'}])
    monkeypatch.setattr(capture.storage, 'project_path', lambda _: tmp_path)
    monkeypatch.setattr(capture.storage, 'write_steps', lambda *a: None)
    monkeypatch.setattr(capture.storage, 'write_action_log', lambda *a: None)
    monkeypatch.setattr(capture.config, 'DEMO_PASSWORD', 'secret')
    monkeypatch.setattr(capture, '_interactive_box', lambda *a: {'x': 0, 'y': 0, 'width': 1, 'height': 1})
    monkeypatch.setattr(capture, '_smooth_move', lambda page, pos, x, y: pos)
    monkeypatch.setattr(capture, '_settle', lambda page: None)
    monkeypatch.setattr(capture, 'verify_step', lambda *a: {'matches': True})
    result = capture._run_capture_once('demo', replay=True)
    assert typed == (['ordinary text'] if success else [])
    assert result['steps_ok'] == int(success)
    if not success:
        assert 'origin' in result['first_failure']
