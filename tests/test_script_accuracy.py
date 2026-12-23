"""Regression tests: the accuracy checker must never treat "false" as true.

Phase 5 bug: _check_one converted the model's answer with
bool(reply["supported"]), and Python treats any non-empty string as truthy,
so the string "false" (which models sometimes return instead of a JSON
Boolean) was saved as supported=true. The same truthiness conversion was
repeated when storing the result on the segment.

These tests use mocked model replies and a temporary DATA_DIR - no class
endpoints, no Chroma - and pin the required behaviour for both
check_accuracy() and rewrite_segment():

- JSON true/false and the strings "true"/"false" (whitespace/case
  normalized) are accepted.
- Missing, null, numeric or unrecognized "supported" values are invalid
  responses: the segment becomes unsupported with a reason, never silently
  supported.
- "supported" is saved to script.json as a real JSON Boolean, and a "false"
  segment shows up in the unsupported list.
"""

import json

import pytest

import config
from core import llm_client, script_engine

PROJECT = "accuracy_regression"


class FakeChat:
    """A queue of canned llm_client.chat replies, in call order."""

    def __init__(self, *replies):
        self._replies = list(replies)
        self.calls = []

    def __call__(self, messages, json_mode=False):
        self.calls.append({"messages": messages, "json_mode": json_mode})
        if not self._replies:
            raise AssertionError("llm_client.chat called more times than mocked replies")
        return self._replies.pop(0)

    @classmethod
    def one(cls, reply):
        return cls(reply)


