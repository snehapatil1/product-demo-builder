"""Phase 2: project inputs. Other phases own capture, scripts and output."""
from core.project_lock import project_lock

import hashlib
import ipaddress
import os
import re
import tempfile
import uuid
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import streamlit as st

from core import storage
from core.ui_brand import inject_brand_css, render_header, render_sidebar_brand, page_icon

AUDIENCES = ("executive", "technical", "new_user", "investor")
PRESETS = ("social_60s", "website_3min", "full_walkthrough")


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _new_row(instruction="", expected_screen=""):
    return {"_id": uuid.uuid4().hex, "Instruction": instruction, "Expected screen": expected_screen}


def _parse_pasted_steps(text):
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"\s*\d+[.)]\s+(.+?)\s*", line)
        if not match:
            raise ValueError("Use one numbered step per line, for example: 1. Click Projects.")
        rows.append(_new_row(match.group(1)))
    if not rows:
        raise ValueError("Paste at least one numbered step first.")
    return rows


def _valid_url(value):
    if not isinstance(value, str) or re.search(r"[\s\x00-\x1f\x7f\\]", value):
        return False
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if parts.scheme not in ("http", "https") or not host or parts.username is not None:
            return False
        if parts.port is not None and not 1 <= parts.port <= 65535:
            return False
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            host = host.rstrip(".").encode("idna").decode("ascii")
            return len(host) <= 253 and all(
                re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                for label in host.split(".")
            )
    except (ValueError, UnicodeError):
        return False


def _check_filename(name):
    if (
        not isinstance(name, str) or not name or len(name) > 180
        or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name)
        or name.endswith((".", " ")) or name.startswith(".")
        or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])", name.split(".", 1)[0].rstrip(" "), re.I)
        or Path(name).suffix.lower() not in (".pdf", ".md", ".txt")
    ):
        raise ValueError("Use a plain PDF, Markdown or text filename without paths or reserved characters.")
    return name


def _project_folder(project_id):
    # storage validates IDs too; fullmatch also rejects trailing newlines.
    if not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", project_id):
        raise ValueError("The project ID is invalid.")
    folder = storage.project_path(project_id)
    if folder.is_symlink() or folder.resolve().parent != folder.parent.resolve():
        raise ValueError("The project folder must not link outside the project data directory.")
    docs = folder / "docs"
    if docs.is_symlink() or docs.resolve().parent != folder.resolve():
        raise ValueError("The documentation folder must not be a link.")
    return folder


def _snapshot(project_id):
    """Fingerprint only Phase 2 files, never downstream recordings or scripts."""
    folder = _project_folder(project_id)
    paths = [folder / name for name in ("project.json", "steps.json", "brief.json")]
    docs = folder / "docs"
    if docs.exists():
        paths.extend(docs.iterdir())
    result = {}
    for path in paths:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Setup files must be ordinary files, not links or subfolders.")
        if path.exists():
            with path.open("rb") as handle:
                result[path.relative_to(folder).as_posix()] = hashlib.file_digest(handle, "sha256").hexdigest()
    return result


def _load_draft(project_id=None):
    fields = dict(demo_name="", app_url="", login_required=False, audience="executive",
                  goal="", preset="website_3min", tone="clear and friendly")
    draft: dict = dict(project_id=project_id, created_at=None, fields=fields,
                 rows=[], originals=[], docs={}, snapshot={})
    if project_id is None:
        return draft
    with project_lock(project_id):
        return _load_existing_draft(project_id, draft, fields)


def _load_existing_draft(project_id, draft, fields):
    before = _snapshot(project_id)
    project = storage.read_project(project_id)
    steps = storage.read_steps(project_id)
    brief = storage.read_brief(project_id)
    if (
        not isinstance(project, dict) or project.get("project_id") != project_id
        or not isinstance(project.get("created_at"), str) or not project["created_at"]
        or not isinstance(brief, dict) or not isinstance(steps, list)
        or any(not isinstance(s, dict) for s in steps)
    ):
        raise ValueError("The saved project has incomplete or incompatible setup data.")
    fields.update({key: project.get(key, fields[key]) for key in ("demo_name", "app_url", "login_required")})
    fields.update({key: brief.get(key, fields[key]) for key in ("audience", "goal", "preset", "tone")})
    if any(not isinstance(fields[k], str) for k in fields if k != "login_required") or not isinstance(fields["login_required"], bool):
        raise ValueError("The saved setup fields have incompatible types.")
    if fields["audience"] not in AUDIENCES or fields["preset"] not in PRESETS:
        raise ValueError("The saved audience or export preset is not supported by the shared format.")
    rows = [_new_row(_text(s.get("instruction")), _text(s.get("expected_screen"))) for s in steps]
    draft.update(created_at=project["created_at"], rows=rows, originals=[dict(row=r, step=s) for r, s in zip(rows, steps)])
    draft["docs"] = {Path(name).name: None for name in before if name.startswith("docs/")}
    if _snapshot(project_id) != before:
        raise ValueError("The project changed while opening. Select it again to reload.")
    draft["snapshot"] = before
    return draft


def _nonempty_rows(rows):
    return [r for r in rows if _text(r.get("Instruction")) or _text(r.get("Expected screen"))]


def _build_steps(draft, rows, fields):
    """Preserve the unchanged prefix; later browser actions may depend on it."""
    rows = _nonempty_rows(rows)
    originals = draft["originals"]
    prefix = 0
    if fields["app_url"] == draft["fields"]["app_url"] and fields["login_required"] == draft["fields"]["login_required"]:
        for row, original in zip(rows, originals):
            old = original["row"]
            if row.get("_id") != old["_id"] or any(_text(row.get(k)) != old[k] for k in ("Instruction", "Expected screen")):
                break
            prefix += 1
    steps, invalidated = [], 0
    old_by_id = {o["row"]["_id"]: o["step"] for o in originals}
    for index, row in enumerate(rows):
        old = old_by_id.get(row.get("_id"), {})
        if index >= prefix and any(old.get(k) is not None for k in ("action", "target", "value")):
            invalidated += 1
        steps.append(dict(
            step_id=index + 1, instruction=_text(row.get("Instruction")),
            action=old.get("action") if index < prefix else None,
            target=old.get("target") if index < prefix else None,
            value=old.get("value") if index < prefix else None,
            expected_screen=_text(row.get("Expected screen")),
        ))
    return steps, invalidated


def _queue_uploads(draft, uploads, replace=False):
    """Stage in memory. Nothing is written or removed until Save project."""
    pending = dict(draft["docs"])
    saved_names = {Path(n).name.casefold(): Path(n).name for n in draft["snapshot"] if n.startswith("docs/")}
    seen = set()
    for name, content in uploads:
        _check_filename(name)
        if not content:
            raise ValueError("An uploaded document is empty. Choose a nonempty file.")
        key = name.casefold()
        if key in seen:
            raise ValueError("The selected uploads contain duplicate filenames. Rename one and try again.")
        seen.add(key)
        existing = next((n for n in pending if n.casefold() == key), None)
        saved = saved_names.get(key)
        if (existing is not None or saved is not None) and not replace:
            raise ValueError("A document with that filename is already listed. Enable replacement explicitly or rename the upload.")
        canonical = saved or existing or name
        if existing is not None and existing != canonical:
            del pending[existing]
        pending[canonical] = content
    draft["docs"] = pending


