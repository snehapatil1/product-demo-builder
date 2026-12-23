"""Focused Output page tests with isolated project directories."""
from pathlib import Path

import config
from core import history, storage
from streamlit.testing.v1 import AppTest
import pytest


@pytest.fixture
def projects(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    for pid in ("alpha", "beta"):
        storage.create_project(pid)
        storage.write_project(pid, {"demo_name": pid.title()})
        storage.write_brief(pid, {"preset": "website_3min"})
    return tmp_path


PAGE = Path(__file__).resolve().parents[1] / "pages" / "3_Output.py"


def make_render(project, preset="social_60s", video=b"first", audience="Rendered users"):
    import hashlib, json
    output = project / "output"
    script = json.dumps({"audience": audience, "status": "approved"}).encode()
    (project / "script.json").write_bytes(script)
    v = f"demo_{preset}.mp4"
    c = f"captions_{preset}.srt"
    (output / v).write_bytes(video)
    (output / c).write_bytes(b"captions " + preset.encode())
    digest = lambda data: hashlib.sha256(data).hexdigest()
    record = {"video": v, "captions": c, "video_sha256": digest(video), "captions_sha256": digest((output / c).read_bytes()), "script_sha256": digest(script), "audience": audience, "duration_s": 2}
    (output / "render_manifest.json").write_text(json.dumps({"schema_version": 1, "presets": {preset: record}}), encoding="utf8")
    return output / v


def test_empty_projects_shows_guidance(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert any("No projects" in item.value for item in app.info)


def test_project_picker_presets_and_missing_exports(projects):
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert len(app.selectbox[0].options) == 2
    app.selectbox[0].select("alpha").run(timeout=20)
    assert not app.exception
    text = " ".join(x.value for x in app.caption)
    assert "Current project files" in text
    assert any(x.value == "No video yet. Approve the script on the Review screen and build the video." for x in app.info)
    assert next(b for b in app.button if b.label == "Save This Version").disabled
    assert next(b for b in app.button if b.label == "Create New Version").disabled


def test_current_and_version_exports_and_save(projects, monkeypatch):
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"12.34"},"streams":[{"codec_type":"video"}]}', ''))
    ui_probe = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}', "") if "-show_streams" in args else ui_probe(args, **kw))
    output = projects / "beta" / "output"
    make_render(projects / "beta", video=b"video data")
    for n in (1, 3, 2):
        folder = output / "versions" / f"v{n}"
        folder.mkdir(parents=True)
        (folder / "demo.mp4").write_bytes(f"video {n}".encode())
    called = []
    monkeypatch.setattr(history, "list_versions", lambda pid: [
        {"version": n, "created_at": "2026-01-01", "audience": "users", "preset": "website_3min", "files": ["demo.mp4"]}
        for n in (1, 3, 2)], raising=False)
    monkeypatch.setattr(history, "save_version", lambda pid: called.append(pid) or 4, raising=False)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert app.selectbox[0].value == "beta"
    assert len(app.get("popover")) == 3
    assert len(app.get("video")) == 1
    assert len(app.get("download_button")) == 5
    assert any("12.3 seconds" in x.value and "Duration" in x.value for x in app.markdown)
    next(b for b in app.button if b.label == "Save This Version").click().run(timeout=20)
    assert not app.exception
    assert called == ["beta"]
    assert (output / "demo_social_60s.mp4").read_bytes() == b"video data"
    assert any("Version 4 is available" in x.value for x in app.success)


def test_duration_is_from_ffprobe(projects, monkeypatch):
    import subprocess
    output = projects / "beta" / "output"
    (output / "demo.mp4").write_bytes(b"video data")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"12.34"},"streams":[{"codec_type":"video"}]}', ''))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert any("12.3 seconds" in x.value and "Duration" in x.value for x in app.markdown)


def test_real_history_save_preserves_prior_version(projects, monkeypatch):
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ''))
    ui_probe = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}', "") if "-show_streams" in args else ui_probe(args, **kw))
    output = make_render(projects / "beta")
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    next(b for b in app.button if b.label == "Save This Version").click().run(timeout=20)
    assert not app.exception
    make_render(projects / "beta", video=b"second")
    app.run(timeout=20)
    next(b for b in app.button if b.label == "Save This Version").click().run(timeout=20)
    assert not app.exception
    assert len(app.get("popover")) == 2
    assert (projects / "beta" / "output" / "versions" / "v1" / "demo_social_60s.mp4").read_bytes() == b"first"
    assert (projects / "beta" / "output" / "versions" / "v2" / "demo_social_60s.mp4").read_bytes() == b"second"
    assert output.read_bytes() == b"second"


