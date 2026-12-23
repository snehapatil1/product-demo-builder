"""Background writers must respect the regeneration project lock."""
from concurrent.futures import ThreadPoolExecutor

import pytest

import config
from core import rag, tts
from core.project_lock import project_lock


@pytest.mark.parametrize("module,operation,hook", [
    (rag, "build_index", "project_path"),
    (tts, "make_voiceover", "read_script"),
])
def test_writer_refuses_busy_project_but_other_projects_remain_independent(
    tmp_path, monkeypatch, module, operation, hook
):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    reached = []

    def stop_at_first_operation(project_id):
        reached.append(project_id)
        raise LookupError("entered writer")

    monkeypatch.setattr(module.storage, hook, stop_at_first_operation)
    writer = getattr(module, operation)
    with project_lock("busy"):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(RuntimeError, match="busy"):
                pool.submit(writer, "busy").result(timeout=5)
            with pytest.raises(LookupError, match="entered writer"):
                pool.submit(writer, "other").result(timeout=5)
    assert reached == ["other"]


def test_retrieve_refuses_busy_project_before_opening_index(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(rag, '_open_index', lambda _: (_ for _ in ()).throw(LookupError('index opened')))
    with project_lock('busy'):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pytest.raises(RuntimeError, match='busy'):
                pool.submit(rag.retrieve, 'busy', 'query').result(timeout=5)


def test_writer_lock_is_reentrant_for_regeneration(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tts.storage, "read_script", lambda _: {"segments": []})
    with project_lock("same"):
        with pytest.raises(ValueError, match="no segments"):
            tts.make_voiceover("same")