def _validate(draft, rows, fields):
    errors = []
    for key, label in (("demo_name", "Demo name"), ("goal", "Demo goal"), ("tone", "Tone")):
        if not _text(fields.get(key)):
            errors.append(f"{label}: please enter a value.")
    if not _valid_url(fields.get("app_url")):
        errors.append("Product URL: enter http:// or https:// with a valid host and no embedded login details.")
    if not isinstance(fields.get("login_required"), bool):
        errors.append("Login required: choose whether a login is needed.")
    if fields.get("audience") not in AUDIENCES:
        errors.append("Audience: choose one of the four supported audiences.")
    if fields.get("preset") not in PRESETS:
        errors.append("Export preset: choose one of the three supported presets.")
    rows = _nonempty_rows(rows)
    if not rows:
        errors.append("Click steps: add at least one instruction and expected screen.")
    for index, row in enumerate(rows, 1):
        for key in ("Instruction", "Expected screen"):
            if not _text(row.get(key)):
                errors.append(f"Step {index} — {key}: please enter a value.")
    if not draft["docs"]:
        errors.append("Documentation: add at least one document to the list.")
    names = set()
    saved_names = {Path(n).name.casefold(): Path(n).name for n in draft["snapshot"] if n.startswith("docs/")}
    for name, content in draft["docs"].items():
        if name.casefold() in names:
            errors.append("Documentation: duplicate filenames are not allowed.")
        names.add(name.casefold())
        if name.casefold() in saved_names and name != saved_names[name.casefold()]:
            errors.append("Documentation: use the saved filename exactly; re-add the document with explicit replacement.")
        if content is not None:
            try:
                _check_filename(name)
            except ValueError as error:
                errors.append(f"Documentation: {error}")
            if not isinstance(content, bytes) or not content:
                errors.append("Documentation: uploaded files must not be empty.")
        elif f"docs/{name}" not in draft["snapshot"]:
            errors.append("Documentation: a saved file is unavailable; reopen the project.")
    return errors


def _atomic_bytes(path, content):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".setup_", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _save_project(draft, rows, fields):
    if draft["project_id"] is not None:
        with project_lock(draft["project_id"]):
            return _save_project_impl(draft, rows, fields)
    return _save_project_impl(draft, rows, fields)


def _save_project_impl(draft, rows, fields):
    """Validate first, back up affected files, and restore on ordinary I/O errors.

    Individual replacements are atomic, not a crash-proof multi-file transaction.
    Fingerprints catch external edits before saving; this is not a distributed lock.
    """
    errors = _validate(draft, rows, fields)
    if errors:
        raise ValueError("\n".join(errors))
    steps, _ = _build_steps(draft, rows, fields)
    project_id = draft["project_id"]
    if project_id is not None and _snapshot(project_id) != draft["snapshot"]:
        raise ValueError("This project's setup or documents changed on disk. Reopen it before saving; no files were changed.")
    new_project = project_id is None
    if new_project:
        # Reserve ownership before storage creates subfolders, so partial creation
        # can be recovered without guessing which directory belongs to this save.
        base = datetime.now().strftime("demo_%Y%m%d_%H%M")
        project_id, suffix = base, 2
        while True:
            folder = storage.project_path(project_id)
            with project_lock(project_id):
                try:
                    folder.mkdir(parents=True, exist_ok=False)
                except FileExistsError:
                    project_id, suffix = f"{base}_{suffix}", suffix + 1
                else:
                    return _save_reserved_project(project_id, folder, draft, rows, fields, steps)
    else:
        folder = _project_folder(project_id)
    return _finish_save(project_id, folder, draft, fields, steps, False)


def _save_reserved_project(project_id, folder, draft, rows, fields, steps):
    with project_lock(project_id):
        try:
            storage.create_project(project_id)
            folder = _project_folder(project_id)
            # Refuse a surprising nonempty folder rather than overwrite another writer.
            if _snapshot(project_id):
                raise ValueError("The new project folder is already in use. No files were overwritten; please retry.")
        except Exception:
            _remove_empty_project(folder)
            raise
        return _finish_save(project_id, folder, draft, fields, steps, True)


def _finish_save(project_id, folder, draft, fields, steps, new_project):
    old_docs = {name for name in draft["snapshot"] if name.startswith("docs/")}
    wanted_docs = {f"docs/{name}" for name in draft["docs"]}
    removed = old_docs - wanted_docs
    uploads = {f"docs/{name}": data for name, data in draft["docs"].items() if data is not None}
    affected = {"project.json", "steps.json", "brief.json"} | set(uploads) | removed
    backup = {}
    try:
        backup = {name: (folder / name).read_bytes() if (folder / name).exists() else None for name in affected}
        if not new_project and _snapshot(project_id) != draft["snapshot"]:
            raise ValueError("The project changed during save preparation. Reopen it before saving.")
    except Exception:
        if new_project:
            _remove_empty_project(folder)
        raise
    try:
        (folder / "docs").mkdir(exist_ok=True)
        storage.write_project(project_id, dict(
            project_id=project_id, demo_name=_text(fields["demo_name"]), app_url=fields["app_url"],
            login_required=fields["login_required"],
            created_at=draft["created_at"] or datetime.now().isoformat(timespec="seconds"),
        ))
        storage.write_steps(project_id, steps)
        storage.write_brief(project_id, {key: _text(fields[key]) for key in ("audience", "goal", "preset", "tone")})
        for name, content in uploads.items():
            _atomic_bytes(folder / name, content)
        # Only explicitly removed files, only after all other writes succeed.
        for name in sorted(removed):
            (folder / name).unlink()
    except Exception as error:
        restored = True
        for name, content in backup.items():
            try:
                if content is None:
                    (folder / name).unlink(missing_ok=True)
                else:
                    _atomic_bytes(folder / name, content)
            except OSError:
                restored = False
        if new_project:
            restored = _remove_empty_project(folder) and restored
        if restored:
            raise RuntimeError("Save failed. Previous files were restored; your unsaved inputs are still on this screen. Check folder permissions or OneDrive and retry.") from error
        raise RuntimeError("Save failed and automatic recovery was incomplete. Stop and inspect the project files before retrying; keep this screen open to preserve your inputs.") from error
    return project_id


def _remove_empty_project(folder):
    """Never recursively remove a new folder: unrelated work must survive."""
    for subfolder in storage.SUBFOLDERS:
        path = folder / subfolder
        if path.is_dir():
            try:
                path.rmdir()
            except OSError:
                pass
    try:
        folder.rmdir()
    except OSError:
        return False
    return True


def _current_fields(draft):
    previous = draft.get("ui_fields", draft["fields"])
    fields = {key: st.session_state.get(f"setup_form_{key}", value)
              for key, value in previous.items()}
    fields["app_url"] = fields["app_url"].strip()
    return fields


def _capture_rows(draft, include_deleted=False):
    """Read cumulative editor deltas against its immutable input, never live_rows."""
    key = f'setup_form_rows_{st.session_state["setup_editor_version"]}'
    delta = st.session_state.get(key)
    if not isinstance(delta, dict):
        return draft.get("live_rows", draft["rows"])
    rows = [dict(row) for row in draft["rows"]]
    for index, values in delta.get("edited_rows", {}).items():
        index = int(index)
        if 0 <= index < len(rows):
            rows[index].update({k: v for k, v in values.items() if k in ("Instruction", "Expected screen")})
    deleted = set() if include_deleted else set(delta.get("deleted_rows", []))
    base_length = len(rows)
    rows = [row for i, row in enumerate(rows) if i not in deleted]
    ids = draft.setdefault("added_ids", {})
    for i, added in enumerate(delta.get("added_rows", [])):
        rows.append(dict(_id=ids.setdefault(base_length + i, uuid.uuid4().hex),
                         Instruction=added.get("Instruction", ""),
                         **{"Expected screen": added.get("Expected screen", "")}))
    draft["live_rows"] = rows
    return rows


def _remember_inputs(draft):
    draft["ui_fields"] = _current_fields(draft)
    draft["paste"] = st.session_state.get("setup_form_paste", draft.get("paste", ""))
    draft["replace_docs"] = st.session_state.get("setup_form_replace_docs", draft.get("replace_docs", False))
    key = f'setup_form_upload_{st.session_state["setup_upload_version"]}'
    if key in st.session_state:
        uploads = st.session_state[key] or []
        if uploads or draft.get("uploader_populated", False):
            draft["chosen_uploads"] = [(item.name, item.getvalue()) for item in uploads]
        draft["uploader_populated"] = bool(uploads)
    _capture_rows(draft)


