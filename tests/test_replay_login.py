"""Replay of the demo login: placeholders only, on the product's origin, password into password fields."""
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
from core import capture, history, storage

PROJECT = "login_demo"
APP_URL = "http://localhost:8600"
DEMO_USERNAME = "replay-user@example.test"
DEMO_PASSWORD = "Replay-Secret-4821"

LOGIN_STEPS = [
    {"step_id": 1, "instruction": "Type the demo email", "action": "type",
     "target": "label=Email", "value": "{{DEMO_USERNAME}}", "expected_screen": "Email filled in"},
    {"step_id": 2, "instruction": "Type the demo password", "action": "type",
     "target": "label=Password", "value": "{{DEMO_PASSWORD}}", "expected_screen": "Password hidden"},
    {"step_id": 3, "instruction": "Click Sign in", "action": "click",
     "target": "text=Sign in", "value": None, "expected_screen": "Projects list"},
]

FIELD_TYPES = {"label=Email": "email", "label=Password": "password", "label=Notes": "text"}


class FakePage:
    """A page that records typing and reports the type of the focused field."""

    def __init__(self, landing_url):
        self.url = "about:blank"
        self.landing_url = landing_url
        self.video = None
        self.typed = []
        self.pointed_target = None
        self.focused_target = None
        self.mouse = SimpleNamespace(click=self._click)
        self.keyboard = SimpleNamespace(type=lambda text, **kwargs: self.typed.append(text))

    def _click(self, *args):
        self.focused_target = self.pointed_target

    def add_init_script(self, *args):
        pass

    def goto(self, *args, **kwargs):
        self.url = self.landing_url

    def evaluate(self, script):
        return FIELD_TYPES.get(self.focused_target) == "password"

    def screenshot(self, path):
        with open(path, "wb") as handle:
            handle.write(b"fake screenshot")


@pytest.fixture
def login_project(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(capture.config, "DEMO_USERNAME", DEMO_USERNAME)
    monkeypatch.setattr(capture.config, "DEMO_PASSWORD", DEMO_PASSWORD)
    storage.create_project(PROJECT)
    storage.write_project(PROJECT, {"project_id": PROJECT, "app_url": APP_URL})
    return tmp_path


def _run_replay(monkeypatch, steps, landing_url):
    storage.write_steps(PROJECT, [dict(step) for step in steps])
    page = FakePage(landing_url)
    context = SimpleNamespace(new_page=lambda: page, close=lambda: None)
    browser = SimpleNamespace(new_context=lambda **kwargs: context, close=lambda: None)

    class Manager:
        def __enter__(self):
            return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: browser))

        def __exit__(self, *args):
            return False

    def point_at(page_object, target):
        page_object.pointed_target = target
        return {"x": 0, "y": 0, "width": 1, "height": 1}

    monkeypatch.setattr(capture, "sync_playwright", Manager)
    monkeypatch.setattr(capture, "_interactive_box", point_at)
    monkeypatch.setattr(capture, "_smooth_move", lambda page_object, pos, x, y: pos)
    monkeypatch.setattr(capture, "_settle", lambda page_object: None)
    monkeypatch.setattr(capture, "verify_step", lambda *args: {"matches": True, "reason": ""})
    monkeypatch.setattr(capture, "plan_step", lambda *args, **kwargs: pytest.fail("planner called"))
    result = capture.run_capture(PROJECT, replay=True)
    return page, result


def _assert_no_credentials_in_files(root):
    for path in root.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert DEMO_USERNAME.encode() not in content, f"username written to {path}"
            assert DEMO_PASSWORD.encode() not in content, f"password written to {path}"


def test_placeholder_login_replay_succeeds_on_matching_origin(login_project, monkeypatch, capsys):
    page, result = _run_replay(monkeypatch, LOGIN_STEPS, APP_URL + "/login")

    assert result == {"steps_ok": 3, "steps_failed": 0, "first_failure": None}
    assert page.typed == [DEMO_USERNAME, DEMO_PASSWORD]
    saved = storage.read_steps(PROJECT)
    assert [step["value"] for step in saved[:2]] == ["{{DEMO_USERNAME}}", "{{DEMO_PASSWORD}}"]
    printed = capsys.readouterr()
    assert DEMO_USERNAME not in printed.out + printed.err
    assert DEMO_PASSWORD not in printed.out + printed.err
    _assert_no_credentials_in_files(login_project)


def test_same_login_steps_refused_on_different_origin(login_project, monkeypatch, capsys):
    page, result = _run_replay(monkeypatch, LOGIN_STEPS, "https://other.example/login")

    assert page.typed == []
    assert result["steps_ok"] == 0 and result["steps_failed"] == 1
    assert "origin" in result["first_failure"]
    printed = capsys.readouterr()
    assert DEMO_USERNAME not in printed.out and DEMO_PASSWORD not in printed.out
    _assert_no_credentials_in_files(login_project)