def test_repeated_save_is_disabled_until_current_files_change(projects, monkeypatch):
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ''))
    ui_probe = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}', "") if "-show_streams" in args else ui_probe(args, **kw))
    output = make_render(projects / "beta")
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    button = next(b for b in app.button if b.label == "Save This Version")
    button.click().run(timeout=20)
    assert next(b for b in app.button if b.label == "Save This Version").disabled
    assert len(history.list_versions("beta")) == 1
    make_render(projects / "beta", video=b"changed")
    app.run(timeout=20)
    assert not next(b for b in app.button if b.label == "Save This Version").disabled
    next(b for b in app.button if b.label == "Save This Version").click().run(timeout=20)
    assert len(history.list_versions("beta")) == 2



def test_invalid_and_unavailable_video_are_distinct(projects, monkeypatch):
    import subprocess
    (projects / "beta" / "output" / "demo.mp4").write_bytes(b"broken")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 1, "", "bad"))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception and not app.get("video")
    assert any("not a valid playable MP4" in x.value for x in app.error)
    assert next(b for b in app.button if b.label == "Save This Version").disabled
    def unavailable(*args, **kwargs):
        raise FileNotFoundError("ffprobe")
    monkeypatch.setattr(subprocess, "run", unavailable)
    import streamlit as st
    st.cache_data.clear()
    app.run(timeout=20)
    assert not app.exception and not app.get("video")
    assert any("Cannot validate" in x.value for x in app.warning)
    assert not app.error


def test_history_metadata_and_bad_entries(projects, monkeypatch):
    monkeypatch.setattr(history, "list_versions", lambda pid: [None, {"version": "oops"}, {"version": 2, "created_at": "2026-01-01", "audience": "buyers", "preset": "social_60s"}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    row = next(x.value for x in app.markdown if 'class="history-meta' in x.value)
    assert "Jan 01, 2026" in row and "0 videos" in row
    assert "buyers" not in row and "Social" not in row
    assert any("invalid history" in x.value for x in app.warning)


def test_new_version_stays_disabled_until_safe_replay_exists(projects, monkeypatch):
    from core import script_engine, capture
    monkeypatch.setattr(script_engine, "write_script", lambda pid: None, raising=False)
    monkeypatch.setattr(capture, "run_capture", lambda *a, **k: None)
    calls = []
    monkeypatch.setattr(history, "start_new_version", lambda pid: calls.append(pid) or "New version ready. Review and approve the script on the Review screen.")
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert next(b for b in app.button if b.label == "Create New Version").disabled
    assert not calls and not app.exception
    assert any("safe replay and rollback" in item.value for item in app.warning)


def test_project_root_captions_are_available(projects):
    (projects / "beta" / "captions.srt").write_text("root captions", encoding="utf8")
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert len(app.get("download_button")) == 0


def test_untracked_caption_formats_are_not_offered(projects):
    (projects / "beta" / "output" / "other.vtt").write_text("not snapshotted", encoding="utf8")
    (projects / "beta" / "output" / "other.srt").write_text("not snapshotted", encoding="utf8")
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert len(app.get("download_button")) == 0


def test_preview_and_version_history_share_workspace(projects, monkeypatch):
    import subprocess
    (projects / "beta" / "output" / "demo.mp4").write_bytes(b"video")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ''))
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    columns = app.get("column")
    assert any(column.get("video") for column in columns)
    assert any(any(select.label == "Version" for select in column.get("selectbox")) for column in columns)
    assert app.get("popover")


def test_version_and_preset_selection_updates_preview(projects, monkeypatch):
    import subprocess
    output = projects / "beta" / "output"
    (output / "social_60s.mp4").write_bytes(b"current-social")
    (output / "website_3min.mp4").write_bytes(b"current-website")
    old = output / "versions" / "v1"
    old.mkdir(parents=True)
    (old / "full_walkthrough.mp4").write_bytes(b"old-full")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ''))
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1, "created_at": "2026-01-01"}] if pid == "beta" else [])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    version = next(x for x in app.selectbox if x.label == "Version")
    version.select(1).run(timeout=20)
    assert not app.exception
    assert next(x for x in app.selectbox if x.label == "Export Preset").value == "full_walkthrough.mp4"
    assert len(app.get("video")) == 1
    next(x for x in app.selectbox if x.label == "Version").select(0).run(timeout=20)
    next(x for x in app.selectbox if x.label == "Export Preset").select("website_3min.mp4").run(timeout=20)
    assert not app.exception
    assert next(x for x in app.selectbox if x.label == "Export Preset").value == "website_3min.mp4"
    app.selectbox[0].select("alpha").run(timeout=20)
    assert not app.exception and not app.get("video")


