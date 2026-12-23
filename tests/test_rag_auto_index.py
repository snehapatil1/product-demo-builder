"""The documentation index is built automatically and kept in step with docs/."""
import hashlib

import pytest

import config
from core import llm_client, rag, script_engine, storage

PROJECT = "auto_index_demo"


class CountingEmbedder:
    """Deterministic stand-in for llm_client.embed that counts its calls."""

    def __init__(self):
        self.calls = 0

    def __call__(self, texts):
        self.calls += 1
        vectors = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vectors.append([byte / 255.0 + 0.01 for byte in digest[:16]])
        return vectors


@pytest.fixture
def embedder(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    storage.create_project(PROJECT)
    fake = CountingEmbedder()
    monkeypatch.setattr(llm_client, "embed", fake)
    return fake


def _docs_dir():
    return storage.project_path(PROJECT) / "docs"


def _write_doc(name, text):
    (_docs_dir() / name).write_text(text, encoding="utf-8")


def _build_count(monkeypatch):
    """Wrap rag.build_index and return the list that records each build."""
    builds = []
    original = rag.build_index

    def counting_build(project_id):
        builds.append(project_id)
        return original(project_id)

    monkeypatch.setattr(rag, "build_index", counting_build)
    return builds


def _sources():
    return {result["source"] for result in rag.retrieve(PROJECT, "tasks", k=10)}


def test_missing_index_is_built_automatically(embedder):
    _write_doc("guide.md", "# Guide\n\nCreate a task from the Tasks page.")
    assert not (storage.project_path(PROJECT) / "chroma").exists()

    results = rag.retrieve(PROJECT, "create a task", k=4)

    assert [result["source"] for result in results] == ["guide.md#chunk_1"]
    assert embedder.calls >= 2  # one call to build the index, one for the query


def test_ensure_index_reports_build_then_no_build(embedder):
    _write_doc("guide.md", "# Guide\n\nCreate a task from the Tasks page.")
    assert rag.ensure_index(PROJECT) is True
    assert rag.ensure_index(PROJECT) is False


def test_unchanged_documents_do_not_rebuild(embedder, monkeypatch):
    _write_doc("guide.md", "# Guide\n\nCreate a task from the Tasks page.")
    rag.ensure_index(PROJECT)
    builds = _build_count(monkeypatch)
    calls_before = embedder.calls

    rag.retrieve(PROJECT, "create a task")
    rag.retrieve(PROJECT, "assign a task")
    # Rewriting the same bytes changes the modified time but not the contents.
    _write_doc("guide.md", "# Guide\n\nCreate a task from the Tasks page.")
    rag.retrieve(PROJECT, "create a task")

    assert builds == []
    assert embedder.calls == calls_before + 3  # only the three queries


@pytest.mark.parametrize("change", ["added", "removed", "renamed", "edited"])
def test_changed_documents_trigger_rebuild(embedder, monkeypatch, change):
    _write_doc("guide.md", "# Guide\n\nCreate a task from the Tasks page.")
    _write_doc("notes.txt", "Tasks can be assigned to a teammate.")
    rag.ensure_index(PROJECT)
    assert _sources() == {"guide.md#chunk_1", "notes.txt#chunk_1"}
    builds = _build_count(monkeypatch)

    if change == "added":
        _write_doc("faq.md", "Tasks can have a due date.")
        expected = {"guide.md#chunk_1", "notes.txt#chunk_1", "faq.md#chunk_1"}
    elif change == "removed":
        (_docs_dir() / "notes.txt").unlink()
        expected = {"guide.md#chunk_1"}
    elif change == "renamed":
        (_docs_dir() / "notes.txt").rename(_docs_dir() / "team_notes.txt")
        expected = {"guide.md#chunk_1", "team_notes.txt#chunk_1"}
    else:
        _write_doc("notes.txt", "Tasks can be assigned to two teammates at once.")
        expected = {"guide.md#chunk_1", "notes.txt#chunk_1"}

    assert _sources() == expected
    assert builds == [PROJECT]
    if change == "edited":
        texts = {result["text"] for result in rag.retrieve(PROJECT, "tasks", k=10)}
        assert "Tasks can be assigned to two teammates at once." in texts


def test_unsupported_files_are_ignored_by_change_detection(embedder, monkeypatch):
    _write_doc("guide.md", "# Guide\n\nCreate a task from the Tasks page.")
    rag.ensure_index(PROJECT)
    builds = _build_count(monkeypatch)
    (_docs_dir() / "picture.png").write_bytes(b"not a document")
    assert rag.ensure_index(PROJECT) is False
    assert builds == []


def _assert_plain(message):
    lowered = message.lower()
    for forbidden in ("knowledge base", "build_index", "python", "docs/", "chroma", "/"):
        assert forbidden not in lowered, f"{forbidden!r} found in {message!r}"


def test_no_documents_gives_plain_message(embedder):
    with pytest.raises(ValueError) as caught:
        rag.ensure_index(PROJECT)
    assert str(caught.value) == "Add at least one document on the Setup screen before writing the script."
    _assert_plain(str(caught.value))
    assert embedder.calls == 0


def test_no_docs_folder_gives_plain_message(embedder):
    _docs_dir().rmdir()
    for call in (rag.ensure_index, rag.build_index, lambda pid: rag.retrieve(pid, "tasks")):
        with pytest.raises(ValueError) as caught:
            call(PROJECT)
        assert str(caught.value) == rag.NO_DOCS_MESSAGE
        _assert_plain(str(caught.value))


def test_write_script_with_no_documents_gives_plain_message(embedder):
    storage.write_json(PROJECT, "brief", {
        "audience": "new_user", "preset": "website_3min", "goal": "Show tasks", "tone": "friendly",
    })
    storage.write_json(PROJECT, "steps", [
        {"step_id": 1, "instruction": "Open the Tasks page", "expected_screen": "The task list"},
    ])
    storage.write_json(PROJECT, "action_log", [
        {"step_id": 1, "status": "ok", "start_s": 0.0, "end_s": 2.0,
         "screenshot": "screens/step_01.png"},
    ])
    with pytest.raises(ValueError) as caught:
        script_engine.write_script(PROJECT)
    assert str(caught.value) == rag.NO_DOCS_MESSAGE
    _assert_plain(str(caught.value))


def test_documents_without_text_give_plain_message(embedder):
    _write_doc("empty.md", "   \n\n   ")
    with pytest.raises(ValueError) as caught:
        rag.ensure_index(PROJECT)
    assert str(caught.value) == rag.NO_TEXT_MESSAGE
    _assert_plain(str(caught.value))


def test_review_write_script_shows_plain_no_documents_message(embedder, monkeypatch):
    import sys
    from pathlib import Path
    from types import ModuleType
    from streamlit.testing.v1 import AppTest

    page = Path(__file__).resolve().parents[1] / "pages" / "2_Review.py"
    storage.write_json(PROJECT, "project", {"demo_name": "Auto index"})
    storage.write_json(PROJECT, "steps", [{"step_id": 1, "instruction": "Open the Tasks page"}])
    written = []
    engine = ModuleType("core.script_engine")
    engine.write_script = lambda project_id, audience=None: written.append(project_id) or {}
    monkeypatch.setitem(sys.modules, "core.script_engine", engine)
    monkeypatch.setattr("core.script_engine", engine, raising=False)

    app = AppTest.from_file(str(page), default_timeout=20).run()
    app.selectbox(key="review_choice").select(PROJECT).run()
    app.button(key="review_write").click().run()

    errors = [element.value for element in app.error]
    assert any(rag.NO_DOCS_MESSAGE in message for message in errors), errors
    for message in errors:
        _assert_plain(message)
    assert written == []


def test_accuracy_lookup_builds_missing_index(embedder):
    _write_doc("guide.md", "# Guide\n\nCreate a task from the Tasks page.")
    texts = script_engine._chunk_texts(PROJECT, ["guide.md#chunk_1"])
    assert texts == {"guide.md#chunk_1": "# Guide\n\nCreate a task from the Tasks page."}
