"""Replay must not expose saved demo credentials to web pages."""
from unittest.mock import Mock
import pytest
from core import capture


def test_replay_rejects_mixed_credential_placeholders_before_starting_browser(tmp_path, monkeypatch):
    monkeypatch.setattr(capture.storage, 'read_project', lambda _: {'app_url': 'https://safe.example'})
    monkeypatch.setattr(capture.storage, 'read_steps', lambda _: [
        {'action': 'type', 'target': '#password', 'value': 'prefix{{DEMO_PASSWORD}}'}])
    browser = Mock(side_effect=AssertionError('browser started'))
    monkeypatch.setattr(capture, 'sync_playwright', browser)
    with pytest.raises(ValueError, match='credential'):
        capture._run_capture_once('demo', replay=True)
    browser.assert_not_called()