def test_header_and_controls_match_output_layout(projects):
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert app.selectbox[0].label == "Select Project"
    assert any(x.label == "Export Preset" for x in app.selectbox)
    assert any("Demo Details" in x.value for x in app.subheader)


def test_history_downloads_use_readable_labels_and_only_existing_files(projects, monkeypatch):
    import subprocess
    folder = projects / "beta" / "output" / "versions" / "v2"
    folder.mkdir(parents=True)
    for name in ("social_60s.mp4", "website_3min.mp4", "full_walkthrough.mp4"):
        (folder / name).write_bytes(b"test fixture")
    (folder / "captions.srt").write_text("captions", encoding="utf8")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ''))
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 2, "created_at": "2026-01-01T10:30:00", "files": ["missing.mp4"]}, {"version": 1}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    rows = [x.value for x in app.markdown if 'class="history-meta' in x.value]
    assert "Version 2" in rows[0] and "3 videos" in rows[0] and "10:30 AM" in rows[0]
    assert "Version 1" in rows[1] and "0 videos" in rows[1]
    assert all(".mp4" not in row for row in rows)
    expanded = app.get("popover")[0]
    labels = [x.value for x in expanded.markdown]
    assert any("Social — 60 seconds" in label for label in labels)
    assert any("Website — 3 minutes" in label for label in labels)
    assert any("Full Walkthrough" in label for label in labels)
    assert len(expanded.get("download_button")) == 3
    assert len(app.get("popover")[1].get("download_button")) == 0
    next(b for b in app.button if b.label == "View v2").click().run(timeout=20)
    assert next(x for x in app.selectbox if x.label == "Version").value == 2
    assert any('class="history-meta selected"' in x.value and "Version 2" in x.value for x in app.markdown)
    rows = [x.value for x in app.markdown if 'class="history-meta' in x.value]
    assert all('class="history-indicator" aria-hidden="true"' in row for row in rows)
    assert sum('class="history-meta selected"' in row for row in rows) == 1
    assert len(app.get("video")) == 1


def test_history_rows_select_saved_version(projects, monkeypatch):
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1, "audience": "buyers", "preset": "social_60s"}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    next(b for b in app.button if b.label == "View v1").click().run(timeout=20)
    assert next(x for x in app.selectbox if x.label == "Version").value == 1


def test_setup_design_numbered_sections(projects):
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert [x.value for x in app.subheader] == ["1 Current Video", "2 Demo Details", "3 Version History", "4 Create New Version"]
    css = next(x.value for x in app.markdown if "<style>" in x.value)
    for token in ("#C6D9EE", "#0B5CD5", "#CBD8E8", "Segoe UI Variable"):
        assert token in css


def test_sidebar_current_project_follows_selection(projects):
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert any(x.value == "Beta" for x in app.sidebar.get("text"))
    app.selectbox[0].select("alpha").run(timeout=20)
    assert any(x.value == "Alpha" for x in app.sidebar.get("text"))


def test_compact_history_actions_and_horizontal_create_panel(projects, monkeypatch):
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert any(c.get("popover") and not c.get("button") for c in app.get("column"))
    assert len(app.get("popover")) == 1
    assert any("Create New Version" == b.label and b.disabled for b in app.button)
    css = next(x.value for x in app.markdown if "<style>" in x.value)
    assert "border-radius:50%" in css


def test_output_has_visible_header_and_requested_controls(projects, monkeypatch):
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert not app.get("expander")
    assert len(app.get("popover")) == 1
    assert any("1 version" in x.value for x in app.markdown)
    css = next(x.value for x in app.markdown if "<style>" in x.value)
    assert "stAppDeployButton" not in css
    for color in ("#F7F9FC", "#0B5CD5", "#0B2A5B", "#D9E2EF"):
        assert color in css


