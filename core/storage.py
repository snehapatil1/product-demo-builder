"""Reads and writes project files under DATA_DIR (data/projects/<project_id>/).

The JSON files follow the shared data formats in the implementation guide:
project.json, steps.json, brief.json, action_log.json and script.json.
"""
from core.project_lock import locked_project, project_lock
import json
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import config

JSON_FILES = ("project", "steps", "brief", "action_log", "script")
SUBFOLDERS = ("docs", "recording", "screens", "audio", "output")

_ID_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+$")


def _data_dir() -> Path:
    return Path(config.DATA_DIR)


def _check_id(project_id: str) -> str:
    if not project_id or not _ID_PATTERN.match(project_id):
        raise ValueError(f"Invalid project_id: {project_id!r}")
    return project_id


def _file_name(name: str) -> str:
    base = name[:-5] if name.endswith(".json") else name
    if base not in JSON_FILES:
        raise ValueError(f"Unknown project file {name!r}. Use one of: {', '.join(JSON_FILES)}.")
    return base + ".json"


def project_path(project_id: str) -> Path:
    """Folder of one project: data/projects/<project_id>/."""
    return _data_dir() / _check_id(project_id)


def project_exists(project_id: str) -> bool:
    return project_path(project_id).is_dir()


def create_project(project_id: str | None = None) -> str:
    """Create a new project folder and its subfolders. Returns the project_id.

    The id has the form demo_YYYYMMDD_HHMM. If that folder already exists (two projects
    in the same minute), a suffix _2, _3, ... is added.
    """
    if project_id is None:
        base = datetime.now().strftime("demo_%Y%m%d_%H%M")
        project_id, n = base, 2
        while project_exists(project_id):
            project_id, n = f"{base}_{n}", n + 1
    with project_lock(project_id):
        folder = project_path(project_id)
        folder.mkdir(parents=True, exist_ok=True)
        for sub in SUBFOLDERS:
            (folder / sub).mkdir(exist_ok=True)
        return project_id


def list_projects() -> list[dict]:
    """Return every project as {"project_id", "demo_name", "created_at"}, newest first."""
    root = _data_dir()
    if not root.is_dir():
        return []
    projects = []
    for folder in root.iterdir():
        if not folder.is_dir() or not _ID_PATTERN.match(folder.name):
            continue
        info = {"project_id": folder.name, "demo_name": "", "created_at": ""}
        try:
            data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
            info["demo_name"] = data.get("demo_name", "")
            info["created_at"] = data.get("created_at", "")
        except (OSError, json.JSONDecodeError):
            pass
        projects.append(info)
    projects.sort(key=lambda p: (p["created_at"], p["project_id"]), reverse=True)
    return projects


_MISSING = object()


@locked_project
def read_json(project_id: str, name: str, default=_MISSING):
    """Read one project file by name ("steps" or "steps.json").

    If the file does not exist, returns default when given, otherwise raises FileNotFoundError.
    """
    path = project_path(project_id) / _file_name(name)
    if not path.is_file():
        if default is not _MISSING:
            return default
        raise FileNotFoundError(f"{path.name} not found for project {project_id}")
    return json.loads(path.read_text(encoding="utf-8"))


@locked_project
def write_json(project_id: str, name: str, data) -> Path:
    """Write one project file by name. The write is atomic, so a crash never leaves half a file."""
    folder = project_path(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / _file_name(name)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=path.stem, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


# Convenience wrappers, one pair per shared file.
def read_project(project_id, default=_MISSING):
    return read_json(project_id, "project", default)


def write_project(project_id, data):
    return write_json(project_id, "project", data)


def read_steps(project_id, default=_MISSING):
    return read_json(project_id, "steps", default)


def write_steps(project_id, data):
    return write_json(project_id, "steps", data)


def read_brief(project_id, default=_MISSING):
    return read_json(project_id, "brief", default)


def write_brief(project_id, data):
    return write_json(project_id, "brief", data)


def read_action_log(project_id, default=_MISSING):
    return read_json(project_id, "action_log", default)


def write_action_log(project_id, data):
    return write_json(project_id, "action_log", data)


def read_script(project_id, default=_MISSING):
    return read_json(project_id, "script", default)


def write_script(project_id, data):
    return write_json(project_id, "script", data)


def delete_project(project_id: str) -> None:
    """Delete one project folder and everything in it (setup, docs, recording,
    screenshots, script, output history).

    project_path validates the id (letters, digits, '-' and '_' only), so the
    removed folder is always directly under the data directory. Raises
    FileNotFoundError when the project does not exist.
    """
    folder = project_path(project_id)
    if not folder.exists():
        raise FileNotFoundError(f"Project {project_id} does not exist.")
    shutil.rmtree(folder)
