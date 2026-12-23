"""Tasklane: a small task-tracker web app that Product Demo Builder records demos of.

Run from the project folder:  python sample_app/app.py   then open http://localhost:8600
Login details come from DEMO_USERNAME and DEMO_PASSWORD in the project's .env file.
Data lives in memory; restart the app or open /reset to restore the sample data.
"""
import copy
import hmac
import os
import secrets
import threading
from datetime import date
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, session, url_for

import data as sample_data

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PORT = 8600

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)

_lock = threading.Lock()
_state: dict = {}


def reset_data() -> None:
    with _lock:
        _state["projects"] = copy.deepcopy(sample_data.PROJECTS)
        _state["tasks"] = copy.deepcopy(sample_data.TASKS)
        _state["next_task_id"] = max(t["id"] for t in _state["tasks"]) + 1


reset_data()


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapper


def _project(project_id: int) -> dict:
    for p in _state["projects"]:
        if p["id"] == project_id:
            return p
    abort(404)


def _tasks_for(project_id: int) -> list[dict]:
    return [t for t in _state["tasks"] if t["project_id"] == project_id]


def _progress(project_id: int) -> dict:
    tasks = _tasks_for(project_id)
    done = sum(t["done"] for t in tasks)
    total = len(tasks)
    return {"done": done, "open": total - done, "total": total, "pct": round(100 * done / total) if total else 0}


@app.context_processor
def _inject_user():
    return {"user": session.get("user")}


@app.route("/")
def home():
    return redirect(url_for("projects" if session.get("user") else "login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    expected_user = os.getenv("DEMO_USERNAME", "")
    expected_pass = os.getenv("DEMO_PASSWORD", "")
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not expected_user or not expected_pass:
            error = "Sign-in is not configured. Set DEMO_USERNAME and DEMO_PASSWORD in .env."
        elif hmac.compare_digest(email.lower(), expected_user.lower()) and hmac.compare_digest(
            password, expected_pass
        ):
            session["user"] = email
            return redirect(url_for("projects"))
        else:
            error = "Incorrect email or password."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/projects")
@login_required
def projects():
    rows = [{**p, "progress": _progress(p["id"])} for p in _state["projects"]]
    return render_template("projects.html", projects=rows)


@app.route("/projects/<int:project_id>")
@login_required
def project_detail(project_id: int):
    project = _project(project_id)
    tasks = sorted(_tasks_for(project_id), key=lambda t: (t["done"], -t["id"]))
    return render_template(
        "project.html",
        project=project,
        tasks=tasks,
        progress=_progress(project_id),
        team=sample_data.TEAM,
    )


@app.route("/projects/<int:project_id>/tasks", methods=["POST"])
@login_required
def add_task(project_id: int):
    _project(project_id)
    title = request.form.get("title", "").strip()
    assignee = request.form.get("assignee", "").strip() or sample_data.TEAM[0]
    due = request.form.get("due", "").strip() or date.today().isoformat()
    if title:
        with _lock:
            _state["tasks"].append(
                {
                    "id": _state["next_task_id"],
                    "project_id": project_id,
                    "title": title[:120],
                    "assignee": assignee,
                    "due": due,
                    "done": False,
                }
            )
            _state["next_task_id"] += 1
    return redirect(url_for("project_detail", project_id=project_id))


@app.route("/tasks/<int:task_id>/done", methods=["POST"])
@login_required
def mark_done(task_id: int):
    with _lock:
        for t in _state["tasks"]:
            if t["id"] == task_id:
                t["done"] = True
                return redirect(url_for("project_detail", project_id=t["project_id"]))
    abort(404)


@app.route("/dashboard")
@login_required
def dashboard():
    tasks = _state["tasks"]
    done = sum(t["done"] for t in tasks)
    stats = {
        "projects": len(_state["projects"]),
        "total": len(tasks),
        "open": len(tasks) - done,
        "done": done,
        "pct": round(100 * done / len(tasks)) if tasks else 0,
    }
    rows = [{**p, "progress": _progress(p["id"])} for p in _state["projects"]]
    return render_template("dashboard.html", stats=stats, projects=rows)


@app.route("/reset")
def reset():
    """Restore the sample data and sign out, so the next demo recording starts fresh."""
    reset_data()
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT, debug=False)
