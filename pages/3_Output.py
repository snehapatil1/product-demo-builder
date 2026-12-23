"""Preview completed exports and manage immutable project snapshots."""
import json
import hashlib
import math
import re
import subprocess
import importlib
import logging
from datetime import datetime
from html import escape

import streamlit as st
from core import history, storage
from core.ui_brand import inject_brand_css, render_header, render_sidebar_brand, page_icon

PRESETS = {
    "social_60s": "Social · 60-second target",
    "website_3min": "Website · 3-minute target",
    "full_walkthrough": "Full walkthrough · no target limit",
}


def _diagnose(stage, exc):
    """Record non-sensitive diagnostics without logging file paths or secrets."""
    logging.getLogger(__name__).warning('Output %s: type=%s errno=%s winerror=%s', stage, type(exc).__name__, getattr(exc, 'errno', None), getattr(exc, 'winerror', None))


def _safe_status(text, fallback):
    if not isinstance(text, str) or not text or re.search(r'[/\\]|(?:WinError|Errno)|[A-Za-z]:', text, re.IGNORECASE):
        return fallback
    return text


def _duration(path):
    """Distinguish invalid media from an unavailable validation tool."""
    try:
        stat = path.stat()
    except OSError:
        return "invalid", None
    return _probe_duration(str(path), stat.st_size, stat.st_mtime_ns)


@st.cache_data(ttl=60, show_spinner=False)
def _probe_duration(path, size, modified_ns):
    # Size and modification time invalidate the cache when an export changes.
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
             "-of", "json", str(path)], capture_output=True, text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable", None
    if result.returncode:
        return "invalid", None
    try:
        data = json.loads(result.stdout)
        seconds = float(data["format"]["duration"])
        if not math.isfinite(seconds) or seconds <= 0 or not any(
            isinstance(s, dict) and s.get("codec_type") == "video" for s in data.get("streams", [])
        ):
            return "invalid", None
        return "valid", seconds
    except (ValueError, KeyError, TypeError, AttributeError):
        return "invalid", None


def _files(folder, suffix):
    if not folder.is_dir() or folder.is_symlink():
        return []
    base = folder.resolve()
    return sorted((p for p in folder.iterdir() if not p.is_symlink() and p.is_file() and
                   p.suffix.lower() == suffix and p.resolve().parent == base),
                  key=lambda p: p.name.lower())