def test_redirect_to_other_origin_after_focus_types_nothing(login_project, monkeypatch):
    storage.write_steps(PROJECT, [dict(step) for step in LOGIN_STEPS])
    page = FakePage(APP_URL + "/login")
    page.url = APP_URL + "/login"
    page.mouse = SimpleNamespace(click=lambda *args: setattr(page, "url", "https://other.example/"))
    monkeypatch.setattr(capture, "_interactive_box", lambda *args: {"x": 0, "y": 0, "width": 1, "height": 1})
    monkeypatch.setattr(capture, "_smooth_move", lambda page_object, pos, x, y: pos)
    token = capture._replay_credential_origin.set(capture._url_origin(APP_URL))
    try:
        with pytest.raises(ValueError) as caught:
            capture._perform_action(page, (0, 0), dict(LOGIN_STEPS[1]), LOGIN_STEPS[1])
    finally:
        capture._replay_credential_origin.reset(token)
    assert page.typed == []
    assert "Replay step 2" in str(caught.value) and "origin" in str(caught.value)


@pytest.mark.parametrize("target", ["label=Email", "label=Password", "#username", 'input[type="email"]'])
def test_literal_credential_value_refused(target):
    steps = [{"step_id": 1, "action": "type", "target": target, "value": DEMO_PASSWORD}]
    with pytest.raises(ValueError) as caught:
        capture.validate_replay_steps(steps, APP_URL)
    message = str(caught.value)
    assert message.startswith("Replay step 1 ")
    assert "credential" in message
    assert DEMO_PASSWORD not in message


@pytest.mark.parametrize("value", ["{{DEMO_USERNAME}} ", "x{{DEMO_PASSWORD}}", "{{DEMO_USERNAME}}{{DEMO_PASSWORD}}"])
def test_placeholder_must_be_the_whole_value(value):
    steps = [{"step_id": 1, "action": "type", "target": "label=Notes", "value": value}]
    with pytest.raises(ValueError, match="Replay step 1 .*placeholder"):
        capture.validate_replay_steps(steps, APP_URL)


def test_placeholder_refused_when_product_address_unknown():
    with pytest.raises(ValueError, match="Replay step 1 .*address"):
        capture.validate_replay_steps([dict(LOGIN_STEPS[0])], None)


@pytest.mark.parametrize("target", ["label=Email", "label=Notes"])
def test_password_placeholder_into_non_password_field_refused(login_project, monkeypatch, target):
    steps = [{"step_id": 1, "instruction": "Type the password", "action": "type",
              "target": target, "value": "{{DEMO_PASSWORD}}", "expected_screen": "Filled"}]
    capture.validate_replay_steps(steps, APP_URL)  # allowed before the browser starts

    page, result = _run_replay(monkeypatch, steps, APP_URL + "/login")

    assert page.typed == []
    assert result["steps_ok"] == 0
    assert "Replay step 1" in result["first_failure"]
    assert "password field" in result["first_failure"]
    _assert_no_credentials_in_files(login_project)


@pytest.mark.parametrize("target", [
    "label=One-time code", "#otp", "label=Verification code", 'input[name="2fa"]',
    "label=Two-factor code", "label=Passcode", "label=Security code",
])
@pytest.mark.parametrize("value", ["123456", "{{DEMO_PASSWORD}}"])
def test_verification_code_fields_still_refused(target, value):
    steps = [{"step_id": 4, "action": "type", "target": target, "value": value}]
    with pytest.raises(ValueError) as caught:
        capture.validate_replay_steps([{"step_id": n, "action": "wait"} for n in range(1, 4)] + steps, APP_URL)
    message = str(caught.value)
    assert message.startswith("Replay step 4 ")
    assert "verification code" in message and "replayed automatically" in message


def test_sample_project_login_steps_pass_preflight():
    fixture = Path(__file__).resolve().parent / "fixtures" / "sample_project" / "steps.json"
    steps = json.loads(fixture.read_text(encoding="utf-8"))
    capture.validate_replay_steps(steps, "http://localhost:8600")


@pytest.mark.parametrize("bad_step,expected", [
    ({"step_id": 1, "instruction": "Type code", "action": "type", "target": "#otp",
      "value": "123456", "expected_screen": "Done"}, "verification code"),
    ({"step_id": 1, "instruction": "Type email", "action": "type", "target": "label=Email",
      "value": DEMO_USERNAME, "expected_screen": "Done"}, "credential field"),
])
def test_output_readiness_shows_plain_replay_reason(login_project, monkeypatch, bad_step, expected):
    if shutil.which("ffprobe") is None:
        pytest.skip("ffprobe required")
    project = storage.project_path(PROJECT)
    storage.write_steps(PROJECT, [bad_step])
    storage.write_brief(PROJECT, {"audience": "new_user", "preset": "website_3min"})
    (project / "docs" / "guide.md").write_text("# Guide\n\nSign in to start.", encoding="utf-8")
    monkeypatch.setattr(history, "_fingerprints", lambda project_folder: {})
    monkeypatch.setattr(history, "_validated_sources", lambda *args: None)

    ready, reason = history.regeneration_ready(PROJECT)

    assert ready is False
    assert reason.startswith("Replay step 1 ") and expected in reason
    assert DEMO_USERNAME not in reason
