"""Phase 6 review checks: pages/2_Review.py against the implementation guide.

Covers every "Done when" item of Phase 6 (Script Review) that can be checked
offline:

- The page loads a project and shows one card per segment with the right
  screenshot (log-derived path; st.image actually loads the file).
- Editing and saving narration updates script.json (also when the accuracy
  re-check fails, e.g. endpoints down).
- Rewrite returns new narration for one segment only (request passed through).
- Unsupported segments show the warning.
- Build video stays disabled until every segment is approved; approving all
  enables it; clicking it saves status "approved" and, with the Phase 7 stub,
  shows "Video assembly is not available yet."
- Switching audience rewrites all segments and resets approvals.
- Approve all supported approves only supported segments.
- Record product failure/success summaries are shown (failure in red).
- Widget state is cleared on project switch so narration boxes show the saved
  text; unsaved text is not silently approved.

Live-LLM actions (check_accuracy / rewrite_segment / write_script / capture)
are mocked; the guide's Phase 5 contracts are already validated by
tests/validate_phase5.py. Run:  python tests/check_review.py
"""
import base64
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "sample_project"
LIVE_DATA = Path(
    os.environ.get(
        "PDB_PHASE6_LIVE_DATA",
        r"C:\Users\kbh64\Downloads\product-demo-builder-master-extracted"
        r"\product-demo-builder-master\data\projects",
    )
)

# A real 1x1 PNG so st.image can read the fake screenshots.
_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ"
    "AAAABJRU5ErkJggg=="
)

errors: list[str] = []
_DATA = Path()  # set by main(); the data dir the page should read


def check(name: str, cond: bool, detail: str = "") -> None:
    status = "ok" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        errors.append(f"{name}: {detail}")


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _make_data_dir() -> Path:
    """A disposable data/projects with two projects from the fixture."""
    tmp = Path(tempfile.mkdtemp(prefix="pdb_phase6_"))
    p1 = tmp / "demo_phase6"
    p2 = tmp / "demo_second"
    for pid in (p1, p2):
        (pid / "screens").mkdir(parents=True)
        (pid / "docs").mkdir(parents=True)

    # P1: full project from the fixture, with one unsupported segment and a
    # custom screenshot name for step 3 (proves the log path wins).
    for name in ("project.json", "steps.json", "brief.json", "action_log.json", "script.json"):
        shutil.copyfile(FIXTURE / name, p1 / name)
    for doc in (FIXTURE / "docs").iterdir():
        shutil.copyfile(doc, p1 / "docs" / doc.name)
    for n in range(1, 9):
        (p1 / "screens" / f"step_{n:02d}.png").write_bytes(_PNG)
    (p1 / "screens" / "custom_03.png").write_bytes(_PNG)

    log = json.loads((p1 / "action_log.json").read_text(encoding="utf-8"))
    for entry in log:
        if entry["step_id"] == 3:
            entry["screenshot"] = "screens/custom_03.png"
    _write_json(p1 / "action_log.json", log)

    script = json.loads((p1 / "script.json").read_text(encoding="utf-8"))
    seg7 = next(s for s in script["segments"] if s["segment_id"] == 7)
    seg7["supported"] = False
    seg7["support_reason"] = "Simulated: claim not backed by the sources."
    _write_json(p1 / "script.json", script)

    # P2: setup only, no script, no screenshots, brief audience investor.
    proj2 = {
        "project_id": "demo_second",
        "demo_name": "Second demo",
        "app_url": "http://localhost:8600",
        "login_required": True,
        "created_at": "2026-11-17T00:00:00",
    }
    brief2 = {"audience": "investor", "goal": "Show market fit", "preset": "social_60s", "tone": "confident"}
    _write_json(p2 / "project.json", proj2)
    _write_json(p2 / "brief.json", brief2)
    return tmp


def _read_script(project_id: str) -> dict:
    global _DATA
    return json.loads((_DATA / project_id / "script.json").read_text(encoding="utf-8"))