def _restore_inputs(draft):
    upload_key = f'setup_form_upload_{st.session_state["setup_upload_version"]}'
    if upload_key not in st.session_state:
        draft["uploader_populated"] = False
    for key, value in draft.get("ui_fields", draft["fields"]).items():
        st.session_state.setdefault(f"setup_form_{key}", value)
    st.session_state.setdefault("setup_form_paste", draft.get("paste", ""))
    st.session_state.setdefault("setup_form_replace_docs", draft.get("replace_docs", False))
    key = f'setup_form_rows_{st.session_state["setup_editor_version"]}'
    if key not in st.session_state and "live_rows" in draft:
        # Native page navigation cleans widget keys, not this non-widget draft.
        draft["rows"] = [dict(row) for row in draft["live_rows"]]
        draft["added_ids"] = {}


def _is_dirty(draft, rows, fields, unqueued=False, paste=""):
    def contents(items):
        return [(r.get("_id"), _text(r.get("Instruction")), _text(r.get("Expected screen")))
                for r in _nonempty_rows(items)]
    saved_docs = {Path(name).name: None for name in draft["snapshot"] if name.startswith("docs/")}
    return (fields != draft["fields"]
            or contents(rows) != contents([o["row"] for o in draft["originals"]])
            or draft["docs"] != saved_docs or bool(unqueued) or bool(_text(paste)))


def _request_switch(target):
    draft = st.session_state["setup_draft"]
    _remember_inputs(draft)
    if _is_dirty(draft, draft["live_rows"], draft["ui_fields"],
                 draft.get("chosen_uploads"), draft.get("paste", "")):
        st.session_state["setup_pending_switch"] = {"project_id": target}
        st.session_state["setup_choice"] = draft["project_id"]
    else:
        st.session_state["setup_requested_selection"] = {"project_id": target}


def _choice_changed():
    target = st.session_state["setup_choice"]
    # Streamlit may replay a selectbox callback during native page navigation.
    # Selecting the current project is not a discard/reset request.
    if target != st.session_state["setup_draft"]["project_id"]:
        _request_switch(target)


def _confirm_switch():
    st.session_state["setup_requested_selection"] = st.session_state.pop("setup_pending_switch")


def _cancel_switch():
    st.session_state.pop("setup_pending_switch", None)


def _activate_draft(project_id):
    draft = _load_draft(project_id)
    for key in ("setup_pending_switch", "setup_next_move"):
        st.session_state.pop(key, None)
    for key in list(st.session_state):
        if key.startswith("setup_form_"):
            del st.session_state[key]
    st.session_state["setup_draft"] = draft
    st.session_state["setup_editor_version"] = 0
    st.session_state["setup_upload_version"] = 0
    for key, value in draft["fields"].items():
        st.session_state[f"setup_form_{key}"] = value
    return draft


def _set_editor_rows(draft, rows):
    # rows is the immutable widget baseline; live_rows holds the latest edits.
    draft["rows"] = [dict(row) for row in rows]
    draft["live_rows"] = [dict(row) for row in rows]
    draft["added_ids"] = {}
    st.session_state["setup_editor_version"] += 1


def _replace_rows(draft, rows, selected=None):
    _set_editor_rows(draft, rows)
    if selected is not None:
        st.session_state["setup_next_move"] = selected
    st.rerun()


def _steps_ui(draft):
    editor_key = f'setup_form_rows_{st.session_state["setup_editor_version"]}'
    delta = st.session_state.get(editor_key, {})
    if delta.get("added_rows") or delta.get("deleted_rows"):
        if delta.get("deleted_rows"):
            before = _capture_rows(draft, include_deleted=True)
            draft["step_undo"] = [(i, dict(before[i])) for i in sorted(delta["deleted_rows"])
                                  if 0 <= i < len(before)]
        # Normalize structure before rendering, without dropping another button's
        # event on this run. Old cumulative deltas never touch the new baseline.
        _set_editor_rows(draft, _capture_rows(draft))
    # Reset on the next run, before the text-area widget is instantiated.
    if st.session_state.pop("setup_form_clear_paste", False):
        st.session_state["setup_form_paste"] = ""
    if "setup_next_move" in st.session_state:
        st.session_state["setup_form_move"] = st.session_state.pop("setup_next_move")
    with st.container(key="setup_steps_heading"):
        st.subheader("2 Click Steps")
    rows = _capture_rows(draft)
    if rows and st.session_state.get("setup_form_move") not in range(len(rows)):
        st.session_state["setup_form_move"] = 0
    with st.container(key="setup_steps_toolbar"):
        controls = st.columns([2.2, 1.1, 1.2, 1.05, 1.25, 1.25] if rows else [2, 1, 1.5], gap="small", vertical_alignment="bottom")
    with controls[0].popover("Paste numbered steps", key="setup_paste_menu", type="secondary", icon=":material/description:", width="stretch"):
        pasted = st.text_area(
            "Numbered instructions", key="setup_form_paste", height=160,
            placeholder="1. Click the Projects tab\n2. Open a project",
            help="One numbered instruction per line (1. or 1)). Add expected screens in the table afterwards.",
        )
        if st.button("Append numbered steps", key="setup_form_append_steps"):
            try:
                parsed = _parse_pasted_steps(pasted)
                incoming = [_text(r["Instruction"]).casefold() for r in parsed]
                current = [_text(r["Instruction"]).casefold() for r in _nonempty_rows(rows)]
                if any(current[i:i + len(incoming)] == incoming for i in range(len(current))):
                    raise ValueError("These numbered steps are already in the table. Edit the existing rows instead of appending the same list again.")
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state["setup_form_clear_paste"] = True
                _replace_rows(draft, _nonempty_rows(rows) + parsed)
        st.caption("Appending keeps existing steps and clears the paste box to avoid accidental repeats. Fill in Expected screen for every pasted step.")
    if controls[1].button("Add step", key="setup_form_add_step", type="primary", icon=":material/add:", width="stretch"):
        _replace_rows(draft, rows + [_new_row()], len(rows))
    index = controls[2].selectbox(
        "Selected step", list(range(len(rows))), label_visibility="collapsed",
        format_func=lambda i: f"Step {i + 1}", key="setup_form_move", placeholder="No steps yet",
        help="Choose the numbered row to move or delete. Changes stay in this draft until saved.",
    )
    if rows:
        if controls[3].button("Move up", key="setup_form_up", icon=":material/arrow_upward:", width="stretch", disabled=index is None or index == 0) and index is not None and index > 0:
            rows[index - 1], rows[index] = rows[index], rows[index - 1]
            _replace_rows(draft, rows, index - 1)
        if controls[4].button("Move down", key="setup_form_down", icon=":material/arrow_downward:", width="stretch", disabled=index is None or index == len(rows) - 1) and index is not None and index < len(rows) - 1:
            rows[index + 1], rows[index] = rows[index], rows[index + 1]
            _replace_rows(draft, rows, index + 1)
        if controls[5].button("Delete step", key="setup_form_delete_step", icon=":material/delete:", width="stretch", disabled=index is None) and index is not None:
            draft["step_undo"] = [(index, dict(rows[index]))]
            _replace_rows(draft, [row for i, row in enumerate(rows) if i != index], max(0, index - 1))
    # Streamlit supports cell styling on the read-only number column only.
    # Editable instruction/screen columns keep their native editor behavior.
    editor_data = pd.DataFrame([dict(row, Step=i) for i, row in enumerate(draft["rows"], 1)], columns=["_id", "Step", "Instruction", "Expected screen"])
    if not editor_data.empty:
        editor_data = editor_data.style.set_properties(
            subset=["Step"], **{"background-color": "#E7F1FF", "color": "#155DB4", "font-weight": "700"})
    st.data_editor(
        editor_data,
        hide_index=True, num_rows="fixed", width="stretch", row_height=32,
        height=max(70, min(300, 38 + 32 * len(draft["rows"]))),
        column_order=("Step", "Instruction", "Expected screen"),
        column_config={
            "_id": None,
            "Step": st.column_config.NumberColumn("#", width=48, format="%d"),
            "Instruction": st.column_config.TextColumn("Instruction", help="For example: Click the Projects tab.", width=320),
            "Expected screen": st.column_config.TextColumn("Expected screen", help="For example: List of projects.", width=320),
        },
        disabled=["_id", "Step"], key=f'setup_form_rows_{st.session_state["setup_editor_version"]}',
    )
    rows = _capture_rows(draft)
    if draft.get("step_undo"):
        if st.button("Undo last step deletion", key="setup_form_undo_steps"):
            restored = [dict(row) for row in rows]
            entries = draft.pop("step_undo")
            for position, row in entries:
                if not any(r["_id"] == row["_id"] for r in restored):
                    restored.insert(min(position, len(restored)), row)
            selected = next(i for i, row in enumerate(restored) if row["_id"] == entries[0][1]["_id"])
            _replace_rows(draft, restored, selected)
    return rows

