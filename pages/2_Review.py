"""Phase 6: script review. Other phases own capture, scripts and output.

The screen where the user records the product, reviews the narration script
segment by segment next to its screenshot, edits or rewrites narration,
approves segments, and hands the approved script to the video assembler.

Uses only the shared project files (core/storage.py) and the public APIs of
core/capture.py (run_capture) and core/script_engine.py (write_script,
check_accuracy, rewrite_segment). Every change is saved to script.json in the
exact shared data format; the extra per-segment field "support_reason" filled
by Phase 5 is preserved or refreshed by the engine.
"""
from copy import deepcopy
from core.project_lock import locked_project, ProjectBusyError
from html import escape
from pathlib import Path

import streamlit as st

from core import storage
from core.ui_brand import inject_brand_css, render_header, render_sidebar_brand, page_icon
from core.llm_client import LLMClientError

AUDIENCES = ("executive", "technical", "new_user", "investor")
AUDIENCE_LABELS = {
    "executive": "Executive",
    "technical": "Technical",
    "new_user": "New user",
    "investor": "Investor",
}

# Widget session keys that must be reset when the script changes or the
# selected project changes, so the text areas always show the saved text.
_WIDGET_PREFIXES = ("review_narration_", "review_request_", "review_baseline_", "review_conflict_")
_WIDGET_KEYS = ("review_audience",)


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _flash(kind: str, text: str) -> None:
    """Queue a message shown at the top of the next run (success/error/warning/info)."""
    st.session_state["review_flash"] = (kind, text)


def _pop_flash():
    return st.session_state.pop("review_flash", None)


def _clear_widgets() -> None:
    """Drop narration/request/audience widget state so widgets re-read the files."""
    for key in list(st.session_state):
        if key.startswith(_WIDGET_PREFIXES) or key in _WIDGET_KEYS:
            st.session_state.pop(key, None)


def _sync_widgets_to_project(project_id) -> None:
    """When switching projects, drop widget state that belongs to the old one."""
    if st.session_state.get("review_last_choice") != project_id:
        _clear_widgets()
        st.session_state["review_last_choice"] = project_id


def _load_script(project_id):
    """script.json as a dict, or None when there is no script yet."""
    script = storage.read_json(project_id, "script", default=None)
    if script is None:
        return None
    if not isinstance(script, dict) or not isinstance(script.get("segments"), list):
        raise ValueError(
            f"script.json for project {project_id!r} is not in the shared script format"
        )
    return script


def _steps_by_id(project_id) -> dict:
    try:
        steps = storage.read_json(project_id, "steps", default=[])
    except (OSError, ValueError, TypeError):
        steps = []
    if not isinstance(steps, list):
        steps = []
    return {step.get("step_id"): step for step in steps if isinstance(step, dict)}


def _screenshot(project_id, segment):
    """Path of the screenshot for a segment's step, or None when it is missing.

    The authoritative name comes from action_log.json (written by Phase 4);
    when the log is absent, fall back to the capture convention
    screens/step_<NN>.png. Missing files always yield None so the card can
    show a placeholder instead of breaking.
    """
    folder = storage.project_path(project_id)
    shot = None
    try:
        log = storage.read_json(project_id, "action_log", default=[])
    except (OSError, ValueError, TypeError):
        log = []
    if isinstance(log, list):
        for entry in log:
            if isinstance(entry, dict) and entry.get("step_id") == segment.get("step_id") \
                    and entry.get("screenshot"):
                shot = str(entry["screenshot"])
                break
    if not shot:
        step_id = segment.get("step_id")
        shot = f"screens/step_{int(step_id) if isinstance(step_id, int) else 0:02d}.png"
    path = folder / shot
    return path if path.is_file() else None


@locked_project
def _current_audience(project_id) -> str:
    """The audience to preselect: the script's if one exists, else the brief's."""
    script = storage.read_json(project_id, "script", default=None)
    if isinstance(script, dict) and script.get("audience") in AUDIENCES:
        return script["audience"]
    brief = storage.read_json(project_id, "brief", default={})
    if isinstance(brief, dict) and brief.get("audience") in AUDIENCES:
        return brief["audience"]
    return "executive"


def _word_count(text) -> int:
    return len(str(text or "").split())