def test_details_follow_current_and_snapshot_metadata(projects, monkeypatch):
    import subprocess
    storage.write_brief("beta", {"audience": "Current buyers", "preset": "social_60s"})
    output = projects / "beta" / "output"
    (output / "social_60s.mp4").write_bytes(b"current")
    old = output / "versions" / "v1"
    old.mkdir(parents=True)
    (old / "website_3min.mp4").write_bytes(b"snapshot")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"12.34"},"streams":[{"codec_type":"video"}]}', ''))
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1, "audience": "Previous users", "created_at": "2026-01-01"}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    details = next(x.value for x in app.markdown if 'class="output-detail-row"' in x.value)
    assert all(x in details for x in ("Project", "Beta", "Audience", "Unknown", "Export preset", "Social", "12.3 seconds", "Last updated"))
    next(x for x in app.selectbox if x.label == "Version").select(1).run(timeout=20)
    details = next(x.value for x in app.markdown if 'class="output-detail-row"' in x.value)
    assert "Previous users" not in details and "Unknown" in details and "Current buyers" not in details and "Website" in details
    assert "12.3 seconds" in details and "Jan 01, 2026" in details
    assert not any(x.value == '**Website · 3-minute target**' for x in app.markdown)
    assert any('Duration: 12.3 seconds' in x.value for x in app.caption)


def test_details_show_unknown_duration_when_probe_unavailable(projects, monkeypatch):
    import subprocess
    (projects / "beta" / "output" / "demo.mp4").write_bytes(b"video")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(FileNotFoundError()))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    details = next(x.value for x in app.markdown if 'class="output-detail-row"' in x.value)
    assert "Duration" in details and "Unknown" in details


def test_history_actions_have_a_scoped_readable_aligned_row(projects, monkeypatch):
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1}])
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    css = next(x.value for x in app.markdown if "<style>" in x.value)
    assert '[class*="st-key-output_history_row_"]' in css
    assert "font-size:14px" in css.split(".history-meta {", 1)[1].split("}", 1)[0]
    assert any("output_history_row" in str(c.key) for c in app.get("flex_container") if c.key)


def test_output_initializes_from_saved_setup_draft_without_overriding_picker(projects):
    app = AppTest.from_file(str(PAGE))
    draft = {"project_id": "alpha", "fields": {"goal": "unsaved changes"}}
    app.session_state["setup_draft"] = draft
    app.run(timeout=20)
    assert app.selectbox[0].value == "alpha"
    app.selectbox[0].select("beta").run(timeout=20)
    assert app.selectbox[0].value == "beta"
    assert app.session_state["setup_draft"] == draft


def test_stale_project_and_version_selections_are_reset(projects, monkeypatch):
    app = AppTest.from_file(str(PAGE))
    app.session_state["output_project"] = "deleted-project"
    app.session_state["output_version_beta"] = 99
    monkeypatch.setattr(history, "list_versions", lambda pid: [])
    app.run(timeout=20)
    assert not app.exception
    assert app.selectbox[0].value in {"alpha", "beta"}
    assert next(x for x in app.selectbox if x.label == "Version").value == 0


@pytest.mark.parametrize("draft", [{"project_id": None}, {"project_id": "not-saved"}, None])
def test_output_ignores_unsaved_or_missing_setup_project(projects, draft):
    app = AppTest.from_file(str(PAGE))
    app.session_state["setup_draft"] = draft
    app.run(timeout=20)
    assert not app.exception
    assert app.selectbox[0].value in {"alpha", "beta"}


def test_legacy_caption_is_not_offered(projects, monkeypatch):
    import subprocess
    output = projects / "beta" / "output"
    (output / "demo.mp4").write_bytes(b"video")
    (output / "captions.srt").write_bytes(b"unverified")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ""))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert len(app.get("video")) == 1
    assert len(app.get("download_button")) == 1


def test_verified_caption_matches_each_selected_and_history_video(projects, monkeypatch):
    import json, subprocess, shutil
    project = projects / "beta"
    output = project / "output"
    make_render(project, "social_60s", b"social")
    first = json.loads((output / "render_manifest.json").read_text())
    make_render(project, "website_3min", b"website")
    second = json.loads((output / "render_manifest.json").read_text())
    first["presets"].update(second["presets"])
    (output / "render_manifest.json").write_text(json.dumps(first))
    version = output / "versions" / "v1"
    version.mkdir(parents=True)
    for path in output.iterdir():
        if path.is_file():
            shutil.copy2(path, version / path.name)
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 1, "audience": "old"}])
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ""))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    buttons = app.get("popover")[0].get("download_button")
    assert [b.label for b in buttons] == ["Download MP4", "Download Captions (SRT)"] * 2
    assert [b.key for b in buttons] == ["version_beta_1_video_0", "version_beta_1_caption_0", "version_beta_1_video_1", "version_beta_1_caption_1"]
    details = next(x.value for x in app.markdown if 'class="output-detail-row"' in x.value)
    assert "Rendered users" in details
    next(x for x in app.selectbox if x.label == "Export Preset").select("demo_website_3min.mp4").run(timeout=20)
    assert not app.exception
    assert len(app.get("download_button")) == 6


