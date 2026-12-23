"""Replay must validate the staged knowledge index before browser actions."""
import pytest
from core import replay_worker, rag, capture


def test_missing_index_stops_before_capture(monkeypatch):
    calls = []
    def missing(_):
        calls.append('index')
        raise ValueError('missing index')
    monkeypatch.setattr(rag, '_open_index', missing)
    monkeypatch.setattr(capture, 'run_capture', lambda *a, **k: calls.append('capture'))
    with pytest.raises(ValueError, match='missing index'):
        replay_worker.main('demo')
    assert calls == ['index']