def _time_range(segment) -> str:
    try:
        start = float(segment.get("start_s", 0.0))
        end = float(segment.get("end_s", 0.0))
    except (TypeError, ValueError):
        return "–"
    return f"{start:.1f}s – {end:.1f}s of recording"


# --------------------------------------------------------------------------
# Segment cards
# --------------------------------------------------------------------------

@locked_project
def _segment_card(project_id: str, script: dict, seg: dict, steps_by_id: dict, *, show_segment_heading: bool = True) -> None:
    """Render one segment card and handle its Save edit / Rewrite / Approve buttons.

    Mutates seg (and script) in place; every change is written to script.json
    immediately with core/storage.py, then the page reruns so the card shows
    the fresh state.
    """
    segment_id = seg.get("segment_id")
    step = steps_by_id.get(seg.get("step_id"))
    instruction = (step or {}).get("instruction") or f"Step {seg.get('step_id')}"
    narration_key = f"review_narration_{segment_id}"
    request_key = f"review_request_{segment_id}"
    approved = seg.get("approved") is True
    supported = seg.get("supported") is True
    shot = _screenshot(project_id, seg)

    with st.container(border=True, key=f"review_segment_{segment_id}"):
        left, right = st.columns([1.15, 1], gap="medium", vertical_alignment="top")
        with left:
            st.markdown("**Recorded step & screenshot**")
            if shot is not None:
                st.image(str(shot), width="stretch",
                         caption=f"Step {seg.get('step_id')} screenshot")
            else:
                st.markdown(
                    '<div class="pdb-no-shot" role="img" aria-label="No screenshot yet">'
                    '<span class="pdb-no-shot-icon" aria-hidden="true">🖼️</span>'
                    "<span><strong>No screenshot yet</strong><br/>"
                    "<small>Run <b>Record product</b> to capture this step.</small></span>"
                    "</div>",
                    unsafe_allow_html=True,
                )
            st.write(escape(str(instruction)))
        with right:
            st.markdown("**Narration & approval**")
            head_lead, head_badge = st.columns([2.6, 1.1], vertical_alignment="center")
            if show_segment_heading:
                head_lead.markdown(f"**Segment {segment_id}** · Step {seg.get('step_id')}")
            if approved:
                head_badge.markdown(
                    '<div class="pdb-approved-badge">✓&nbsp; Approved</div>',
                    unsafe_allow_html=True,
                )
            elif not supported:
                head_badge.markdown(
                    '<div class="pdb-src-warning">⚠&nbsp; Not supported</div>',
                    unsafe_allow_html=True,
                )
            else:
                head_badge.markdown(
                    '<div class="pdb-supported-badge">Supported</div>',
                    unsafe_allow_html=True,
                )
            st.caption(f"⏱ {_time_range(seg)}")

            baseline_key = f"review_baseline_{segment_id}"
            conflict_key = f"review_conflict_{segment_id}"
            if st.session_state.get(conflict_key):
                st.warning("This narration changed on disk. Your edit is preserved; copy it before refreshing.")
                if st.button("Refresh narration from disk", key=f"review_refresh_{segment_id}"):
                    st.session_state.pop(narration_key, None)
                    st.session_state.pop(baseline_key, None)
                    st.session_state.pop(conflict_key, None)
                    st.rerun()
            if baseline_key not in st.session_state:
                st.session_state[baseline_key] = deepcopy(seg)

            if narration_key not in st.session_state:
                # Explicitly push the selected project's saved text to the browser
                # when reusing this segment widget key after a project switch.
                st.session_state[narration_key] = str(seg.get("narration") or "")
            narration = st.text_area(
                "Narration",
                key=narration_key,
                height=110,
                help="Edit the narration, then use Save edit to save and re-check it.",
            )
            st.caption(f"{_word_count(st.session_state.get(narration_key, narration))} words")

            sources = [str(s) for s in (seg.get("sources") or []) if str(s).strip()]
            if sources:
                tags = "".join(
                    f'<span class="pdb-source-tag">{escape(s)}</span>' for s in sources
                )
                st.markdown(
                    f'<div class="pdb-sources-row"><span class="pdb-sources-label">Sources</span>{tags}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.caption("No sources for this segment.")

            if not supported:
                reason = str(seg.get("support_reason") or "").strip()
                detail = f" <span class=\"pdb-src-reason\">{escape(reason)}</span>" if reason else ""
                st.markdown(
                    '<div class="pdb-src-warning pdb-src-warning-detail">'
                    "⚠&nbsp; <strong>Not supported by the documentation</strong>."
                    f"{detail}</div>",
                    unsafe_allow_html=True,
                )

            st.text_input(
                "Rewrite request (optional)",
                key=request_key,
                placeholder="e.g. make it shorter, focus on the benefit",
                help="Optional instruction for the Rewrite button.",
            )
            save_c, rewrite_c, approve_c = st.columns(3, gap="small")
            save = save_c.button("Save edit", key=f"review_save_{segment_id}",
                                 type="secondary", icon=":material/save:",
                                 width="stretch")
            rewrite = rewrite_c.button("Rewrite", key=f"review_rewrite_{segment_id}",
                                       type="secondary", icon=":material/auto_fix:",
                                       width="stretch")
            approve = approve_c.button(
                "Approve", key=f"review_approve_{segment_id}",
                type="secondary" if approved else "primary",
                icon=":material/check_circle:", width="stretch"
            )

            if save or approve:
                current = storage.read_json(project_id, "script")
                if current != script or seg != st.session_state[baseline_key]:
                    st.session_state[conflict_key] = True
                    _flash("error", "The script changed on disk. Your edit was not saved; refresh the narration when ready.")
                    st.rerun()

            if save:
                text = str(st.session_state.get(narration_key, "")).strip()
                if not text:
                    _flash("error", f"Segment {segment_id}: the narration is empty — enter some text first.")
                    st.rerun()
                seg["narration"] = text
                seg["approved"] = False
                seg["supported"] = False
                seg["support_reason"] = "Accuracy check has not completed for this edit."
                script["status"] = "draft"
                storage.write_json(project_id, "script", script)
                try:
                    from core import script_engine
                    _prepare_documents(project_id)
                    unsupported = script_engine.check_accuracy(project_id)
                except (LLMClientError, RuntimeError, ValueError, OSError) as err:
                    _flash("error",
                           f"Segment {segment_id} was saved, but the accuracy check could not finish: {err}")
                    _clear_widgets()
                    st.rerun()
                if unsupported:
                    _flash("warning",
                           f"Segment {segment_id} saved. {len(unsupported)} segment(s) not supported by "
                           "the documentation: " + "; ".join(
                               f"segment {u.get('segment_id')}: {u.get('reason')}" for u in unsupported))
                else:
                    _flash("success", f"Segment {segment_id} saved and re-checked — every segment is supported.")
                _clear_widgets()
                st.rerun()

            if rewrite:
                request = str(st.session_state.get(request_key, "") or "").strip() or None
                try:
                    from core import script_engine
                    _prepare_documents(project_id)
                    with st.spinner(f"Rewriting segment {segment_id}…"):
                        script_engine.rewrite_segment(project_id, segment_id, request=request)
                    _flash("success", f"Segment {segment_id} rewritten. Review it and approve when ready.")
                except (LLMClientError, RuntimeError, ValueError, OSError) as err:
                    _flash("error", f"Segment {segment_id} could not be rewritten: {err}")
                _clear_widgets()
                st.rerun()

            if approve:
                if str(st.session_state.get(narration_key, seg.get("narration", ""))) != str(seg.get("narration") or ""):
                    _flash("error", f"Segment {segment_id}: save and re-check your edit before approving.")
                    st.rerun()
                seg["approved"] = True
                storage.write_json(project_id, "script", script)
                st.session_state[baseline_key] = deepcopy(seg)
                st.session_state.pop(conflict_key, None)
                _flash("success", f"Segment {segment_id} approved.")
                st.rerun()


def _prepare_documents(project_id: str) -> None:
    """Build or refresh the documentation index, showing a status message.
    Raises ValueError with a plain message when the project has no documents."""
    from core import rag
    with st.spinner("Preparing your documents..."):
        rag.ensure_index(project_id)


# --------------------------------------------------------------------------
# Top controls: record, write script, switch audience
# --------------------------------------------------------------------------

def _run_controls(project_id: str) -> None:
    with st.container(border=True, key="review_section_controls"):
        with st.container(key="review_controls_heading"):
            st.subheader("1 Record Your Workflow")

        left, middle, right = st.columns(3, gap="medium")
        with left:
            st.markdown("**Record product**")
            st.caption("Capture the product flow")
            st.markdown(
                '<div class="pdb-run-help">Runs the recorded steps in a browser, '
                "records the screen, saves one screenshot per step and writes the "
                "action log.</div>",
                unsafe_allow_html=True,
            )
            replay = st.checkbox(
                "Replay saved actions", key="review_replay",
                help="Use the actions already saved in steps.json instead of asking the model again.",
            )
            record = st.button("Record product", key="review_record", type="primary",
                               icon=":material/videocam:", width="stretch")
            if record:
                try:
                    from core import capture
                except ModuleNotFoundError as err:  # noqa: BLE001 - playwright not installed
                    _flash("error",
                           "Screen capture is not available: Playwright is not installed. "
                           "Install it with `uv pip install playwright` and run `playwright install chromium`.")
                    st.rerun()
                try:
                    with st.spinner("Recording the product — this takes about a minute…"):
                        summary = capture.run_capture(project_id, replay=bool(replay))
                except (LLMClientError, RuntimeError, ValueError, OSError) as err:
                    _flash("error", f"Recording failed: {err}")
                else:
                    total = int(summary.get("steps_ok", 0)) + int(summary.get("steps_failed", 0))
                    if summary.get("steps_failed"):
                        _flash("error",
                               f"Recording stopped after {summary.get('steps_ok', 0)} of {total} steps ok — "
                               f"{summary.get('first_failure') or 'a step could not be completed.'}")
                    else:
                        _flash("success",
                               f"Recording finished: all {total} steps verified ok. "
                               "Screenshots and the action log were saved.")
                st.rerun()
        with middle:
            st.markdown("**Write script**")
            st.caption("Generate narration from the recording")
            st.markdown(
                '<div class="pdb-run-help">Writes narration for every recorded step, '
                "grounded in the product documentation, then checks each segment "
                "against its sources.</div>",
                unsafe_allow_html=True,
            )
            write = st.button("Write script", key="review_write", type="primary",
                              icon=":material/edit_note:", width="stretch")
            if write:
                try:
                    from core import script_engine
                    _prepare_documents(project_id)
                    with st.spinner("Writing and checking the script — this can take a minute or two…"):
                        written = script_engine.write_script(project_id)
                    audience = (written or {}).get("audience") or ""
                    _flash("success",
                           f"Script written for {AUDIENCE_LABELS.get(audience, audience)}. "
                           "Segments not supported by the docs are marked; approve each segment when ready.")
                except (LLMClientError, RuntimeError, ValueError, OSError) as err:
                    _flash("error", f"The script could not be written: {err}")
                else:
                    _clear_widgets()
                st.rerun()

        with right:
            st.markdown("**Refine for audience**")
            st.caption("Adapt the entire script to the audience you want to reach.")
            default_audience = _current_audience(project_id)
            chosen = st.selectbox(
                "Audience", AUDIENCES,
                index=AUDIENCES.index(default_audience) if default_audience in AUDIENCES else 0,
                key="review_audience",
                format_func=lambda value: AUDIENCE_LABELS[value],
                help="Pick an audience and rewrite the whole script for it.",
            )
            rewrite_all = st.button("Rewrite for this audience", key="review_audience_write",
                                    type="secondary", icon=":material/swap_horiz:", width="stretch")
            if rewrite_all:
                target = st.session_state.get("review_audience") or chosen
                try:
                    from core import script_engine
                    _prepare_documents(project_id)
                    with st.spinner(f"Rewriting the script for {AUDIENCE_LABELS.get(target, target)}…"):
                        script_engine.write_script(project_id, audience=target)
                    _flash("success",
                           f"Script rewritten for {AUDIENCE_LABELS.get(target, target)}. All approvals were reset.")
                except (LLMClientError, RuntimeError, ValueError, OSError) as err:
                    _flash("error", f"The script could not be rewritten: {err}")
                else:
                    _clear_widgets()
                st.rerun()


# --------------------------------------------------------------------------
# Approval bar
# --------------------------------------------------------------------------

@locked_project
def _approval_bar(project_id: str, script: dict) -> None:
    segments = script["segments"]
    total = len(segments)
    approved = sum(1 for seg in segments if seg.get("approved") is True)
    status = str(script.get("status") or "draft")
    with st.container(border=True, key="review_approval"):
        st.markdown("**Build video**")
        head, status_c = st.columns([2.4, 1], vertical_alignment="center")
        head.markdown(f"### {approved} of {total} segments approved")
        status_c.markdown(
            f'<div class="pdb-status-pill pdb-status-{escape(status)}">Script status: {escape(status)}</div>',
            unsafe_allow_html=True,
        )
        all_ok = total >= 1 and approved == total
        left, right_b = st.columns(2, gap="small")
        approve_all = left.button("Approve all supported", key="review_approve_all",
                                  type="secondary", icon=":material/done_all:",
                                  disabled=all_ok, width="stretch",
                                  help="Approve every segment that is currently supported by the documentation.")
        build = right_b.button("Build video", key="review_build", type="primary",
                               icon=":material/movie:", disabled=not all_ok,
                               width="stretch",
                               help="Enabled only when every segment is approved.")
        if approve_all or build:
            for seg in segments:
                key = f"review_narration_{seg.get('segment_id')}"
                if key in st.session_state and str(st.session_state[key]) != str(seg.get("narration") or ""):
                    _flash("error", "Save and re-check your narration edits before approving or building.")
                    st.rerun()
        if approve_all:
            if storage.read_json(project_id, "script") != script:
                _flash("error", "The script changed on disk. Reopen it before saving; no changes were made.")
                _clear_widgets()
                st.rerun()
            for seg in segments:
                if seg.get("supported") is True:
                    seg["approved"] = True
            storage.write_json(project_id, "script", script)
            _flash("success", "All supported segments approved.")
            st.rerun()
        if build:
            if storage.read_json(project_id, "script") != script:
                _flash("error", "The script changed on disk. Reopen it before saving; no changes were made.")
                _clear_widgets()
                st.rerun()
            if total == 0 or approved != total:
                _flash("error", "Build video is enabled only when every segment is approved.")
                st.rerun()
            script["status"] = "approved"
            storage.write_json(project_id, "script", script)
            try:
                from core import assembler
                render = getattr(assembler, "render", None)
            except Exception:  # noqa: BLE001 - render belongs to Phase 7
                render = None
            if render is None or not callable(render):
                st.info("Video assembly is not available yet.")
            else:
                try:
                    with st.spinner("Building the video…"):
                        result = render(project_id)
                    _flash("success", f"Video built: {result}")
                except Exception as err:  # noqa: BLE001 - surface any render failure
                    _flash("error", f"Video build failed: {err}")
                st.rerun()


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------

def _project_selector():
    """Hero + project dropdown. Returns the selected project_id or None."""
    try:
        projects = storage.list_projects()
    except (OSError, ValueError, TypeError, AttributeError):
        st.error("Saved projects could not be listed. Check project JSON files and data-folder permissions.")
        st.stop()
    labels = {p["project_id"]: f'{p["demo_name"] or "Untitled demo"} — {p["project_id"]}' for p in projects}

    render_header("Review & Build", "Capture your workflow, refine the narration, and turn approved scenes into a finished video.")

    workspace, picker = st.columns([2, 1], vertical_alignment="center")
    workspace.markdown('<div class="review-workspace-label">SCRIPT WORKSPACE</div>', unsafe_allow_html=True)
    draft = st.session_state.get("setup_draft")
    saved_id = draft.get("project_id") if isinstance(draft, dict) else None
    handoff = st.session_state.pop("output_review_handoff", None)
    if handoff in labels:
        st.session_state["review_choice"] = handoff
    elif "review_choice" not in st.session_state and isinstance(saved_id, str) and saved_id in labels:
        st.session_state["review_choice"] = saved_id
    selection = picker.selectbox(
        "Project", [None, *labels],
        format_func=lambda value: "Select a project" if value is None else labels[value],
        key="review_choice",
        help="Choose a saved project. Create or edit projects on the Setup screen.",
    )
    return selection


def _review_page():
    # Keep a stable element at this position on every rerun. Inserting a
    # one-off flash here shifts Streamlit's later delta paths and can leave
    # stale and new cards visible simultaneously while the run settles.
    flash_slot = st.empty()
    flash = _pop_flash()
    if flash:
        kind, text = flash
        getattr(flash_slot, kind)(text)

    selection = _project_selector()
    _sync_widgets_to_project(selection)
    if selection is None:
        st.info("Select a project above to review its script. "
                "Create a project on the Setup screen first.")
        return None

    project_id = selection
    _run_controls(project_id)

    return _review_script(project_id)


@locked_project
def _review_script(project_id):

    try:
        script = _load_script(project_id)
    except (OSError, ValueError, TypeError) as err:
        st.error(f"The script could not be read: {err}")
        st.stop()

    if script is None:
        st.info("No script yet for this project. Click **Record product**, then **Write script**.")
        return project_id

    segments = script["segments"]
    if not segments:
        st.info("The script has no segments. Click **Record product**, then **Write script**.")
        return project_id

    with st.container(key="review_segments_heading"):
        st.subheader("2 Script & Scene Review")
    steps_by_id = _steps_by_id(project_id)
    _segment_card(project_id, script, segments[0], steps_by_id)
    for seg in segments[1:]:
        with st.expander(f"Segment {seg.get('segment_id')} · Step {seg.get('step_id')}"):
            _segment_card(project_id, script, seg, steps_by_id, show_segment_heading=False)
    _approval_bar(project_id, script)
    return project_id


# --------------------------------------------------------------------------
# Styling (mirrors pages/1_Setup.py; scoped to this page)
# --------------------------------------------------------------------------

def _style():
    st.markdown("""<style>
    body:has(.st-key-review_page) {
      --pdb-navy:#0B2341;--pdb-blue:#0B5CD5;--pdb-ink:#102641;
      --pdb-muted:#61718A;--pdb-line:#D9E4F1;--pdb-canvas:#F3F7FC;
      --pdb-font:"Segoe UI Variable","Segoe UI",Arial,sans-serif;
    }
    body:has(.st-key-review_page) [data-testid="stAppViewContainer"] {background:var(--pdb-canvas);color:var(--pdb-ink);font-family:var(--pdb-font);}
    body:has(.st-key-review_page) [data-testid="stMainBlockContainer"] {max-width:1500px;padding:60px 24px 28px;}
    body:has(.st-key-review_page) [data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(style) {display:none;}
    body:has(.st-key-review_page) [data-testid="stAppDeployButton"] {display:none;}
    body:has(.st-key-review_page) [data-testid="stToolbar"] {background:transparent;pointer-events:none;}
    body:has(.st-key-review_page) [data-testid="stToolbar"] button {pointer-events:auto;}
    body:has(.st-key-review_page) [data-testid="stHeader"] {height:48px;min-height:48px;max-height:none;background:var(--pdb-canvas);pointer-events:auto;}
    body:has(.st-key-review_page) [data-testid="stExpandSidebarButton"] {position:fixed;top:12px;left:12px;height:36px;width:36px;pointer-events:auto;}
    body:has(.st-key-review_page):has([data-testid="stSidebar"][data-collapsed="true"]) [data-testid="stMainBlockContainer"] {padding-left:64px;}
    .st-key-review_page {--primary-color:var(--pdb-blue);--text-color:var(--pdb-ink);--background-color:#FFF;--secondary-background-color:#F3F7FC;color:var(--pdb-ink);gap:12px;}
    .st-key-review_page :is(h1,h2,h3,p,label,input,textarea,button,[role="combobox"],[data-testid="stText"]) {font-family:var(--pdb-font)!important;}

    .st-key-review_page h3 {font-size:20px;font-weight:750;letter-spacing:-.6px;line-height:1.45;padding:0;color:var(--pdb-navy);}
    .st-key-review_page [data-testid="stCaptionContainer"] {color:var(--pdb-muted)!important;opacity:1!important;}
    .st-key-review_page [data-testid="stCaptionContainer"] p {font-size:13px;line-height:1.45;}
    .st-key-review_page [data-testid="stWidgetLabel"] p {font-size:13px;line-height:1.4;font-weight:650;color:var(--pdb-ink);}
    .st-key-review_page [data-testid="stWidgetLabel"] {min-height:18px;}
    .st-key-review_page .st-key-review_section_controls,
    .st-key-review_page .st-key-review_approval,
    .st-key-review_page [class*="st-key-review_segment_"] {
      background:#FFF;border:1px solid #C6D9EE;border-radius:10px;padding:12px 16px;gap:8px;box-shadow:none;
    }
    .st-key-review_page .st-key-review_controls_heading {gap:0!important;margin:0 0 2px;padding:6px 0;width:100%;box-sizing:border-box;}
    .st-key-review_page :is(.st-key-review_controls_heading,.st-key-review_segments_heading) h3::first-letter {
      float:left;background:var(--pdb-blue);color:white;border-radius:50%;padding:0 10px;text-align:center;margin-right:12px;font-size:19px;font-weight:800;line-height:32px;
    }
    .st-key-review_page :is([data-testid="stTextInputRootElement"],[data-testid="stTextAreaRootElement"],[data-testid="stSelectbox"] [role="group"]) {
      border:1px solid #CBD8E8;border-radius:8px;background:#FFF;box-shadow:0 1px 2px #10264104;overflow:hidden;
    }
    .st-key-review_page :is(input,textarea,[role="combobox"]) {background:#FFF!important;color:var(--pdb-ink)!important;font-size:14px;}
    .st-key-review_page [data-testid="stTextInputRootElement"] {min-height:34px;height:34px;}
    .st-key-review_page [data-testid="stTextInputRootElement"] input {padding:5px 10px;line-height:20px;}
    .st-key-review_page [data-testid="stSelectbox"] [role="group"] {min-height:34px;height:34px;}
    .st-key-review_page [data-testid="stSelectbox"] [role="group"] > button {min-height:0;height:32px;width:28px;padding:0;border:0;background:transparent;}
    .st-key-review_page [data-testid="stSelectbox"] [role="combobox"] {border:0;border-radius:0;}
    .st-key-review_page [data-testid="stTextAreaRootElement"] textarea {min-height:34px;padding:7px 10px;}
    .st-key-review_page :is([data-testid="stTextInputRootElement"],[data-testid="stTextAreaRootElement"],[data-testid="stSelectbox"] [role="group"]):focus-within {border-color:#4389E6;box-shadow:0 0 0 3px #1265D61A;}
    .st-key-review_page button[kind] {min-height:34px;border-radius:7px;padding:5px 8px;font-weight:650;transition:background .15s,border-color .15s;}
    .st-key-review_page button p {font-size:13px;font-weight:650;line-height:1.4;}
    .st-key-review_page [data-testid="stTooltipIcon"] button[aria-label^="Help for "] {min-height:0;height:16px;width:16px;padding:0;border:0;background:transparent;box-shadow:none;}
    .st-key-review_page button[kind="secondary"] {background:#FFF;border:1px solid #C4D4E8;color:#173B66;box-shadow:0 1px 2px #173B6605;}
    .st-key-review_page button[kind="secondary"]:hover {background:#F0F6FF;border-color:#6C9DDC;}
    .st-key-review_page button[kind="primary"] {background:linear-gradient(180deg,#247BE2,#0E5AC9);border:1px solid #1261CB;color:#FFF;box-shadow:0 3px 7px #1265D61F;}
    .st-key-review_page button[kind="primary"]:hover {background:#0B53BC;border-color:#0B53BC;}
    .st-key-review_page button:disabled {color:#8D9DB0;background:#F6F8FB;border-color:#E0E7EF;box-shadow:none;opacity:.7;}
    .st-key-review_page :is(button,input,textarea,[role="combobox"]):focus-visible {outline:3px solid #7BB1F2;outline-offset:2px;}
    .st-key-review_page [data-testid="stCheckbox"] input {accent-color:var(--pdb-blue);}
    .st-key-review_page [data-testid="stCheckbox"] label:has(input:checked) > div:first-of-type {background:var(--pdb-blue);border-color:var(--pdb-blue);}
    .pdb-run-help {font-size:12px;line-height:1.45;color:var(--pdb-muted);margin:-6px 0 4px;}
    .pdb-no-shot {display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;width:100%;aspect-ratio:16/9;background:#F8FBFF;border:1.5px dashed #85B2E9;border-radius:10px;color:var(--pdb-muted);text-align:center;padding:14px;}
    .pdb-no-shot .pdb-no-shot-icon {font-size:30px;}
    .pdb-no-shot strong {font-size:13px;color:#173B66;}
    .pdb-no-shot small {font-size:12px;line-height:1.4;}
    .pdb-approved-badge {display:inline-flex;align-items:center;justify-content:center;width:100%;border-radius:12px;background:#DFF4E6;color:#195E2B;padding:3px 8px;font-size:12px;line-height:1.35;font-weight:700;white-space:nowrap;box-sizing:border-box;}
    .pdb-supported-badge {display:inline-flex;align-items:center;justify-content:center;width:100%;border-radius:12px;background:#E8F1FC;color:#1C426D;padding:3px 8px;font-size:12px;line-height:1.35;font-weight:650;white-space:nowrap;box-sizing:border-box;}
    .pdb-src-warning {display:inline-flex;align-items:center;justify-content:center;width:100%;border-radius:12px;background:#FFF0D3;color:#86580D;padding:3px 8px;font-size:12px;line-height:1.35;font-weight:700;white-space:nowrap;box-sizing:border-box;}
    .pdb-src-warning-detail {display:block;width:auto;margin-top:6px;white-space:normal;background:#FFF8E1;border:1px solid #F0DCA0;border-radius:8px;padding:8px 10px;font-weight:500;}
    .pdb-sources-row {display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin-top:10px;}
    .pdb-sources-label {font-size:11px;font-weight:700;letter-spacing:.4px;color:var(--pdb-muted);text-transform:uppercase;}
    .pdb-source-tag {background:#E8F1FC;border:1px solid #C9DDF2;color:#1C426D;border-radius:10px;padding:2px 8px;font-size:11px;font-weight:600;white-space:nowrap;}
    .pdb-status-pill {display:inline-flex;align-items:center;justify-content:center;width:100%;border-radius:12px;padding:4px 10px;font-size:12px;font-weight:700;white-space:nowrap;box-sizing:border-box;}
    .pdb-status-draft {background:#FFF0D3;color:#86580D;}
    .pdb-status-approved {background:#DFF4E6;color:#195E2B;}
    .st-key-review_approval h3 {font-size:21px;font-weight:800;letter-spacing:-.6px;}
    .st-key-review_approval [data-testid="stHorizontalBlock"]:has(h3) {min-height:32px;}
    .st-key-review_approval button[kind="primary"] {min-height:42px;}
    .st-key-review_approval button[kind="primary"] p {font-size:14px;font-weight:700;}
    .review-workspace-label {color:#1766d5;font-size:11px;font-weight:800;letter-spacing:.12em;margin-top:12px;}
    .st-key-review_page .st-key-review_section_controls {background:transparent;border:0;padding:0;box-shadow:none;}
    .st-key-review_page .st-key-review_section_controls [data-testid="stColumn"] > div {background:white;border:1px solid #d9e4f1;border-radius:10px;padding:16px;min-height:230px;}
    .st-key-review_page [class*="st-key-review_segment_"] {padding:0;background:transparent;border:0;}
    .st-key-review_page [class*="st-key-review_segment_"] > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {padding:14px;background:white;border:1px solid var(--pdb-line);border-radius:10px;}
    .st-key-review_page [class*="st-key-review_segment_"] img {border-radius:8px;}
    .st-key-review_page .st-key-review_approval {background:white;}
    @media (max-width:900px) {
      body:has(.st-key-review_page) [data-testid="stMainBlockContainer"] {padding:60px 12px 24px;}

    }
    </style>""", unsafe_allow_html=True)


def _sidebar(project_id) -> None:
    with st.sidebar:
        render_sidebar_brand()
        with st.container(border=True, key="review_sidebar_project"):
            st.caption("CURRENT PROJECT")
            if project_id:
                try:
                    project = storage.read_project(project_id)
                except (OSError, ValueError, TypeError):
                    project = {}
                st.text(project.get("demo_name") or "Untitled demo")
                st.caption(project_id)
            else:
                st.caption("No project selected")


def main():
    st.set_page_config(page_title="Review | DemoPro", page_icon=page_icon(), layout="wide")
    inject_brand_css()
    _style()
    pending = st.session_state.pop("review_busy_draft", {})
    for key, value in pending.items():
        st.session_state[key] = value
    draft = {
        key: deepcopy(value)
        for key, value in st.session_state.items()
        if key.startswith(_WIDGET_PREFIXES) or key in _WIDGET_KEYS
    }
    try:
        with st.container(key="review_page"):
            project_id = _review_page()
        _sidebar(project_id)
    except ProjectBusyError:
        st.session_state["review_busy_draft"] = draft
        st.warning(
            "This project is busy. Wait for its current operation to finish, "
            "then retry. Your unsaved edits are preserved."
        )
        if st.button("Retry", key="review_retry_busy"):
            st.rerun()


if __name__ == "__main__":
    main()