@pytest.mark.parametrize("damage", ["video", "caption", "manifest", "path", "marker"])
def test_unverified_or_incomplete_render_blocks_captions_and_save(projects, monkeypatch, damage):
    import json, subprocess
    project = projects / "beta"
    output = project / "output"
    make_render(project)
    manifest = output / "render_manifest.json"
    if damage == "video":
        (output / "demo_social_60s.mp4").write_bytes(b"changed")
    elif damage == "caption":
        (output / "captions_social_60s.srt").write_bytes(b"changed")
    elif damage == "manifest":
        manifest.write_text("{")
    elif damage == "path":
        data = json.loads(manifest.read_text())
        data["presets"]["social_60s"]["captions"] = "../captions_social_60s.srt"
        manifest.write_text(json.dumps(data))
    else:
        (output / ".render-publishing").touch()
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ""))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert not any(b.label == "Download Captions (SRT)" for b in app.get("download_button"))
    assert next(b for b in app.button if b.label == "Save This Version").disabled
    assert any("render" in x.value.lower() for x in app.warning)
    assert len(app.get("video")) == (0 if damage == "marker" else 1)


def test_duplicate_save_reports_existing_version(projects, monkeypatch):
    import subprocess
    make_render(projects / "beta")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ""))
    ui_probe = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}', "") if "-show_streams" in args else ui_probe(args, **kw))
    monkeypatch.setattr(history, "list_versions", lambda pid: [{"version": 3}])
    monkeypatch.setattr(history, "save_version", lambda pid: 3)
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    next(b for b in app.button if b.label == "Save This Version").click().run(timeout=20)
    assert any("already contains" in x.value for x in app.success)
    assert not any("Saved version" in x.value for x in app.success)


@pytest.mark.parametrize("damage", ["changed_script", "unapproved", "audience", "extra_video", "legacy_caption"])
def test_save_readiness_matches_backend(projects, monkeypatch, damage):
    import json, subprocess
    project = projects / "beta"
    output = project / "output"
    make_render(project)
    script = project / "script.json"
    if damage == "changed_script":
        script.write_text(json.dumps({"audience": "Rendered users", "status": "approved", "extra": True}))
    elif damage == "unapproved":
        script.write_text(json.dumps({"audience": "Rendered users", "status": "draft"}))
    elif damage == "audience":
        data = json.loads((output / "render_manifest.json").read_text())
        data["presets"]["social_60s"]["audience"] = "Someone else"
        (output / "render_manifest.json").write_text(json.dumps(data))
    elif damage == "extra_video":
        (output / "untracked.mp4").write_bytes(b"extra")
    else:
        (project / "captions.srt").write_bytes(b"different captions")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, '{"format":{"duration":"2"},"streams":[{"codec_type":"video"}]}', ""))
    with pytest.raises(ValueError):
        history._validated_sources(project, history._fingerprints(project))
    app = AppTest.from_file(str(PAGE)).run(timeout=20)
    assert not app.exception
    assert next(b for b in app.button if b.label == "Save This Version").disabled
    assert any("sav" in x.value.lower() or "render" in x.value.lower() for x in app.warning)
    if damage == "extra_video":
        next(x for x in app.selectbox if x.label == "Export Preset").select("untracked.mp4").run(timeout=20)
        assert any("untracked.mp4" in x.value and "verif" in x.value.lower() for x in app.warning)
        assert not any(b.label == "Download Captions (SRT)" for b in app.get("download_button"))


def test_manifest_rechecked_after_captured_bytes(projects, monkeypatch):
    import runpy
    project = projects / "beta"
    make_render(project)
    page = runpy.run_path(str(PAGE))
    original = Path.read_bytes
    manifest = project / "output" / "render_manifest.json"
    def mutate(path):
        data = original(path)
        if path.name == "captions_social_60s.srt":
            manifest.write_text("{}")
        return data
    monkeypatch.setattr(Path, "read_bytes", mutate)
    verified, warning = page["_verified_manifest"](project / "output")
    assert not verified and warning


def test_publication_marker_rechecked_after_captured_bytes(projects, monkeypatch):
    import runpy
    project = projects / "beta"
    make_render(project)
    page = runpy.run_path(str(PAGE))
    original = Path.read_bytes
    def mutate(path):
        data = original(path)
        if path.name == "captions_social_60s.srt":
            (path.parent / ".render-publishing").touch()
        return data
    monkeypatch.setattr(Path, "read_bytes", mutate)
    verified, warning = page["_verified_manifest"](project / "output")
    assert not verified and warning