def _load_page_module():
    """Import pages/2_Review.py with a streamlit shim so the pure helpers can
    be exercised without running the UI. Returns (module, restore_fn)."""
    shim = types.ModuleType("streamlit")

    class _Dummy:
        def __init__(self, *a, **k):
            pass

        def __call__(self, *a, **k):
            return _Dummy()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __getattr__(self, name):
            return _Dummy()

    shim.session_state = {}

    def _shim_attr(name):
        return _Dummy()

    shim.__getattr__ = _shim_attr
    sys.modules["streamlit"] = shim

    spec = importlib.util.spec_from_file_location("review_page", REPO / "pages" / "2_Review.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def restore():
        del sys.modules["streamlit"]
        sys.modules.pop("review_page", None)

    return mod, restore


# ---------------------------------------------------------------------------
# Part A: pure helpers (streamlit shim)
# ---------------------------------------------------------------------------
def part_a(data_dir: Path) -> None:
    print("Part A — helper logic against disposable fixture data")
    import config

    config.DATA_DIR = data_dir  # the helpers resolve ids under this root
    mod, restore = _load_page_module()
    try:
        p1, p2 = "demo_phase6", "demo_second"

        script = mod._load_script(p1)
        check("_load_script returns 8 segments", len(script["segments"]) == 8,
              f"got {len(script['segments'])}")
        check("script format fields", script.get("audience") == "executive"
              and script.get("status") == "draft")
        check("_load_script on project without script -> None",
              mod._load_script(p2) is None)

        check("_current_audience from script", mod._current_audience(p1) == "executive")
        check("_current_audience falls back to brief", mod._current_audience(p2) == "investor")

        steps = mod._steps_by_id(p1)
        check("_steps_by_id loads 8 steps", len(steps) == 8 and 7 in steps)

        check("_word_count", mod._word_count("a b c") == 3)
        check("_time_range normal", mod._time_range({"start_s": 1.5, "end_s": 3.5})
              == "1.5s – 3.5s of recording")
        check("_time_range broken", mod._time_range({"start_s": "x"}) == "–")

        segs = script["segments"]
        seg1, seg3 = segs[0], segs[2]
        shot1 = mod._screenshot(p1, seg1)
        check("screenshot uses action_log path", shot1 is not None
              and shot1.name == "step_01.png", str(shot1))
        shot3 = mod._screenshot(p1, seg3)
        check("action_log path wins over convention", shot3 is not None
              and shot3.name == "custom_03.png", str(shot3))
        check("missing screenshot -> None",
              mod._screenshot(p2, {"step_id": 1, "start_s": 0, "end_s": 1}) is None)

        mod.st.session_state["review_narration_1"] = "stale"
        mod.st.session_state["review_request_7"] = "stale"
        mod.st.session_state["review_audience"] = "technical"
        mod._clear_widgets()
        leftovers = [k for k in mod.st.session_state
                     if k.startswith(("review_narration_", "review_request_"))
                     or k == "review_audience"]
        check("_clear_widgets drops narration/request/audience keys", not leftovers,
              str(leftovers))

        mod._flash("success", "hello")
        check("flash round-trip", mod._pop_flash() == ("success", "hello"))
    finally:
        restore()


# ---------------------------------------------------------------------------
# Part B: full page runs (streamlit AppTest)
# ---------------------------------------------------------------------------
def _make_app():
    from streamlit.testing.v1 import AppTest

    return AppTest.from_file(str(REPO / "pages" / "2_Review.py"), default_timeout=60)


def _select_project(at, label: str) -> bool:
    try:
        at.selectbox(key="review_choice").select(label).run()
        return True
    except Exception as exc:  # noqa: BLE001
        errors.append(f"select project {label!r}: {exc}")
        return False


def _select_audience(at, raw: str, label: str) -> bool:
    try:
        sb = at.selectbox(key="review_audience")
        if label in sb.options:
            sb.select(label).run()
        else:
            sb.select(raw).run()
        return True
    except Exception as exc:  # noqa: BLE001
        errors.append(f"select audience {raw!r}: {exc}")
        return False


def _has_widget(at, kind: str, key: str) -> bool:
    try:
        return getattr(at, kind)(key=key).key == key
    except Exception:  # noqa: BLE001 - missing widget
        return False


def _no_exceptions(at, name: str) -> None:
    exc = list(at.exception)
    check(f"{name}: no script exceptions", not exc,
          "; ".join(e.value for e in exc[:3]))


def part_b_fixture(data_dir: Path) -> None:
    from core import capture as _capture_mod
    from core import script_engine as _engine_mod
    from core.llm_client import LLMClientError

    global _DATA
    _DATA = data_dir
    p1 = data_dir / "demo_phase6"
    proj1 = json.loads((p1 / "project.json").read_text(encoding="utf-8"))
    label1 = f'{proj1["demo_name"]} — {p1.name}'  # dropdown labels use the folder name
    label2 = "Second demo — demo_second"

    # Mock the live-LLM engine per guide contract; record calls.
    calls: list[tuple] = []

    def fake_check_accuracy(pid):
        return []

    def fake_rewrite(pid, segment_id, request=None):
        calls.append(("rewrite_segment", pid, segment_id, request))
        script = _read_script(pid)
        for s in script["segments"]:
            if s["segment_id"] == segment_id:
                s["narration"] = f"Rewritten ({request or 'standard'})"
                s["approved"] = False
                s["supported"] = True
        script["status"] = "draft"
        _write_json(_DATA / pid / "script.json", script)

    def fake_write(pid, audience=None):
        calls.append(("write_script", pid, audience))
        script = _read_script(pid)
        script["audience"] = audience or script.get("audience")
        for s in script["segments"]:
            s["approved"] = False
        script["status"] = "draft"
        _write_json(_DATA / pid / "script.json", script)
        return script

    def fake_capture_ok(pid, replay=False):
        calls.append(("run_capture", pid, replay))
        return {"steps_ok": 8, "steps_failed": 0, "first_failure": ""}

    _engine_mod.check_accuracy = fake_check_accuracy
    _engine_mod.rewrite_segment = fake_rewrite
    _engine_mod.write_script = fake_write
    _capture_mod.run_capture = fake_capture_ok

    print("Part B — AppTest runs on disposable fixture data")

    # B1: initial render.
    at = _make_app()
    at.run()
    _no_exceptions(at, "initial render (no project)")
    if not _select_project(at, label1):
        return
    _no_exceptions(at, "project selected; 8 cards render")
    check("8 narration text areas", len(at.text_area) == 8,
          f"got {len(at.text_area)}")
    check("8 word-count captions",
          sum(1 for c in at.caption if " words" in c.value) == 8)
    check("approval bar shows 0 of 8",
          any("### 0 of 8 segments approved" in m.value for m in at.markdown))
    build = at.button(key="review_build")
    check("Build video disabled at 0/8", build.disabled is True)
    check("unsupported warning shown for segment 7",
          any("Not supported by the documentation" in m.value for m in at.markdown))
    check("unsupported reason shown on segment 7",
          any("Simulated: claim not backed by the sources." in m.value for m in at.markdown))
    check("approve_all button present", _has_widget(at, "button", "review_approve_all"))
    for n in range(1, 9):
        present = (_has_widget(at, "button", f"review_save_{n}")
                   and _has_widget(at, "button", f"review_rewrite_{n}")
                   and _has_widget(at, "button", f"review_approve_{n}"))
        check(f"card {n} buttons present", present)

    # B2: widget state is per project — unsaved edits are dropped on switch.
    at.text_area(key="review_narration_1").input("UNSAVED TYPED TEXT").run()
    check("typed text lands in widget state",
          at.text_area(key="review_narration_1").value == "UNSAVED TYPED TEXT")
    if _select_project(at, label2):
        _no_exceptions(at, "switch to project without a script")
        check("no-script info shown", any("No script yet" in i.value for i in at.info))
        check("narration widget key cleared on switch",
              "review_narration_1" not in at.session_state)
    _select_project(at, label1)
    saved = _read_script("demo_phase6")["segments"][0]["narration"]
    widget = at.text_area(key="review_narration_1").value
    check("narration box shows saved text after switch-back", widget == saved,
          f"widget={widget!r} file={saved!r}")

    # B3: Save edit updates script.json, resets approval, marks draft.
    new_text = "Edited narration number one."
    at.text_area(key="review_narration_1").input(new_text).run()
    at.button(key="review_save_1").click().run()
    _no_exceptions(at, "save edit")
    script = _read_script("demo_phase6")
    seg1 = script["segments"][0]
    check("saved narration persisted", seg1["narration"] == new_text)
    check("save edit resets approved", seg1["approved"] is False)
    check("save edit returns status to draft", script["status"] == "draft")
    check("success flash on save", any("saved and re-checked" in e.value for e in at.success))

    # B4: save still persists when the accuracy re-check fails (endpoints down).
    def check_accuracy_broken(pid):
        raise LLMClientError("simulated endpoint failure")

    _engine_mod.check_accuracy = check_accuracy_broken
    new2 = "Edited even with the endpoint down."
    at.text_area(key="review_narration_1").input(new2).run()
    at.button(key="review_save_1").click().run()
    script = _read_script("demo_phase6")
    check("narration persisted despite check failure",
          script["segments"][0]["narration"] == new2)
    check("endpoint failure surfaced in red",
          any("could not finish" in e.value for e in at.error),
          str([e.value for e in at.error]))
    _engine_mod.check_accuracy = fake_check_accuracy

    # B5: Rewrite changes one segment only, passes the request through.
    at.text_input(key="review_request_3").input("make it shorter").run()
    before = {s["segment_id"]: s["narration"] for s in _read_script("demo_phase6")["segments"]}
    at.button(key="review_rewrite_3").click().run()
    _no_exceptions(at, "rewrite segment 3")
    after_map = {s["segment_id"]: s for s in _read_script("demo_phase6")["segments"]}
    check("rewrite changed only segment 3",
          before[3] != after_map[3]["narration"]
          and all(before[i] == after_map[i]["narration"] for i in before if i != 3))
    check("rewrite request passed through",
          any(c[0] == "rewrite_segment" and c[2] == 3 and c[3] == "make it shorter" for c in calls))
    check("rewrite resets approval and status",
          after_map[3]["approved"] is False and _read_script("demo_phase6")["status"] == "draft")

    # B6: switching audience rewrites everything and resets approvals.
    before6 = {s["segment_id"]: s["narration"] for s in _read_script("demo_phase6")["segments"]}
    if _select_audience(at, "technical", "Technical"):
        at.button(key="review_audience_write").click().run()
        _no_exceptions(at, "rewrite for audience")
        script = _read_script("demo_phase6")
        check("audience switched to technical", script["audience"] == "technical")
        check("write_script called with audience",
              any(c[0] == "write_script" and c[2] == "technical" for c in calls))
        check("all approvals reset", all(s["approved"] is False for s in script["segments"]))

    # B7: Approve persists; approve all supported skips unsupported.
    at.button(key="review_approve_2").click().run()
    script = _read_script("demo_phase6")
    check("approve segment 2 persists", script["segments"][1]["approved"] is True)
    _select_project(at, label1)  # re-render after rerun
    check("approval bar shows 1 of 8",
          any("### 1 of 8 segments approved" in m.value for m in at.markdown))
    at.button(key="review_approve_all").click().run()
    script = {s["segment_id"]: s for s in _read_script("demo_phase6")["segments"]}
    check("approve all supported approves 7 segments",
          all(script[i]["approved"] is True for i in range(1, 7))
          and script[8]["approved"] is True)
    check("unsupported segment stays unapproved",
          script[7]["approved"] is False)

    # B8: Build video disabled until all approved; then works with Phase 7 stub.
    at = _make_app()
    at.run()
    _select_project(at, label1)
    build = at.button(key="review_build")
    check("Build video still disabled (not all approved)", build.disabled is True)
    at.button(key="review_approve_7").click().run()
    at = _make_app()
    at.run()
    _select_project(at, label1)
    build = at.button(key="review_build")
    check("Build video enabled once all approved", build.disabled is False)
    at.button(key="review_build").click().run()
    _no_exceptions(at, "build video (Phase 7 stub)")
    check("build saves status approved", _read_script("demo_phase6")["status"] == "approved")
    check("build shows Phase 7 fallback message",
          any("Video assembly is not available yet." in i.value for i in at.info))

    # B9: Record product summaries (failure in red, stop; success).
    at = _make_app()
    at.run()
    _select_project(at, label1)
    at.button(key="review_record").click().run()
    check("capture success summary shown",
          any("all 8 steps verified ok" in e.value for e in at.success))

    def capture_partial(pid, replay=False):
        return {"steps_ok": 3, "steps_failed": 5, "first_failure": "step 4 broke"}

    _capture_mod.run_capture = capture_partial
    at = _make_app()
    at.run()
    _select_project(at, label1)
    at.button(key="review_record").click().run()
    check("capture failure reason shown in red",
          any("Recording stopped after 3 of 8 steps ok" in e.value and "step 4 broke" in e.value
              for e in at.error))

    def capture_raise(pid, replay=False):
        raise RuntimeError("simulated capture crash")

    _capture_mod.run_capture = capture_raise
    at = _make_app()
    at.run()
    _select_project(at, label1)
    at.button(key="review_record").click().run()
    check("capture exception shown in red",
          any("Recording failed: simulated capture crash" in e.value for e in at.error))


def part_b_live(data_dir: Path) -> None:
    """Render-only pass on a real project with real screenshots (optional)."""
    global _DATA
    _DATA = data_dir
    pid = "phase5_test"
    folder = data_dir / pid
    if not (folder / "script.json").is_file():
        print(f"Part B (live data) — skipped: no {pid} project at {data_dir}")
        return
    proj = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    label = f'{proj.get("demo_name", "Untitled demo")} — {pid}'
    n_shots = len(list((folder / "screens").glob("*.png"))) if (folder / "screens").is_dir() else 0
    print(f"Part B — render-only pass on real project {pid} ({n_shots} screenshots)")
    at = _make_app()
    at.run()
    if not _select_project(at, label):
        return
    _no_exceptions(at, f"{pid}: cards render with real screenshots")
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    n = len(script["segments"])
    check(f"one card per segment on live data ({n})", len(at.text_area) == n,
          f"got {len(at.text_area)}")
    check("live data: word-count captions",
          sum(1 for c in at.caption if " words" in c.value) == n)
    unsup = [s["segment_id"] for s in script["segments"] if not s.get("supported")]
    if unsup:
        check(f"live data: warning shown for unsupported segment(s) {unsup}",
              any("Not supported by the documentation" in m.value for m in at.markdown))
    else:
        print("  (live data has no unsupported segments; warning check skipped)")


def main() -> None:
    data_dir = _make_data_dir()
    live = LIVE_DATA if LIVE_DATA.is_dir() else None
    # Real data first: config reads DATA_DIR from the environment on import.
    os.environ["DATA_DIR"] = str(live or data_dir)
    sys.path.insert(0, str(REPO))
    import config

    part_a(data_dir)
    if live is not None:
        config.DATA_DIR = live  # storage reads this attribute at call time
        part_b_live(live)
    config.DATA_DIR = data_dir
    part_b_fixture(data_dir)

    print("\nRESULT:", "PASS" if not errors else f"FAIL ({len(errors)} checks failed)")
    for e in errors:
        print("  -", e)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