def _documents_ui(draft):
    with st.container(key="setup_docs_heading"):
        st.subheader("3 Supporting Documentation")

    upload_column, files_column = st.container(), st.container()
    with upload_column:
        uploads = st.file_uploader(
            "Choose documentation", type=["pdf", "md", "txt"], accept_multiple_files=True, label_visibility="collapsed",
            key=f'setup_form_upload_{st.session_state["setup_upload_version"]}',
            help="Choose PDF, Markdown or text documents, then click Add selected documents.",
        )
        selected_uploads = [(item.name, item.getvalue()) for item in uploads] or draft.get("chosen_uploads", [])
        draft["chosen_uploads"] = selected_uploads
        if selected_uploads:
            st.caption("Selected, not yet added: " + ", ".join(name for name, _ in selected_uploads))
            if st.button("Clear selected files", key="setup_form_clear_uploads"):
                draft["chosen_uploads"] = []
                st.session_state["setup_upload_version"] += 1
                _replace_rows(draft, draft["live_rows"])
        if st.session_state.pop("setup_form_clear_replace", False):
            st.session_state["setup_form_replace_docs"] = False
            draft["replace_docs"] = False
        with st.container(key="setup_upload_actions_" + ("selected" if selected_uploads else "empty")):
            add_documents, upload_options = st.columns([1.5, 1], gap="small")
        with upload_options.popover("Replace options", key="setup_document_options", width="stretch"):
            st.caption("Remove marks a document for deletion on save. Replacement requires your explicit permission.")
            replace = st.checkbox(
                "Replace listed documents with matching filenames", key="setup_form_replace_docs",
                help="Replacement is explicit and is written only on a successful Save project. Filename matching ignores case.",
            )
        if add_documents.button("Add selected documents", key="setup_form_add_docs", width="stretch"):
            try:
                if not selected_uploads:
                    raise ValueError("Choose at least one document first.")
                _queue_uploads(draft, selected_uploads, replace)
            except ValueError as error:
                st.error(str(error))
            else:
                draft["chosen_uploads"] = []
                draft["removed_docs"] = {name: data for name, data in draft.get("removed_docs", {}).items()
                                         if name not in draft["docs"]}
                st.session_state["setup_form_clear_replace"] = True
                st.session_state["setup_upload_version"] += 1
                _replace_rows(draft, draft["live_rows"])
    with files_column:
        if draft["docs"]:
            st.markdown(f'**Uploaded ({len(draft["docs"])})**')
        for name, content in list(draft["docs"].items()):
            with st.container(border=True, key="setup_document_" + hashlib.sha256(name.encode()).hexdigest()):
                label, replacement, remove = st.columns([2.5, 1.5, 1.5], gap="small", vertical_alignment="center")
            saved = f"docs/{name}" in draft["snapshot"]
            status = "Saved document" if content is None else ("Queued replacement" if saved else "Queued upload")
            try:
                size = len(content) if content is not None else (_project_folder(draft["project_id"]) / "docs" / name).stat().st_size
                size_text = _size_label(size)
            except (OSError, ValueError):
                size_text = "Size unavailable — reopen project"
            meta = f"{Path(name).suffix.lstrip('.').upper()} · {size_text} · {status}"
            label.markdown('<div class="pdb-file-label"><span class="pdb-file-icon" aria-hidden="true">▤</span>'
                           f'<div><strong>{escape(name)}</strong><small>{escape(meta)}</small></div></div>', unsafe_allow_html=True)
            matching = [(incoming, data) for incoming, data in selected_uploads if incoming.casefold() == name.casefold()]
            if replacement.button("Replace", key="setup_form_replace_" + hashlib.sha256(name.encode()).hexdigest(),
                                  disabled=not matching,
                                  help=f"Choose an upload named {name} above, then replace this document. Written only on Save project."):
                try:
                    _queue_uploads(draft, matching, replace=True)
                except ValueError as error:
                    st.error(str(error))
                else:
                    draft["chosen_uploads"] = [(incoming, data) for incoming, data in selected_uploads
                                               if incoming.casefold() != name.casefold()]
                    st.session_state["setup_upload_version"] += 1
                    st.session_state["setup_form_clear_replace"] = True
                    _replace_rows(draft, draft["live_rows"])
            if remove.button(f"Remove {name}", key="setup_form_remove_" + hashlib.sha256(name.encode()).hexdigest(), help=f"Remove {name} from this draft. The saved file is not deleted until a successful save."):
                draft.setdefault("removed_docs", {})[name] = draft["docs"].pop(name)
                _replace_rows(draft, draft["live_rows"])
        for name, content in list(draft.get("removed_docs", {}).items()):
            if name not in draft["docs"]:
                label, restore = st.columns([4, 2])
                label.text(name)
                label.caption("Removed from draft · Restore before saving to keep this document")
                if restore.button(f"Restore {name}", key="setup_form_restore_" + hashlib.sha256(name.encode()).hexdigest()):
                    draft["docs"][name] = content
                    del draft["removed_docs"][name]
                    _replace_rows(draft, draft["live_rows"])
        if not draft["docs"]:
            st.caption("No documents yet.")
        removed = {Path(name).name for name in draft["snapshot"] if name.startswith("docs/")} - set(draft["docs"])
        if removed:
            st.warning(f"{len(removed)} saved document(s) marked for removal on the next successful save. Use Restore above to undo removal.")
    return bool(selected_uploads)

def _touch_field(key):
    st.session_state["setup_draft"].setdefault("touched_fields", set()).add(key)


def _attempt_save():
    st.session_state["setup_draft"]["validation_submitted"] = True


def _field_validation(draft, key, value):
    if not (draft.get("validation_submitted") or key in draft.get("touched_fields", set())):
        return
    valid = _valid_url(value) if key == "app_url" else bool(_text(value))
    if valid:
        return
    message = ("Enter http:// or https:// with a valid host and no embedded login details."
               if key == "app_url" else "Please enter a value.")
    st.markdown(f'<div class="pdb-field-error" role="alert">{escape(message)}</div>', unsafe_allow_html=True)


def _section_validation(placeholder, messages, emphasize=False):
    """Keep field-level guidance with its section, not in the save checklist."""
    if not messages:
        return
    with placeholder.container():
        render = st.error if emphasize else st.caption
        for message in messages[:2]:
            render(message)
        if len(messages) > 2:
            with st.expander(f"{len(messages) - 2} more items to complete"):
                for message in messages[2:]:
                    render(message)