def _verified_manifest(folder):
    """Return verified per-video bytes, or a reason captions cannot be trusted."""
    if (folder / ".render-publishing").exists() or (folder / ".render-publishing").is_symlink():
        return {}, "Render publication is in progress or incomplete. Finish or rebuild the render before saving."
    manifest = folder / "render_manifest.json"
    if not manifest.exists() and not manifest.is_symlink():
        return {}, "No render manifest: legacy videos can play, but captions cannot be verified. Rebuild to enable captions."
    try:
        if folder.is_symlink() or manifest.is_symlink() or not manifest.is_file():
            raise ValueError("unsafe manifest")
        manifest_bytes = manifest.read_bytes()
        data = json.loads(manifest_bytes)
        if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
            raise ValueError("unsupported manifest schema")
        presets = data.get("presets")
        if not isinstance(presets, dict) or not presets:
            raise ValueError("no preset records")
        verified = {}
        for preset, record in presets.items():
            if preset not in PRESETS or not isinstance(record, dict):
                raise ValueError("invalid preset record")
            video_name, caption_name = f"demo_{preset}.mp4", f"captions_{preset}.srt"
            if record.get("video") != video_name or record.get("captions") != caption_name:
                raise ValueError("unsafe or mismatched artifact names")
            for key in ("video_sha256", "captions_sha256", "script_sha256"):
                if not isinstance(record.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", record[key]):
                    raise ValueError("invalid digest")
            if not isinstance(record.get("audience"), str) or not isinstance(record.get("duration_s"), (int, float)) or isinstance(record.get("duration_s"), bool) or not math.isfinite(record["duration_s"]) or record["duration_s"] <= 0:
                raise ValueError("invalid render metadata")
            contents = []
            for filename, digest in ((video_name, record["video_sha256"]), (caption_name, record["captions_sha256"])):
                path = folder / filename
                if path.is_symlink() or not path.is_file() or path.resolve().parent != folder.resolve():
                    raise ValueError("missing or unsafe artifact")
                content = path.read_bytes()
                if not content or hashlib.sha256(content).hexdigest() != digest:
                    raise ValueError("artifact hash mismatch")
                contents.append(content)
            verified[video_name] = (contents[0], contents[1], caption_name, record)
        marker = folder / ".render-publishing"
        if marker.exists() or marker.is_symlink() or manifest.is_symlink() or manifest.read_bytes() != manifest_bytes:
            raise ValueError("render publication changed during verification")
        return verified, None
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        _diagnose('manifest validation', exc)
        return {}, "Render manifest or artifacts are invalid. Rebuild the render before saving or downloading captions."


def _render_exports(folder, key_prefix, preview=False, project_folder=None, selected_video=None):
    videos = _files(folder, ".mp4")
    download_video, download_caption = st, st
    verified, warning = _verified_manifest(folder)
    if project_folder is not None and videos:
        try:
            script = project_folder / "script.json"
            if script.is_symlink() or not script.is_file():
                raise OSError("current script is unavailable")
            script_hash = hashlib.sha256(script.read_bytes()).hexdigest()
            stale = [name for name, pair in verified.items() if pair[3]["script_sha256"] != script_hash]
            if stale:
                st.warning("Stale current export(s): " + ", ".join(stale) + ". These were rendered from a different script; rebuild to reflect the current script.")
        except OSError:
            st.warning("Cannot verify current exports against the current script. Rebuild the render if needed.")
    if warning and videos:
        st.warning(warning)
    if (folder / ".render-publishing").exists() or (folder / ".render-publishing").is_symlink():
        return False
    ready_to_save = bool(videos)
    if not videos:
        if preview:
            st.info("No video yet. Approve the script on the Review screen and build the video.")
        else:
            st.caption("No MP4 was saved in this version.")
    for i, video in enumerate(videos):
        if verified and video.name not in verified:
            ready_to_save = False
            st.warning(f"{video.name} is unverified and is not in the render manifest. Remove it or rebuild the render before saving; captions are unavailable.")
        if selected_video is not None and video.name != selected_video:
            status, _ = _duration(video)
            if status != "valid":
                ready_to_save = False
            continue
        history_labels = {"social_60s": "Social — 60 seconds", "website_3min": "Website — 3 minutes", "full_walkthrough": "Full Walkthrough"}
        labels = PRESETS if preview else history_labels
        preset = next((label for key, label in labels.items() if key in video.stem.lower()), None)
        if not preview:
            st.markdown(f"**{escape(preset or video.name)}**")

        status, duration = _duration(video)
        if status == "invalid":
            ready_to_save = False
            st.error(f"{video.name} is not a valid playable MP4. Rebuild the video.")
            continue
        if status == "unavailable":
            ready_to_save = False
            st.warning(f"Cannot validate {video.name}: ffprobe is unavailable or timed out. Preview is disabled.")
        try:
            pair = verified.get(video.name)
            data = pair[0] if pair else video.read_bytes()
            if not data:
                ready_to_save = False
                st.error(f"{video.name} is empty. Rebuild the video.")
                continue
            if preview and status == "valid":
                st.video(data, format="video/mp4")
            if preview:
                download_video, download_caption = st.columns(2)
            download_video.download_button("Download MP4", data, file_name=video.name,
                               mime="video/mp4", key=f"{key_prefix}_video_{i}", type="primary" if preview else "secondary", icon=":material/download:", use_container_width=True)
            if pair:
                download_caption.download_button("Download Captions (SRT)", pair[1], file_name=pair[2],
                    mime="application/x-subrip", key=f"{key_prefix}_caption_{i}", icon=":material/closed_caption:", use_container_width=True)
        except OSError as exc:
            ready_to_save = False
            _diagnose('video read', exc)
            st.error("Could not read the video. Check the project files or rebuild it.")
    return ready_to_save


def _display(value, default="Unknown"):
    return value.strip() if isinstance(value, str) and value.strip() else default


def _format_date(value):
    text = _display(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone()
        return parsed.strftime("%b %d, %Y at %I:%M %p") if "T" in text else parsed.strftime("%b %d, %Y")
    except ValueError:
        return text


def _page():
    st.markdown("""<style>
    body:has(.st-key-output_page) {
      --pdb-navy:#0B2A5B;--pdb-blue:#0B5CD5;--pdb-ink:#102641;
      --pdb-muted:#61718A;--pdb-line:#D9E2EF;--pdb-canvas:#F7F9FC;
      --pdb-font:"Segoe UI Variable","Segoe UI",Arial,sans-serif;
    }
    body:has(.st-key-output_page) [data-testid="stAppViewContainer"] {background:var(--pdb-canvas);color:var(--pdb-ink);font-family:var(--pdb-font);}
    body:has(.st-key-output_page) [data-testid="stMainBlockContainer"] {max-width:1800px;padding:60px 24px 28px;}
    body:has(.st-key-output_page) [data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(style) {display:none;}
    body:has(.st-key-output_page) [data-testid="stToolbar"] {background:transparent;pointer-events:none;}
    body:has(.st-key-output_page) [data-testid="stToolbar"] button {pointer-events:auto;}

    /* Keep Streamlit's header tall enough for file-change notices and controls. */
    body:has(.st-key-output_page) [data-testid="stHeader"] {height:48px;min-height:48px;max-height:none;background:var(--pdb-canvas);pointer-events:auto;}
    body:has(.st-key-output_page) [data-testid="stExpandSidebarButton"] {position:fixed;top:12px;left:12px;height:36px;width:36px;pointer-events:auto;}
    body:has(.st-key-output_page):has([data-testid="stSidebar"][data-collapsed="true"]) [data-testid="stMainBlockContainer"] {padding-left:64px;}
    .st-key-output_page {--primary-color:var(--pdb-blue);--text-color:var(--pdb-ink);--background-color:#FFF;--secondary-background-color:#F3F7FC;color:var(--pdb-ink);gap:12px;}
    .st-key-output_page :is(h1,h2,h3,p,label,input,textarea,button,[role="combobox"],[data-testid="stText"]) {font-family:var(--pdb-font)!important;}

    .st-key-output_picture_heading {gap:6px!important;}
    .st-key-output_picture_heading [data-testid="stHeading"] [data-testid="stMarkdownContainer"] {margin:0!important;}
    .st-key-output_picture_heading [data-testid="stCaptionContainer"],
    .st-key-output_picture_heading [data-testid="stCaptionContainer"] p {margin:0!important;}
    .pdb-hero-icon {display:flex;align-items:center;justify-content:center;width:52px;height:52px;background:var(--pdb-blue);border-radius:10px;color:white;font-family:"Segoe UI Symbol",sans-serif;font-size:38px;line-height:1;}
    .st-key-output_page [data-testid="stColumn"]:has(.pdb-hero-icon):not(:has(.st-key-output_picture_heading)) {min-width:52px!important;width:52px!important;flex:0 0 52px!important;}
    .st-key-output_page [data-testid="stHorizontalBlock"]:has(.pdb-hero-icon) > [data-testid="stColumn"]:has(.st-key-output_picture_heading):not(:has(.pdb-hero-icon)) {width:auto!important;min-width:0!important;flex:1 1 0!important;}
    .st-key-output_page h3 {font-size:20px;font-weight:750;letter-spacing:-.6px;line-height:1.45;padding:0;color:var(--pdb-navy);}
    .st-key-output_page [data-testid="stCaptionContainer"] {color:var(--pdb-muted)!important;opacity:1!important;}
    .st-key-output_page [data-testid="stCaptionContainer"] p {font-size:13px;line-height:1.45;}
    .st-key-output_page [data-testid="stWidgetLabel"] p {font-size:13px;line-height:1.4;font-weight:650;color:var(--pdb-ink);}
    .st-key-output_page [data-testid="stWidgetLabel"] {min-height:18px;}
    .st-key-output_page :is(.st-key-output_section_current,.st-key-output_section_details,.st-key-output_section_history,.st-key-output_section_create) {
      background:#FFF;border:1px solid var(--pdb-line);border-radius:12px;padding:20px;gap:8px;box-shadow:0 2px 8px #0B2A5B0D;
    }
    .st-key-output_page .st-key-output_section_details {border-color:#B8D3EF;background:#FFF;box-shadow:none;}
    .st-key-output_page :is(.st-key-output_current_heading,.st-key-output_details_heading,.st-key-output_history_heading,.st-key-output_create_heading) {gap:0!important;margin:-20px -20px 2px;padding:10px 20px;width:calc(100% + 40px);max-width:none;background:transparent;border-radius:10px 10px 0 0;box-sizing:border-box;}
    .st-key-output_page :is(.st-key-output_current_heading,.st-key-output_details_heading,.st-key-output_history_heading,.st-key-output_create_heading) h3::first-letter {
      float:left;background:var(--pdb-blue);color:white;border-radius:50%;padding:0 10px;text-align:center;margin-right:12px;font-size:19px;font-weight:800;line-height:32px;
    }

    .st-key-output_page :is([data-testid="stTextInputRootElement"],[data-testid="stTextAreaRootElement"],[data-testid="stSelectbox"] [role="group"]) {
      border:1px solid #CBD8E8;border-radius:8px;background:#FFF;box-shadow:0 1px 2px #10264104;overflow:hidden;
    }
    .st-key-output_page :is(input,textarea,[role="combobox"]) {background:#FFF!important;color:var(--pdb-ink)!important;font-size:14px;}
    .st-key-output_page [data-testid="stTextInputRootElement"] {min-height:34px;height:34px;}
    .st-key-output_page [data-testid="stTextInputRootElement"] input {padding:5px 10px;line-height:20px;}
    .st-key-output_page [data-testid="stSelectbox"] [role="group"] {min-height:34px;height:34px;}
    .st-key-output_page [data-testid="stSelectbox"] [role="group"] > button {min-height:0;height:32px;width:28px;padding:0;border:0;background:transparent;}
    .st-key-output_page [data-testid="stSelectbox"] [role="combobox"] {border:0;border-radius:0;}
    .st-key-output_page :is([data-testid="stTextInputRootElement"],[data-testid="stTextAreaRootElement"],[data-testid="stSelectbox"] [role="group"]):focus-within {border-color:#4389E6;box-shadow:0 0 0 3px #1265D61A;}
    .st-key-output_page button[kind] {min-height:34px;border-radius:7px;padding:5px 8px;font-weight:650;transition:background .15s,border-color .15s;}
    .st-key-output_page button p {font-size:13px;font-weight:650;line-height:1.4;}
    .st-key-output_page [data-testid="stTooltipIcon"] button[aria-label^="Help for "] {min-height:0;height:16px;width:16px;padding:0;border:0;background:transparent;box-shadow:none;}
    .st-key-output_page button[kind="secondary"] {background:#FFF;border:1px solid #C4D4E8;color:#173B66;box-shadow:0 1px 2px #173B6605;}
    .st-key-output_page button[kind="secondary"]:hover {background:#F0F6FF;border-color:#6C9DDC;}
    .st-key-output_page button[kind="primary"] {background:var(--pdb-blue);border:1px solid #1261CB;color:#FFF;box-shadow:0 3px 7px #1265D61F;}
    .st-key-output_page button[kind="primary"]:hover {background:#0B53BC;border-color:#0B53BC;}
    .st-key-output_page button:disabled {color:#8D9DB0;background:#F6F8FB;border-color:#E0E7EF;box-shadow:none;opacity:.7;}
    .st-key-output_page :is(button,input,textarea,[role="combobox"]):focus-visible {outline:3px solid #7BB1F2;outline-offset:2px;}
    .st-key-output_sidebar_project {background:#123353;border:1px solid #2B4B6D;border-radius:10px;padding:12px;gap:8px;}
    .st-key-output_sidebar_project [data-testid="stText"] > span {font-family:var(--pdb-font);font-size:13px;font-weight:600;line-height:1.5;color:#F2F6FF;white-space:normal;overflow-wrap:anywhere;}

    .st-key-output_page video[data-testid="stVideo"] {display:block;width:100%;max-width:760px;height:auto;aspect-ratio:16/9;object-fit:contain;background:#0B2341;}
    .output-detail-row {display:grid;grid-template-columns:minmax(110px,40%) 1fr;gap:10px;padding:6px 0;border-bottom:1px solid #DDE7F2;font-size:14px;line-height:1.4;}
    .output-detail-row:last-child {margin-bottom:8px;}
    .st-key-output_workspace {margin-top:12px;}
    .output-library-label {color:#637895;font-size:11px;font-weight:800;letter-spacing:.12em;padding:16px 0;}
    .st-key-output_page :is(.st-key-output_current_heading,.st-key-output_details_heading,.st-key-output_history_heading) {background:#eef5ff;border-bottom:1px solid #dce7f4;}
    .st-key-output_page .st-key-output_section_create {background:#fff9e9;border-color:#f0dda7;}

    .output-context {background:#EAF2FC;border:1px solid #C6D9EE;border-left:4px solid var(--pdb-blue);border-radius:10px;padding:10px 16px;color:#102641;}
    .st-key-output_history_heading {position:relative;}
    .history-count {position:absolute;right:20px;top:-38px;background:#D9E2EF;color:#0B2A5B;border-radius:20px;padding:4px 10px;font-size:12px;}
    .history-meta {color:#344D6C;font-size:14px;line-height:1.5;padding:8px 0;overflow-wrap:anywhere;}
    .history-meta.selected {background:#F0F6FF;border-left:3px solid #1265D6;border-radius:4px;padding-left:8px;}
    .history-indicator {display:inline-block;box-sizing:border-box;width:14px;height:14px;border:1.5px solid #61718A;border-radius:50%;vertical-align:-2px;margin-right:6px;}
    .history-meta.selected .history-indicator {border-color:#1265D6;background:#1265D6;box-shadow:inset 0 0 0 3px #F0F6FF;}
    .st-key-output_page [class*="st-key-output_history_row_"] {border-bottom:1px solid #DDE6F1;padding:4px 0;}
    .st-key-output_page [class*="st-key-output_history_row_"] [data-testid="stHorizontalBlock"] {align-items:center;}
    .st-key-output_page [class*="st-key-output_history_row_"] :is([data-testid="stButton"],[data-testid="stPopover"]) {width:100%;}
    @media (max-width:1100px) {
      .st-key-output_page [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-output_picture_heading):has(> [data-testid="stColumn"] .st-key-output_project) {flex-direction:column;}
      .st-key-output_page [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-output_picture_heading):has(> [data-testid="stColumn"] .st-key-output_project) > [data-testid="stColumn"] {width:100%!important;min-width:0!important;max-width:none!important;flex:0 0 auto!important;}
      .st-key-output_section_current [data-testid="stHorizontalBlock"] {flex-direction:column;}
      .st-key-output_section_current [data-testid="stColumn"] {width:100%!important;min-width:0!important;flex:0 0 auto!important;}
      .st-key-output_page [class*="st-key-output_history_row_"] [data-testid="stHorizontalBlock"] {flex-direction:column;align-items:stretch;}
      .st-key-output_page [class*="st-key-output_history_row_"] [data-testid="stColumn"] {width:100%!important;min-width:0!important;flex:0 0 auto!important;}
    }
    @media (max-width:700px) {body:has(.st-key-output_page) [data-testid="stMainBlockContainer"] {padding-right:12px;padding-left:12px;}  .output-detail-row span,.output-context {overflow-wrap:anywhere;}}
    @media (max-width:1100px) { .st-key-output_workspace > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {flex-direction:column;} .st-key-output_workspace > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {width:100%!important;min-width:0!important;max-width:none!important;flex:0 0 auto!important;} }
    @media (max-width:1100px) { .st-key-output_section_create [data-testid="stHorizontalBlock"] {flex-direction:column;} .st-key-output_section_create [data-testid="stColumn"] {width:100%!important;min-width:0!important;flex:0 0 auto!important;} }
    @media (max-width:600px) { .st-key-output_page [class*="st-key-output_history_row_"] [data-testid="stHorizontalBlock"] {flex-wrap:wrap;} .st-key-output_page [class*="st-key-output_history_row_"] [data-testid="stColumn"] {min-width:120px;} }
    </style>""", unsafe_allow_html=True)
    inject_brand_css()
    render_sidebar_brand()
    render_header("Your Demo Library", "Preview your videos, download exports, and manage saved versions.")

    try:
        projects = storage.list_projects()
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        _diagnose('project list', exc)
        st.error("Could not load projects. Check the project storage and try again.")
        return
    projects = [p for p in projects if isinstance(p, dict) and isinstance(p.get("project_id"), str)]
    if not projects:
        st.info("No projects yet. Create one on the Setup screen.")
        return
    by_id = {p["project_id"]: p for p in projects}
    # Widget state is removed when leaving this page; seed it only on entry,
    # leaving subsequent Output selections and the Setup draft untouched.
    draft = st.session_state.get("setup_draft")
    draft_id = draft.get("project_id") if isinstance(draft, dict) else None
    if "output_project" not in st.session_state and isinstance(draft_id, str) and draft_id in by_id:
        st.session_state["output_project"] = draft_id
    utility, picker = st.columns([2, 1])
    with utility:
        st.markdown('<div class="output-library-label">DEMO LIBRARY</div>', unsafe_allow_html=True)
    with picker:
        project_id = st.selectbox("Select Project", list(by_id),
            format_func=lambda pid: f"{_display(by_id[pid].get('demo_name'), pid)} ({pid})",
            key="output_project")
    with st.sidebar.container(border=True, key="output_sidebar_project"):
        st.caption("CURRENT PROJECT")
        st.text(_display(by_id[project_id].get("demo_name"), project_id))
        st.caption(project_id)
    folder = storage.project_path(project_id)

    try:
        brief = storage.read_brief(project_id, default={})
        if not isinstance(brief, dict):
            raise ValueError("Brief must be an object.")
        selected = brief.get("preset") if isinstance(brief.get("preset"), str) else None
    except (OSError, ValueError) as exc:
        _diagnose('demo brief', exc)
        st.warning("Could not read the demo brief. Check the project setup.")
        brief = {}
        selected = None
    name = _display(by_id[project_id].get('demo_name'), project_id)
    goal = _display(brief.get("goal"), "Not set")


    # Build selector options only from validated history metadata for this project.
    try:
        entries = history.list_versions(project_id)
        if not isinstance(entries, list):
            raise ValueError("History must be a list.")
        valid_entries = [e for e in entries if isinstance(e, dict) and type(e.get("version")) is int and e["version"] > 0]
        if len(valid_entries) != len(entries):
            st.warning("Some invalid history entries were skipped.")
        entries = valid_entries
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
        entries = []
    entries = sorted(entries, key=lambda e: e["version"], reverse=True)
    by_version = {e["version"]: e for e in reversed(entries)}
    options = [0] + list(dict.fromkeys(e["version"] for e in entries))
    def version_label(number):
        if number == 0:
            return "Current output"
        entry = by_version[number]
        path = folder / "output" / "versions" / f"v{number}"
        count = len(_files(path, ".mp4"))
        return f"Version {number} · {_format_date(entry.get('created_at'))} · {count} video(s)"

    version_key = f"output_version_{project_id}"
    pending_version = st.session_state.get(version_key, 0)
    preview_folder = folder / "output"
    if pending_version in by_version:
        preview_folder = preview_folder / "versions" / f"v{pending_version}"
    has_preview = bool(_files(preview_folder, ".mp4"))
    with st.container(key="output_workspace"):
        if has_preview:
            player_column, details_column = st.columns([1.45, 1], gap="medium")
            history_column = details_column
        else:
            player_column = st.container()
            details_column, history_column = st.columns(2, gap="medium")
    with player_column:
        with st.container(border=True, key="output_section_current"):
            with st.container(key="output_current_heading"):
                st.subheader("1 Current Video")
            version_col, preset_col = st.columns(2)
            with version_col:
                version_key = f"output_version_{project_id}"
                if st.session_state.get(version_key, 0) not in options:
                    st.session_state[version_key] = 0
                version = st.selectbox("Version", options, format_func=version_label, key=f"output_version_{project_id}")
            selected_folder = folder / "output" if version == 0 else folder / "output" / "versions" / f"v{version}"
            videos = _files(selected_folder, ".mp4")
            def preset_label(filename):
                for key, label in PRESETS.items():
                    if key in filename.lower():
                        matches = sum(key in v.name.lower() for v in videos)
                        return f"{label} · {filename}" if matches > 1 else label
                return filename
            with preset_col:
                video_key = f"output_video_{project_id}_{version}"
                video_options = [v.name for v in videos] if videos else ["No exports available"]
                if video_key in st.session_state and st.session_state[video_key] not in video_options:
                    del st.session_state[video_key]
                chosen = st.selectbox("Export Preset", [v.name for v in videos] if videos else ["No exports available"],
                    format_func=preset_label,
                    disabled=not videos, key=f"output_video_{project_id}_{version}")
            if not videos:
                chosen = None
            is_qa = bool(re.search(r"(?:^|[^a-z0-9])qa(?:$|[^a-z0-9])", project_id.lower()) or re.search(r"(?:^|[^a-z0-9])qa(?:$|[^a-z0-9])", name.lower()))
            source_label = "Current project files" if version == 0 else "Saved snapshot · files are not changed by viewing"
            status, duration = _duration(selected_folder / chosen) if chosen else ("unavailable", None)
            duration_text = f"{duration:.1f} seconds" if status == "valid" else "Unknown"
            st.caption(("QA sample project · " if is_qa else "") + f"Duration: {duration_text} · " + source_label)
            _render_exports(selected_folder, f"selected_{project_id}_{version}", preview=True,
                             project_folder=folder if version == 0 else None, selected_video=chosen)
            if not videos and st.button("Go to Review", key="output_go_review"):
                st.session_state["output_review_handoff"] = project_id
                st.switch_page("pages/2_Review.py")
    with details_column:
        with st.container(border=True, key="output_section_details"):
            with st.container(key="output_details_heading"):
                st.subheader("2 Demo Details")
            info = brief if version == 0 else by_version[version]

            current_videos = _files(folder / "output", ".mp4")
            try:
                ready_to_save = bool(current_videos) and all(_duration(v)[0] == "valid" and v.stat().st_size > 0 for v in current_videos)
            except OSError:
                ready_to_save = False
            current_verified, current_warning = _verified_manifest(folder / "output")
            if current_warning:
                ready_to_save = False
                if current_videos:
                    st.warning(current_warning)
            updated = _format_date(info.get("created_at")) if version else None
            if version == 0 and chosen:
                try:
                    updated = datetime.fromtimestamp((selected_folder / chosen).stat().st_mtime).strftime("%b %d, %Y at %I:%M %p")
                except OSError:
                    pass
            selected_verified, _ = _verified_manifest(selected_folder)
            verified_record = selected_verified.get(chosen)
            audience = verified_record[3].get("audience") if verified_record else None
            detail_rows = [("Project", name), ("Current project goal", goal), ("Audience", _display(audience)),
                           ("Export preset", preset_label(chosen) if chosen else "Unknown"),
                           ("Duration", duration_text), ("Last updated", _display(updated))]
            st.markdown(''.join(
                f'<div class="output-detail-row"><strong>{escape(label)}</strong><span>{escape(value)}</span></div>'
                for label, value in detail_rows
            ), unsafe_allow_html=True)
            st.caption("Save always snapshots the current project files.")
            # Guard repeated clicks in this browser session until the current
            # snapshot inputs change. The history lock still serializes writes.
            signature = None
            try:
                fingerprints = history._fingerprints(folder)
                signature = tuple(sorted((str(path), digest) for path, digest in fingerprints.items()))
                history._validated_sources(folder, fingerprints)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                ready_to_save = False
                _diagnose('snapshot validation', exc)
                if current_videos:
                    st.warning("Cannot save current output. Verify the approved script and rebuild the video if needed.")
            saved_key = f"output_last_saved_{project_id}"
            already_saved = signature is not None and st.session_state.get(saved_key) == signature
            message = st.session_state.pop(f"output_save_message_{project_id}", None)
            if message:
                st.success(message)
            save = getattr(history, "save_version", None)
            if st.button("Save This Version", icon=":material/save:", type="primary", width="stretch", disabled=not callable(save) or not ready_to_save or already_saved,
                         help="Snapshot the current project without replacing an earlier version."):
                try:
                    saved = save(project_id)
                    st.session_state[saved_key] = signature
                    existing = saved in by_version
                    # Another session may have saved an identical version since
                    # this page loaded; the backend returns only a version number.
                    st.session_state[f"output_save_message_{project_id}"] = (f"Version {saved} already contains these files." if existing else f"Version {saved} is available.")
                    st.rerun()
                except (OSError, ValueError, RuntimeError) as exc:
                    _diagnose('snapshot save', exc)
                    st.error("Could not save this version. Check project files and try again.")
            if not callable(save):
                st.caption("Saving versions is unavailable until history support is ready.")
            elif not ready_to_save:
                st.caption("Save requires valid current MP4 files and a verified render manifest. Rebuild the render if necessary.")
            elif already_saved:
                st.caption("This unchanged output was just saved. Update the project files before saving another version.")

    with history_column:
        with st.container(border=True, key="output_section_history"):
            with st.container(key="output_history_heading"):
                st.subheader("3 Version History")
                st.markdown(f'<span class="history-count">{len(by_version)} {"version" if len(by_version) == 1 else "versions"}</span>', unsafe_allow_html=True)
            if not entries:
                st.caption("No saved versions yet.")
            for number in sorted(by_version, reverse=True):
                entry = by_version[number]
                version_folder = folder / "output" / "versions" / f"v{number}"
                files = _files(version_folder, ".mp4")
                with st.container(key=f"output_history_row_{number}"):
                    row, action, downloads = st.columns([2.3, 1.1, 1.6], gap="small", vertical_alignment="center")
                with row:
                    date = _format_date(entry.get("created_at"))
                    count = len(files)
                    selected_class = " selected" if version == number else ""
                    st.markdown(f'<div class="history-meta{selected_class}"><span class="history-indicator" aria-hidden="true"></span><strong>Version {number}</strong><br>{escape(date)} · {count} {"video" if count == 1 else "videos"}{" · Selected" if selected_class else ""}</div>', unsafe_allow_html=True)
                with action:
                    st.button(f"View v{number}", key=f"view_{project_id}_{number}",
                              on_click=lambda n=number: st.session_state.__setitem__(f"output_version_{project_id}", n), use_container_width=True, icon=":material/play_arrow:")
                with downloads:
                    with st.popover("Downloads", use_container_width=True):
                        _render_exports(version_folder, f"version_{project_id}_{number}")

    with st.container():
        with st.container(border=True, key="output_section_create"):
            with st.container(key="output_create_heading"):
                st.subheader("4 Create New Version")
            start = getattr(history, "start_new_version", None)
            check = getattr(history, "regeneration_ready", None)
            ready, reason = False, "Safe replay and rollback support is unavailable."
            if callable(start) and callable(check):
                try:
                    available, detail = check(project_id)
                    ready = available is True
                    reason = _safe_status(detail, "Check the project files and try again.")
                except Exception as exc:
                    _diagnose('regeneration readiness', exc)
                    reason = "Could not check this project. Reopen it and review its saved files."
            st.caption("Generate a new demo after product or documentation changes.")
            consent_key = f"output_replay_consent_{project_id}"
            if st.session_state.pop(f"output_reset_consent_{project_id}", False):
                st.session_state[consent_key] = False
            error = st.session_state.pop(f"output_regeneration_error_{project_id}", None)
            if error:
                st.error(error)
            if not ready:
                st.warning("Not ready for safe replay and rollback: " + reason)
            consent = st.checkbox("I understand recorded actions may change the target website, screenshots are sent to AI, and AI may incur costs.", key=consent_key, disabled=not ready)
            busy_key = f"output_regenerating_{project_id}"
            with st.container():
                if st.button("Create New Version", icon=":material/refresh:", type="primary", disabled=not ready or not consent or st.session_state.get(busy_key, False), width="stretch",

                             help="Saves the current version, then reruns capture and script generation."):
                    st.session_state[busy_key] = True
                    result = None
                    failed = False
                    try:
                        try:
                            from core import rag
                            with st.spinner("Preparing your documents..."):
                                rag.ensure_index(project_id)
                        except Exception as exc:  # noqa: BLE001 - start_new_version repeats this step and reports its error
                            _diagnose('document preparation', exc)
                        with st.spinner("Saving the current version and generating the next script…"):
                            result = start(project_id, confirm_external_actions=True)
                    except Exception as exc:
                        failed = True
                        _diagnose('regeneration', exc)
                        st.session_state[f"output_regeneration_error_{project_id}"] = "Could not create a new version. The existing output remains available; check the project and try again."
                    finally:
                        st.session_state[busy_key] = False
                        st.session_state[f"output_reset_consent_{project_id}"] = True
                    if result == "New version ready. Review and approve the script on the Review screen.":
                        # Clear stale Review widgets even when returning to the same project.
                        for key in list(st.session_state):
                            if key.startswith(("review_narration_", "review_request_", "review_baseline_", "review_conflict_")) or key == "review_audience":
                                st.session_state.pop(key, None)
                        st.session_state["review_choice"] = project_id
                        st.session_state["review_flash"] = ("success", result)
                        st.switch_page("pages/2_Review.py")
                    elif not failed:
                        st.session_state[f"output_regeneration_error_{project_id}"] = "Could not start a new version: " + _safe_status(result, "Check the project files and try again.")
                    st.rerun()


def main():
    st.set_page_config(page_title="Output & History | DemoPro", page_icon=page_icon(), layout="wide")
    with st.container(key="output_page"):
        _page()


main()
