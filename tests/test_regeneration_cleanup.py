import json
import pytest
from core import history


@pytest.fixture(autouse=True)
def documents_ready(monkeypatch):
    """Treat the documentation index as current so no embeddings are requested."""
    from core import rag
    monkeypatch.setattr(rag, 'ensure_index', lambda project_id: False)


def test_failed_worker_removes_unpublished_private_stage(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    p = tmp_path / 'demo'
    p.mkdir()
    (p / 'steps.json').write_text(json.dumps([{'step_id': 1}]))
    (p / 'brief.json').write_text('{}')
    monkeypatch.setattr(history, '_experimental_regeneration_ready', lambda _: (True, 'ready'))
    monkeypatch.setattr(history, 'save_version', lambda _: 1)
    def fail(*args):
        raise RuntimeError('synthetic worker failure')
    monkeypatch.setattr(history, '_run_replay_worker', fail)
    with pytest.raises(RuntimeError, match='synthetic worker failure'):
        history._experimental_start_new_version('demo')
    assert not list(tmp_path.glob('.regeneration-*'))
    assert json.loads((p / 'steps.json').read_text()) == [{'step_id': 1}]