def _readiness(draft, rows, fields, unqueued=False, paste=""):
    sections = {"Project setup": [], "Click steps": [], "Documentation": [], "Demo brief": []}
    errors = _validate(draft, rows, fields)
    if unqueued:
        errors.append("Documentation: click Add selected documents, or clear the file chooser, before saving.")
    if _text(paste):
        errors.append("Click steps: append or clear the pasted text before saving.")
    for error in errors:
        if error.startswith(("Step ", "Click steps:")):
            section = "Click steps"
        elif error.startswith("Documentation:"):
            section = "Documentation"
        elif error.startswith(("Demo goal:", "Tone:", "Audience:", "Export preset:")):
            section = "Demo brief"
        else:
            section = "Project setup"
        sections[section].append(error)
    return sections, sum(not missing for missing in sections.values()) * 25


def _size_label(size):
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _style():
    # A single, page-scoped design layer. Never change the shared app theme.
    # The native canvas editor retains its own editable-cell font/header theme.
    st.markdown("""<style>
    body:has(.st-key-setup_page) {
      --pdb-navy:#0B2341;--pdb-blue:#0B5CD5;--pdb-ink:#102641;
      --pdb-muted:#61718A;--pdb-line:#D9E4F1;--pdb-canvas:#F3F7FC;
      --pdb-font:"Segoe UI Variable","Segoe UI",Arial,sans-serif;
    }
    body:has(.st-key-setup_page) [data-testid="stAppViewContainer"] {background:var(--pdb-canvas);color:var(--pdb-ink);font-family:var(--pdb-font);}
    body:has(.st-key-setup_page) [data-testid="stMainBlockContainer"] {max-width:1800px;padding:60px 24px 28px;}
    body:has(.st-key-setup_page) [data-testid="stMainBlockContainer"] [data-testid="stElementContainer"]:has(style) {display:none;}
    /* Remove deployment chrome on Setup only, not native sidebar navigation. */
    body:has(.st-key-setup_page) [data-testid="stAppDeployButton"] {display:none;}
    body:has(.st-key-setup_page) [data-testid="stToolbar"] {background:transparent;pointer-events:none;}
    body:has(.st-key-setup_page) [data-testid="stToolbar"] button {pointer-events:auto;}
    /* Keep Streamlit's header tall enough for file-change notices and controls. */
    body:has(.st-key-setup_page) [data-testid="stHeader"] {height:48px;min-height:48px;max-height:none;background:var(--pdb-canvas);pointer-events:auto;}
    body:has(.st-key-setup_page) [data-testid="stExpandSidebarButton"] {position:fixed;top:12px;left:12px;height:36px;width:36px;pointer-events:auto;}
    body:has(.st-key-setup_page):has([data-testid="stSidebar"][data-collapsed="true"]) [data-testid="stMainBlockContainer"] {padding-left:64px;}
    .st-key-setup_page {--primary-color:var(--pdb-blue);--text-color:var(--pdb-ink);--background-color:#FFF;--secondary-background-color:#F3F7FC;color:var(--pdb-ink);gap:12px;}
    .st-key-setup_page :is(h1,h2,h3,p,label,input,textarea,button,[role="combobox"],[data-testid="stText"]) {font-family:var(--pdb-font)!important;}

    .st-key-setup_picture_heading {gap:6px!important;}
    .st-key-setup_picture_heading [data-testid="stHeading"] [data-testid="stMarkdownContainer"] {margin:0!important;}
    .st-key-setup_picture_heading [data-testid="stCaptionContainer"],
    .st-key-setup_picture_heading [data-testid="stCaptionContainer"] p {margin:0!important;}

    .st-key-setup_page h3 {font-size:20px;font-weight:750;letter-spacing:-.6px;line-height:1.45;padding:0;color:var(--pdb-navy);}
    .st-key-setup_page [data-testid="stCaptionContainer"] {color:var(--pdb-muted)!important;opacity:1!important;}
    .st-key-setup_page [data-testid="stCaptionContainer"] p {font-size:13px;line-height:1.45;}
    .st-key-setup_page [data-testid="stWidgetLabel"] p {font-size:13px;line-height:1.4;font-weight:650;color:var(--pdb-ink);}
    .st-key-setup_page [data-testid="stWidgetLabel"] {min-height:18px;}
    .st-key-setup_page :is([data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p, [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p, [data-testid="stHeading"], [data-testid="stAlert"] p) {background:transparent!important;}
    .st-key-setup_page input::placeholder {color:#9CA3AF!important;opacity:1;}
    .st-key-setup_page :is(.st-key-setup_field_demo_name,.st-key-setup_field_app_url,.st-key-setup_field_tone,.st-key-setup_field_goal) {gap:2px!important;}
    .st-key-setup_page :is(.st-key-setup_field_demo_name,.st-key-setup_field_app_url,.st-key-setup_field_tone,.st-key-setup_field_goal):has(.pdb-field-error) :is([data-testid="stTextInputRootElement"],[data-testid="stTextAreaRootElement"]) {border:2px solid #D97706!important;}
    .pdb-field-error {color:#B91C1C;font-size:13px;line-height:1.4;background:transparent!important;}
    .st-key-setup_page :is(.st-key-setup_section_project,.st-key-setup_section_steps,.st-key-setup_section_docs,.st-key-setup_section_brief) {
      background:#FFF;border:1px solid #C6D9EE;border-radius:10px;padding:12px 16px;gap:8px;box-shadow:0 3px 10px #0b23410d;
    }
    .st-key-setup_page .st-key-setup_section_steps {border-color:#B8D3EF;background:#FFF;box-shadow:none;}
    .st-key-setup_page .st-key-setup_section_delete {background:#FFF;border:1px solid #E2C3C3;border-radius:10px;padding:12px 16px;gap:8px;box-shadow:none;margin-top:14px;}
    .st-key-setup_page .st-key-setup_section_delete [data-testid="stWidgetLabel"] p {color:#A01F1F;}
    .st-key-setup_page .st-key-setup_section_delete button[kind="secondary"] {border-color:#D99A9A;}
    .st-key-setup_page .st-key-setup_delete_heading h3 {color:#98261e;}
    .st-key-setup_page :is(.st-key-setup_project_heading,.st-key-setup_steps_heading,.st-key-setup_docs_heading,.st-key-setup_brief_heading) {gap:0!important;margin:-12px -16px 2px;padding:10px 16px;width:calc(100% + 32px);max-width:none;background:#dfedff!important;border-bottom:1px solid #c5dcf5;border-radius:10px 10px 0 0;box-sizing:border-box;}

    .st-key-setup_page :is(.st-key-setup_project_heading,.st-key-setup_steps_heading,.st-key-setup_docs_heading,.st-key-setup_brief_heading) h3::first-letter {
      float:left;background:var(--pdb-blue);color:white;border-radius:50%;padding:0 10px;text-align:center;margin-right:12px;font-size:19px;font-weight:800;line-height:32px;
    }

    .st-key-setup_page :is([data-testid="stTextInputRootElement"],[data-testid="stTextAreaRootElement"],[data-testid="stSelectbox"] [role="group"]) {
      border:1px solid #CBD8E8;border-radius:8px;background:#FFF;box-shadow:0 1px 2px #10264104;overflow:hidden;
    }
    .st-key-setup_page :is(input,textarea,[role="combobox"]) {background:#FFF!important;color:var(--pdb-ink)!important;font-size:14px;}
    .st-key-setup_page [data-testid="stTextInputRootElement"] {min-height:40px;height:40px;}
    .st-key-setup_page [data-testid="stTextInputRootElement"] input {padding:5px 10px;line-height:20px;}
    .st-key-setup_page [data-testid="stSelectbox"] [role="group"] {min-height:40px;height:40px;}
    .st-key-setup_page [data-testid="stSelectbox"] [role="group"] > button {min-height:0;height:32px;width:28px;padding:0;border:0;background:transparent;}
    .st-key-setup_page [data-testid="stSelectbox"] [role="combobox"] {border:0;border-radius:0;}
    .st-key-setup_page :is([data-testid="stTextInputRootElement"],[data-testid="stTextAreaRootElement"],[data-testid="stSelectbox"] [role="group"]):focus-within {border-color:#4389E6;box-shadow:0 0 0 3px #1265D61A;}
    .st-key-setup_page button[kind] {min-height:40px;border-radius:7px;padding:5px 8px;font-weight:650;transition:background .15s,border-color .15s;}
    .st-key-setup_page .st-key-setup_new_project button {min-height:40px;}
    .st-key-setup_page button p {font-size:13px;font-weight:650;line-height:1.4;}
    .st-key-setup_page [data-testid="stTooltipIcon"] button[aria-label^="Help for "] {min-height:0;height:16px;width:16px;padding:0;border:0;background:transparent;box-shadow:none;}
    .st-key-setup_page button[kind="secondary"] {background:#FFF;border:1px solid #C4D4E8;color:#173B66;box-shadow:0 1px 2px #173B6605;}
    .st-key-setup_page button[kind="secondary"]:hover {background:#F0F6FF;border-color:#6C9DDC;}
    .st-key-setup_page button[kind="primary"] {background:linear-gradient(180deg,#247BE2,#0E5AC9);border:1px solid #1261CB;color:#FFF;box-shadow:0 3px 7px #1265D61F;}
    .st-key-setup_page button[kind="primary"]:hover {background:#0B53BC;border-color:#0B53BC;}
    .st-key-setup_page button:disabled {color:#8D9DB0;background:#F6F8FB;border-color:#E0E7EF;box-shadow:none;opacity:.7;}
    .st-key-setup_page :is(button,input,textarea,[role="combobox"]):focus-visible {outline:3px solid #7BB1F2;outline-offset:2px;}
    .st-key-setup_page [data-testid="stCheckbox"] input {accent-color:var(--pdb-blue);}
    .st-key-setup_page [data-testid="stCheckbox"] label:has(input:checked) > div:first-of-type {background:var(--pdb-blue);border-color:var(--pdb-blue);}
    .st-key-setup_login_note {border-left:1px solid #D3DFED;padding-left:16px;}
    .st-key-setup_login_note p {font-size:12px!important;line-height:1.45;}
    .st-key-setup_login_note p::before {content:"ⓘ";margin-right:8px;color:#7B95B5;font-size:16px;}
    .st-key-setup_page .st-key-setup_steps_toolbar {background:#FFF;border:0;border-radius:0;padding:0;gap:0;}
    .st-key-setup_steps_toolbar [data-testid="stHorizontalBlock"] {gap:8px;flex-wrap:wrap;}
    .st-key-setup_steps_toolbar [data-testid="stColumn"] {flex:1 1 102px!important;min-width:102px!important;}
    .st-key-setup_steps_toolbar [data-testid="stColumn"]:first-child {flex-basis:174px!important;}
    .st-key-setup_steps_toolbar button[kind] {padding:5px 4px;gap:3px;}
    .st-key-setup_steps_toolbar button p {white-space:normal;overflow-wrap:normal;}
    .st-key-setup_steps_toolbar [data-testid="stWidgetLabel"] {margin:0;}
    .st-key-setup_page [data-testid="stDataFrame"] {background:#FFF;border:1px solid #C5D8EE;border-radius:10px;overflow:hidden;box-shadow:0 2px 5px #17416B06;}
    .st-key-setup_page [data-testid="stDataFrame"]:focus-within {border-color:#5597E3;box-shadow:0 0 0 3px #1265D614;}
    .st-key-setup_page [data-testid="stFileUploaderDropzone"] {min-height:58px;border:1px dashed #85B2E9;border-radius:8px;background:#F8FBFF;padding:10px 14px;justify-content:space-between;}
    .st-key-setup_upload_actions_empty {display:none;}
    .st-key-setup_page [data-testid="stFileUploaderDropzone"] small {font-size:11px;color:#6B7C94;}
    .st-key-setup_page [class*="st-key-setup_document_"] {background:#FFF;border:1px solid #DDE6F1;border-radius:8px;padding:8px;gap:0;box-shadow:none;}
    .st-key-setup_page [class*="st-key-setup_document_"] [data-testid="stText"] {font-family:var(--pdb-font)!important;font-size:14px;font-weight:650;}
    .st-key-setup_page [class*="st-key-setup_document_"] [data-testid="stCaptionContainer"] p {font-size:11px;}
    .st-key-setup_page [class*="st-key-setup_document_"] button {min-height:26px;padding:4px 6px;}
    .st-key-setup_page [class*="st-key-setup_document_"] button p {font-size:12px;}
    .st-key-setup_page [class*="st-key-setup_form_remove_"] button p {font-size:0;}
    .st-key-setup_page [class*="st-key-setup_form_remove_"] button p::before {content:"Remove";font-size:12px;}
    .pdb-file-label {display:flex;gap:8px;align-items:center;min-width:0;}
    .pdb-file-label strong {font-size:12px;line-height:1.3;overflow-wrap:anywhere;}
    .pdb-file-label small {display:block;font-size:10px;line-height:1.4;color:#61718A;}
    .pdb-file-icon {font-size:22px;color:#1C426D;}
    .st-key-setup_page .st-key-setup_readiness {background:#FFF;border:1px solid #C6D9EE;border-radius:10px;padding:14px 16px;gap:8px;box-shadow:none;}
    .st-key-setup_readiness h3 {font-size:21px;font-weight:800;letter-spacing:-.6px;}
    .st-key-setup_readiness [data-testid="stCaptionContainer"] p {font-size:12px;line-height:1.5;}
    .st-key-setup_readiness_rows {gap:0!important;}
    .st-key-setup_new_draft_status {padding-top:12px;}
    .pdb-readiness-title {display:flex;align-items:center;gap:12px;margin:-14px -16px 0;padding:13px 18px;width:calc(100% + 32px);background:#dfedff;border-bottom:1px solid #c5dcf5;border-radius:10px 10px 0 0;box-sizing:border-box;}

    .pdb-readiness-title svg {width:25px;height:25px;color:#0759D2;flex:none;}
    .pdb-readiness-title h3 {margin:0!important;font-size:20px!important;line-height:1.3!important;}
    .pdb-readiness-row {display:flex;align-items:flex-start;gap:12px;padding:13px 0;border-bottom:1px solid #DDE7F2;}
    .pdb-status-icon {display:flex;align-items:center;justify-content:center;flex:none;margin-top:3px;width:21px;height:21px;border-radius:50%;background:#218738;color:#FFF;font-size:14px;font-weight:750;}
    .pdb-readiness-description {flex:1;min-width:0;}
    .pdb-readiness-description strong {display:block;font-size:14px;font-weight:750;line-height:1.4;color:#102641;}
    .pdb-readiness-description small {display:block;margin-top:2px;font-size:12px;line-height:1.45;color:#405571;}
    .pdb-status-badge {flex:none;margin-top:4px;border-radius:12px;background:#DFF4E6;color:#195E2B;padding:3px 8px;font-size:11px;line-height:1.35;font-weight:650;white-space:nowrap;}
    .pdb-readiness-row[data-state="missing"] .pdb-status-icon {background:#B97D18;}
    .pdb-readiness-row[data-state="pending"] :is(.pdb-status-icon,.pdb-status-badge) {background:#edf2f7;color:#485d76;}
    .pdb-readiness-row[data-state="missing"] .pdb-status-badge {background:#FFF0D3;color:#86580D;}
    .st-key-setup_readiness button[kind="primary"] {min-height:42px;}
    .st-key-setup_readiness button[kind="primary"] p {font-size:14px;font-weight:700;}
    .st-key-setup_readiness_summary_complete,.st-key-setup_readiness_summary_missing {background:transparent;border:0;padding:0;}
    body:has(.st-key-setup_page) [data-testid="stPopoverBody"] {min-width:min(420px,calc(100vw - 32px));font-family:var(--pdb-font);color:var(--pdb-ink);border-radius:12px;}
    body:has(.st-key-setup_page) [data-testid="stPopoverBody"] :is(p,input,textarea,button) {font-family:var(--pdb-font)!important;}
    body:has(.st-key-setup_page) [data-testid="stPopoverBody"] button {background:var(--pdb-blue);color:#FFF;border:1px solid var(--pdb-blue);border-radius:8px;}
    body:has(.st-key-setup_page) [data-testid="stPopoverBody"] textarea {background:#FFF;color:var(--pdb-ink);}
    .st-key-setup_layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {gap:18px;}
    .st-key-setup_layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child > [data-testid="stVerticalBlock"] {gap:12px;}
    .st-key-setup_layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {flex:1 1 0!important;min-width:0!important;}
    .st-key-setup_layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child {flex:0 0 350px!important;width:350px!important;min-width:350px!important;max-width:350px!important;}

    .st-key-setup_sidebar_project {background:#123353;border:1px solid #2B4B6D;border-radius:10px;padding:12px;gap:8px;}
    .st-key-setup_sidebar_project [data-testid="stText"] {font-family:var(--pdb-font)!important;font-size:13px;font-weight:600;color:#FFF;}
    .st-key-setup_sidebar_project [data-testid="stText"] > span {font-family:var(--pdb-font);font-size:13px;font-weight:600;line-height:1.5;color:#F2F6FF;white-space:normal;overflow-wrap:anywhere;}
    @media (max-width:1320px) {
      .st-key-setup_layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] {flex-direction:column;}
      .st-key-setup_layout > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:is(:first-child,:last-child) {width:100%!important;flex:0 0 auto!important;min-width:0!important;max-width:none!important;}
    }
    @media (max-width:1100px) {
      /* Keep desktop proportions while giving narrow controls room to wrap. */
      .st-key-setup_page [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-setup_new_project) {flex-wrap:wrap;}
      .st-key-setup_page [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-setup_new_project) > [data-testid="stColumn"]:first-child {flex:1 0 100%!important;width:100%!important;}
      .st-key-setup_page [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-setup_new_project) > [data-testid="stColumn"]:not(:first-child) {flex:1 1 180px!important;width:auto!important;}

      .st-key-setup_steps_toolbar [data-testid="stHorizontalBlock"] {flex-wrap:wrap;}
      .st-key-setup_steps_toolbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {flex:1 1 125px!important;width:auto!important;min-width:125px!important;}
      .st-key-setup_steps_toolbar [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {flex-basis:190px!important;}
    }
    @media (max-width:700px) {
      body:has(.st-key-setup_page) [data-testid="stMainBlockContainer"] {padding:60px 12px 24px;}

      .st-key-setup_page :is(.st-key-setup_section_project,.st-key-setup_section_steps,.st-key-setup_section_docs,.st-key-setup_section_brief) {padding:16px;}
    }
    </style>""", unsafe_allow_html=True)