def _make_project(tmp_path, monkeypatch, segment_override=None):
    """Point DATA_DIR at a temp dir and write script/steps/brief fixtures."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    segment = {
        "segment_id": 1,
        "step_id": "step_1",
        "start_s": 0.0,
        "end_s": 12.5,
        "narration": "Tasklane tracks every task on one shared board.",
        "sources": ["docs/product_spec.md#chunk_1"],
        "supported": True,
        "support_reason": "",
        "approved": False,
    }
    if segment_override:
        segment.update(segment_override)
    project_dir = tmp_path / PROJECT
    project_dir.mkdir(parents=True)
    files = {
        "script": {
            "audience": "executive",
            "preset": "full_walkthrough",
            "status": "draft",
            "segments": [segment],
        },
        "steps": [
            {"step_id": "step_1", "instruction": "Open the task board",
             "expected_screen": "Board view"}
        ],
        "brief": {"audience": "executive", "preset": "full_walkthrough",
                  "goal": "Show how Tasklane keeps a team organized",
                  "tone": "confident"},
    }
    for name, data in files.items():
        (project_dir / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    return project_dir


def _fake_chunk_texts(project_id, labels):
    return {label: "Tasklane tracks every task on one shared board."
            for label in labels}


def _fake_retrieve(project_id, step):
    return [{"source": "docs/product_spec.md#chunk_1",
             "text": "Tasklane tracks every task on one shared board."}]


def _read_saved(project_id=PROJECT):
    return json.loads(
        (config.DATA_DIR / project_id / "script.json").read_text(encoding="utf-8")
    )


# ---------------------------------------------------------------------------
# _check_one: value handling
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    (True, True),
    (False, False),
    ("true", True),
    ("false", False),
    (" FALSE ", False),
    ("  True  ", True),
])
def test_check_one_accepts_booleans_and_true_false_strings(monkeypatch, raw, expected):
    fake = FakeChat.one({"supported": raw, "reason": "not backed by the docs"})
    monkeypatch.setattr(llm_client, "chat", fake)
    result = script_engine._check_one(
        1, "Narration text.", {"docs/product_spec.md#chunk_1": "doc text"}
    )
    assert result["supported"] is expected
    # The shared format: reason is empty exactly when supported is true.
    assert result["reason"] == ("" if expected else "not backed by the docs")


@pytest.mark.parametrize("bad", [None, 0, 1, 3.14, "yes", " maybe ", "", [], {}])
def test_check_one_rejects_non_boolean_values(monkeypatch, bad):
    fake = FakeChat.one({"supported": bad, "reason": "whatever"})
    monkeypatch.setattr(llm_client, "chat", fake)
    with pytest.raises(ValueError):
        script_engine._check_one(1, "Narration text.", {"c.md#c": "doc text"})


def test_check_one_rejects_missing_supported_key(monkeypatch):
    fake = FakeChat.one({"reason": "no verdict at all"})
    monkeypatch.setattr(llm_client, "chat", fake)
    with pytest.raises(ValueError):
        script_engine._check_one(1, "Narration text.", {"c.md#c": "doc text"})


# ---------------------------------------------------------------------------
# check_accuracy: saved values, unsupported list, JSON types
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    (True, True),
    (False, False),
    ("true", True),
    ("false", False),
    (" FALSE ", False),
])
def test_check_accuracy_saves_supported_as_real_json_boolean(
    tmp_path, monkeypatch, raw, expected
):
    _make_project(tmp_path, monkeypatch)
    fake = FakeChat.one({"supported": raw, "reason": "claims a 73% guarantee"})
    monkeypatch.setattr(script_engine, "_chunk_texts", _fake_chunk_texts)
    monkeypatch.setattr(llm_client, "chat", fake)

    unsupported = script_engine.check_accuracy(PROJECT)

    assert fake.calls and fake.calls[0]["json_mode"] is True
    seg = _read_saved()["segments"][0]
    # A real JSON Boolean, not a string and not a truthy accident.
    assert seg["supported"] is expected
    if expected:
        assert unsupported == []
        assert seg["support_reason"] == ""
    else:
        assert unsupported == [{"segment_id": 1, "reason": "claims a 73% guarantee"}]
        assert seg["support_reason"] == "claims a 73% guarantee"


@pytest.mark.parametrize("bad", [None, 1, 0, "yes", " maybe "])
def test_check_accuracy_invalid_supported_becomes_unsupported(
    tmp_path, monkeypatch, bad
):
    _make_project(tmp_path, monkeypatch)
    fake = FakeChat.one({"supported": bad, "reason": "ignored"})
    monkeypatch.setattr(script_engine, "_chunk_texts", _fake_chunk_texts)
    monkeypatch.setattr(llm_client, "chat", fake)

    unsupported = script_engine.check_accuracy(PROJECT)

    seg = _read_saved()["segments"][0]
    assert seg["supported"] is False  # never silently true
    assert len(unsupported) == 1 and unsupported[0]["segment_id"] == 1
    assert "could not be completed" in seg["support_reason"]


def test_check_accuracy_missing_supported_key_becomes_unsupported(
    tmp_path, monkeypatch
):
    _make_project(tmp_path, monkeypatch)
    fake = FakeChat.one({"reason": "no verdict"})
    monkeypatch.setattr(script_engine, "_chunk_texts", _fake_chunk_texts)
    monkeypatch.setattr(llm_client, "chat", fake)

    unsupported = script_engine.check_accuracy(PROJECT)

    seg = _read_saved()["segments"][0]
    assert seg["supported"] is False
    assert len(unsupported) == 1 and unsupported[0]["segment_id"] == 1
    assert "could not be completed" in seg["support_reason"]


# ---------------------------------------------------------------------------
# rewrite_segment: accuracy is re-checked after a rewrite
# ---------------------------------------------------------------------------

def test_rewrite_segment_false_verdict_is_saved_unsupported(tmp_path, monkeypatch):
    _make_project(tmp_path, monkeypatch)
    fake = FakeChat(
        # 1st call: the rewrite itself.
        {"segment_id": 1,
         "narration": "Tasklane keeps every task on one shared board.",
         "sources": ["docs/product_spec.md#chunk_1"]},
        # 2nd call: the accuracy re-check answers with the string "false".
        {"supported": "false", "reason": "still repeats the 73% claim"},
    )
    monkeypatch.setattr(script_engine, "_chunk_texts", _fake_chunk_texts)
    monkeypatch.setattr(script_engine.rag, "retrieve_for_step", _fake_retrieve)
    monkeypatch.setattr(llm_client, "chat", fake)

    seg = script_engine.rewrite_segment(PROJECT, 1, "make it shorter")

    assert seg["supported"] is False
    assert seg["support_reason"] == "still repeats the 73% claim"
    assert seg["approved"] is False
    saved = _read_saved()
    assert saved["status"] == "draft"
    assert saved["segments"][0]["supported"] is False  # real JSON Boolean
    # The rewritten segment is reported as unsupported by a re-check.
    fake2 = FakeChat.one({"supported": "false", "reason": "still repeats the 73% claim"})
    monkeypatch.setattr(llm_client, "chat", fake2)
    unsupported = script_engine.check_accuracy(PROJECT)
    assert unsupported == [{"segment_id": 1, "reason": "still repeats the 73% claim"}]


def test_rewrite_segment_true_string_verdict_stays_supported(tmp_path, monkeypatch):
    _make_project(tmp_path, monkeypatch)
    fake = FakeChat(
        {"segment_id": 1,
         "narration": "Tasklane keeps every task on one shared board.",
         "sources": ["docs/product_spec.md#chunk_1"]},
        {"supported": " TRUE ", "reason": ""},
    )
    monkeypatch.setattr(script_engine, "_chunk_texts", _fake_chunk_texts)
    monkeypatch.setattr(script_engine.rag, "retrieve_for_step", _fake_retrieve)
    monkeypatch.setattr(llm_client, "chat", fake)

    seg = script_engine.rewrite_segment(PROJECT, 1, "make it shorter")

    assert seg["supported"] is True
    assert seg["support_reason"] == ""
    assert _read_saved()["segments"][0]["supported"] is True


def test_rewrite_segment_malformed_verdict_becomes_unsupported(tmp_path, monkeypatch):
    _make_project(tmp_path, monkeypatch)
    fake = FakeChat(
        {"segment_id": 1,
         "narration": "Tasklane keeps every task on one shared board.",
         "sources": ["docs/product_spec.md#chunk_1"]},
        {"supported": None, "reason": ""},
    )
    monkeypatch.setattr(script_engine, "_chunk_texts", _fake_chunk_texts)
    monkeypatch.setattr(script_engine.rag, "retrieve_for_step", _fake_retrieve)
    monkeypatch.setattr(llm_client, "chat", fake)

    seg = script_engine.rewrite_segment(PROJECT, 1, "make it shorter")

    assert seg["supported"] is False
    assert "could not be completed" in seg["support_reason"]
    assert _read_saved()["segments"][0]["supported"] is False