def _setup_page():
    try:
        projects = storage.list_projects()
    except (OSError, ValueError, TypeError, AttributeError):
        st.error("Saved projects could not be listed. Check project JSON files and data-folder permissions.")
        st.stop()
        return
    labels = {p["project_id"]: f'{p["demo_name"] or "Untitled demo"} — {p["project_id"]}' for p in projects}
    if "setup_next_selection" in st.session_state:
        st.session_state["setup_choice"] = st.session_state.pop("setup_next_selection")
        st.session_state.pop("setup_draft", None)
    try:
        if "setup_requested_selection" in st.session_state:
            target = st.session_state.pop("setup_requested_selection")["project_id"]
            _activate_draft(target)
            st.session_state["setup_choice"] = target
        draft = st.session_state.get("setup_draft")
        if draft is not None:
            st.session_state.setdefault("setup_choice", draft["project_id"])
            _restore_inputs(draft)
            _remember_inputs(draft)
    except RuntimeError:
        current = st.session_state.get("setup_draft")
        if current is not None:
            st.session_state["setup_choice"] = current["project_id"]
        st.warning("The project may be busy or require recovery. Wait for the current operation to finish and retry; your current draft is retained.")
        st.stop()
        return
    except (OSError, ValueError, TypeError, KeyError):
        st.error("This project could not be opened. Your current draft is retained; no files were changed.")
        st.stop()
    render_header("Create Your Demo", "Define your product, map the walkthrough, and prepare everything for recording.")

    workspace, open_project, new_project = st.columns([2.6, 1.1, .65], vertical_alignment="bottom")
    workspace.caption("PROJECT WORKSPACE")
    selection = open_project.selectbox(
        "Open existing project", [None, *labels],
        format_func=lambda value: "New draft (not yet saved)" if value is None else labels[value],
        key="setup_choice", help="Load a saved project here. To start with blank inputs, choose New Project.",
        on_change=_choice_changed,
    )

    new_project.button("New Project", key="setup_new_project", on_click=_request_switch, args=(None,), width="stretch", type="primary", icon=":material/add:", help="Start a blank draft. Unsaved changes require confirmation before they are discarded.")

    if "setup_pending_switch" in st.session_state:
        st.warning("Switch projects and discard unsaved changes? All field edits, step edits, pasted text, selected uploads and document changes will be discarded. Saved files are not deleted.")
        confirm, cancel = st.columns(2)
        confirm.button("Discard changes and switch", key="setup_discard_switch", on_click=_confirm_switch)
        cancel.button("Keep editing", key="setup_cancel_switch", on_click=_cancel_switch)
    try:
        draft = st.session_state.get("setup_draft")
        if draft is None or draft["project_id"] != selection:
            draft = _activate_draft(selection)
    except RuntimeError:
        st.warning("The project may be busy or require recovery. Wait for the current operation to finish and retry; your current draft is retained.")
        st.stop()
        return
    except (OSError, ValueError, TypeError, KeyError):
        st.error("This project could not be opened. Check its three setup JSON files and document folder; no files were changed.")
        st.stop()
        return
    if "setup_flash" in st.session_state:
        st.success(st.session_state.pop("setup_flash"))

    fields = {}
    with st.container(key="setup_layout"):
        main_column, readiness_column = st.columns([3.2, 1.05], gap="medium")
        with main_column:
            with st.container(border=True, key="setup_section_project"):
                with st.container(key="setup_project_heading"):
                    st.subheader("1 Project Details")
                name, url = st.columns(2, gap="medium")
                with name.container(key="setup_field_demo_name"):
                    fields["demo_name"] = st.text_input("Demo name", key="setup_form_demo_name", on_change=_touch_field, args=("demo_name",), help="A short, recognizable name for this demo.")
                    _field_validation(draft, "demo_name", fields["demo_name"])
                with url.container(key="setup_field_app_url"):
                    fields["app_url"] = st.text_input("Product URL", key="setup_form_app_url", on_change=_touch_field, args=("app_url",), placeholder="e.g. http://localhost:8600", help="An HTTP or HTTPS URL with a host. Never include a username or password in the URL.").strip()
                    _field_validation(draft, "app_url", fields["app_url"])
                login, login_note = st.columns([.85, 2.5], gap="medium", vertical_alignment="center")
                fields["login_required"] = login.checkbox("Login required", key="setup_form_login_required", help="Check this if the product requires sign-in.")
                with login_note.container(key="setup_login_note"):
                    st.caption("Login details are read from the .env file and are never entered here.")
                project_validation = st.empty()
            with st.container(border=True, key="setup_section_steps"):
                rows = _steps_ui(draft)
                steps_validation = st.empty()
            with st.container(border=True, key="setup_section_docs"):
                unqueued_uploads = _documents_ui(draft)
                docs_validation = st.empty()
            with st.container(border=True, key="setup_section_brief"):
                with st.container(key="setup_brief_heading"):
                    st.subheader("4 Demo Brief")
                audience, preset = st.columns(2)
                fields["audience"] = audience.selectbox(
                    "Audience", AUDIENCES, key="setup_form_audience",
                    format_func=lambda value: {"executive": "Executive", "technical": "Technical", "new_user": "New user", "investor": "Investor"}[value],
                    help="Who will watch this demo?")
                fields["preset"] = preset.selectbox(
                    "Export preset", PRESETS, key="setup_form_preset",
                    format_func=lambda value: {"social_60s": "Social — 60 seconds", "website_3min": "Website — 3 minutes", "full_walkthrough": "Full walkthrough"}[value],
                    help="Choose a target duration, or an unrestricted walkthrough.")
                tone_column, goal_column = st.columns(2)
                with tone_column.container(key="setup_field_tone"):
                    fields["tone"] = st.text_input("Tone", key="setup_form_tone", on_change=_touch_field, args=("tone",), help="For example: clear and friendly, or confident and simple.")
                    _field_validation(draft, "tone", fields["tone"])
                with goal_column.container(key="setup_field_goal"):
                    fields["goal"] = st.text_area("Demo goal", key="setup_form_goal", on_change=_touch_field, args=("goal",), height=72, help="What should the viewer understand or do after watching?")
                    _field_validation(draft, "goal", fields["goal"])
                brief_validation = st.empty()
            draft["ui_fields"] = fields
            draft["paste"] = st.session_state.get("setup_form_paste", "")
            sections, _ = _readiness(draft, rows, fields, unqueued_uploads, draft["paste"])
            validation_targets = [(project_validation, "Project setup"), (steps_validation, "Click steps"),
                                  (docs_validation, "Documentation"), (brief_validation, "Demo brief")]
            if draft.get("validation_submitted"):
                for placeholder, section in validation_targets:
                    messages = [m for m in sections[section] if not m.startswith(("Demo name:", "Product URL:", "Tone:", "Demo goal:"))]
                    _section_validation(placeholder, messages, True)
            save_feedback = st.empty()
            _, invalidated = _build_steps(draft, rows, fields)
            if invalidated:
                st.warning(f"On save, {invalidated} saved browser action(s) will be cleared. Unchanged steps before the first workflow change keep their actions; changed/reordered steps and all following steps must be planned again. Changing the URL or login requirement clears all actions.")
            elif selection and _is_dirty(draft, rows, fields, unqueued_uploads, draft["paste"]):
                st.caption("Input changes do not rebuild recordings or videos. Review downstream output after updating the workflow or documents.")
        with readiness_column:
            with st.container(border=True, key="setup_readiness"):
                st.markdown('<div class="pdb-readiness-title"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="5" width="14" height="17" rx="2"/><rect x="9" y="2" width="6" height="6" rx="1"/><path d="M8 12h8M8 16h8"/></svg><h3>Project Readiness</h3></div>', unsafe_allow_html=True)
                st.caption(f"{sum(not missing for missing in sections.values())} of 4 sections ready")
                step_count, doc_count = len(_nonempty_rows(rows)), len(draft["docs"])
                descriptions = {
                    "Project setup": f'{fields["demo_name"]}, product URL set' if not sections["Project setup"] else "Complete the highlighted project fields",
                    "Click steps": f'{step_count} step{"s" if step_count != 1 else ""} defined',
                    "Documentation": f'{doc_count} document{"s" if doc_count != 1 else ""} listed',
                    "Demo brief": "Audience, export preset, tone, and goal configured" if not sections["Demo brief"] else "Complete the highlighted brief fields",
                }
                dirty = _is_dirty(draft, rows, fields, unqueued_uploads, draft["paste"])
                untouched = not draft["project_id"] and not dirty and not draft.get("validation_submitted")
                with st.container(key="setup_readiness_rows"):
                    for section, missing in sections.items():
                        status = "missing" if missing else "complete"
                        label = "Needs attention" if missing else "Complete"
                        description = " ".join(missing) if missing else descriptions[section]
                        icon = "!" if missing else "✓"
                        if missing and untouched:
                            status, label, description, icon = "pending", "Not started", "", "·"
                        st.markdown(f'<div class="pdb-readiness-row" data-state="{status}" data-section="{escape(section)}" role="group" aria-label="{escape(section)} — {label}">'
                                    f'<span class="pdb-status-icon" aria-hidden="true">{icon}</span>'
                                    f'<div class="pdb-readiness-description"><strong>{escape(section)}</strong><small>{escape(description)}</small></div>'
                                    f'<span class="pdb-status-badge">{label}</span></div>', unsafe_allow_html=True)

                if not dirty and not draft["project_id"] and draft.get("save_state") != "Save failed":
                    with st.container(key="setup_new_draft_status"):
                        save_status = st.empty()
                else:
                    save_status = st.empty()
                if draft.get("save_state") == "Save failed":
                    save_status.error("Save failed")
                    st.caption("Your draft is retained. Details appear beside the fields.")
                    if draft.get("save_error"):
                        save_feedback.error(draft["save_error"])
                elif dirty:
                    save_status.warning("Unsaved changes")
                elif draft["project_id"]:
                    save_status.caption(f'Saved · {draft["project_id"]}')
                else:
                    save_status.caption("New draft · not saved")
                if dirty or draft.get("save_state") == "Save failed":
                    st.caption(f'Project ID: {draft["project_id"]}' if draft["project_id"] else "New draft · ID assigned on first save")

                if st.button("Save project", type="primary", key="setup_form_save", width="stretch", icon=":material/save:", on_click=_attempt_save):
                    errors = [message for missing in sections.values() for message in missing]
                    draft.pop("save_error", None)
                    if errors:
                        draft["save_state"] = "Save failed"
                        save_status.error("Save failed")
                    if not errors:
                        draft["save_state"] = "Saving"
                        save_status.info("Saving")
                        try:
                            project_id = _save_project(draft, rows, fields)
                        except (ValueError, RuntimeError) as error:
                            draft["save_state"] = "Save failed"
                            draft["save_error"] = str(error)
                            save_status.error("Save failed")
                            save_feedback.error(str(error))
                        except OSError:
                            draft["save_state"] = "Save failed"
                            draft["save_error"] = "The project could not be saved. Check folder permissions and OneDrive availability; your inputs are still on this screen."
                            save_status.error("Save failed")
                            save_feedback.error(draft["save_error"])
                        else:
                            st.session_state["setup_next_selection"] = project_id
                            st.session_state["setup_flash"] = f"Project saved: {project_id}"
                            st.rerun()

    # Phase 10: project deletion lives in its own danger zone below the editor.
    with st.container(border=True, key="setup_section_delete"):
        with st.container(key="setup_delete_heading"):
            st.subheader("Delete Project")
        current = draft["project_id"]
        if not current:
            st.caption("Save this project first; deleting is available once the project exists on disk.")
        else:
            st.caption(
                f"Permanently deletes the project folder {current} — setup, click steps, "
                "documents, recording, screenshots, script and output history. "
                "This cannot be undone."
            )
            confirm_delete = st.checkbox(
                "I understand that this permanently deletes the project and all its files",
                key="setup_form_delete_confirm",
            )
            if st.button(
                "Delete project", key="setup_form_delete", type="secondary",
                icon=":material/delete:", width="stretch", disabled=not confirm_delete,
            ):
                try:
                    storage.delete_project(current)
                except OSError as error:
                    st.error(f"The project could not be deleted: {error}")
                else:
                    deleted = current
                    for key in [k for k in st.session_state if k.startswith("setup_")]:
                        del st.session_state[key]
                    st.session_state["setup_flash"] = f"Project deleted: {deleted}"
                    st.rerun()


def main():
    st.set_page_config(page_title="Setup | DemoPro", page_icon=page_icon(), layout="wide")
    inject_brand_css()
    _style()
    with st.container(key="setup_page"):
        _setup_page()
    with st.sidebar:
        render_sidebar_brand()
        with st.container(border=True, key="setup_sidebar_project"):
            st.caption("CURRENT PROJECT")
            draft = st.session_state.get("setup_draft")
            if draft:
                st.text(draft.get("ui_fields", draft["fields"])["demo_name"] or "Untitled demo")
                st.caption(draft["project_id"] or "New draft")


if __name__ == "__main__":
    main()
