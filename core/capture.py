"""Runs the recorded steps in a real browser and records the screen. Owned by Phase 4.

run_capture(project_id, replay=False) reads project.json and steps.json, plans
each step with the LLM (or replays stored actions when replay=True), performs
the actions in Chromium at a human-like pace, records a video, screenshots and
verifies every screen with the vision model, and writes action_log.json plus
the chosen actions back into steps.json.

Login credentials are read from config.py right before typing and are never
written to any file and never sent to any model.
"""
from core.project_lock import locked_project
import re
import shutil
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

import config
from core import storage
from core.llm_client import LLMClientError
from core.step_parser import ACTIONS, plan_step
from core.verifier import verify_step

VIEWPORT_W, VIEWPORT_H = 1280, 720
MOUSE_MAX_X = VIEWPORT_W / 2
MOUSE_MAX_Y = VIEWPORT_H / 2
TYPE_DELAY_S = 1.0 / 12.0  # about 12 characters per second
SETTLE_S = 1.2
MOVE_STEPS = 25
MOVE_DURATION_S = 0.6

_CURSOR_JS = r"""
(() => {
  const make = (id, extra) => {
    const el = document.createElement('div');
    el.id = id;
    Object.assign(el.style, Object.assign({
      position: 'fixed', left: '0px', top: '0px', width: '20px', height: '20px',
      borderRadius: '50%', pointerEvents: 'none', zIndex: '2147483647',
      transform: 'translate(-50%, -50%)', display: 'none',
    }, extra));
    return el;
  };
  const dot = make('pdb-cursor-dot', {
    background: 'rgba(255, 64, 64, 0.45)', border: '2px solid rgba(255, 255, 255, 0.95)',
    boxShadow: '0 0 8px rgba(0, 0, 0, 0.45)',
  });
  const ring = make('pdb-cursor-ring', {
    border: '3px solid rgba(255, 64, 64, 0.95)',
  });
  // The ring is animated with requestAnimationFrame and inline styles (not a
  // CSS keyframe animation): the screen recorder only captures main-thread
  // frames, and compositor-only animations never show up in the video.
  let ringTimer = null;
  const pulseRing = (x, y) => {
    ring.style.display = 'block';
    ring.style.left = x + 'px';
    ring.style.top = y + 'px';
    if (ringTimer) cancelAnimationFrame(ringTimer);
    const t0 = performance.now();
    ringTimer = requestAnimationFrame(function step(now) {
      const t = (now - t0) / 500; // 0..1 over 0.5 seconds
      if (t >= 1) {
        ring.style.display = 'none';
        ring.style.transform = 'translate(-50%, -50%)';
        ring.style.opacity = '1';
        ringTimer = null;
        return;
      }
      const scale = 1 + 1.8 * t; // grows to 2.8x
      ring.style.transform = `translate(-50%, -50%) scale(${scale.toFixed(3)})`;
      ring.style.opacity = String(1 - t);
      ringTimer = requestAnimationFrame(step);
    });
    // Safety net if animation frames stall: hide the ring eventually anyway.
    setTimeout(() => { ring.style.display = 'none'; }, 600);
  };
  const POS_KEY = 'pdb-cursor-pos';
  const restorePos = () => {
    try { return JSON.parse(sessionStorage.getItem(POS_KEY) || 'null'); } catch (e) { return null; }
  };
  const mount = () => {
    if (document.getElementById('pdb-cursor-dot')) return; // already mounted
    document.body.appendChild(dot);
    document.body.appendChild(ring);
    // The page was just (re)created: put the dot back where the mouse was so
    // it survives navigations between steps.
    const saved = restorePos();
    if (saved) {
      dot.style.display = 'block';
      dot.style.left = saved[0] + 'px';
      dot.style.top = saved[1] + 'px';
    }
  };
  // Init scripts run before the document is parsed: head/body may not exist
  // yet, so wait for DOMContentLoaded (with a load fallback for late runs).
  if (document.body && document.head) mount();
  else {
    document.addEventListener('DOMContentLoaded', mount);
    window.addEventListener('load', mount);
  }
  document.addEventListener('mousemove', (e) => {
    dot.style.display = 'block';
    dot.style.left = e.clientX + 'px';
    dot.style.top = e.clientY + 'px';
    try { sessionStorage.setItem(POS_KEY, JSON.stringify([e.clientX, e.clientY])); } catch (e) {}
  });
  // On clicks that navigate (form submit buttons, links) the page would be
  // replaced before the ring animation is captured, so hold the navigation
  // for one ring duration and then continue it.
  const NAV_HOLD_MS = 550;
  document.addEventListener('click', (e) => {
    pulseRing(e.clientX, e.clientY);
    if (e.defaultPrevented) return;
    const target = e.target;
    const getClosest = target.closest ? (sel) => target.closest(sel) : () => null;
    const button = getClosest('button[type="submit"], button:not([type]), input[type="submit"]');
    if (button && button.form) {
      e.preventDefault();
      const form = button.form;
      setTimeout(() => {
        if (form.isConnected) {
          if (form.requestSubmit) form.requestSubmit(button); else form.submit();
        }
      }, NAV_HOLD_MS);
      return;
    }
    const link = getClosest('a[href]');
    if (link) {
      e.preventDefault();
      const href = link.getAttribute('href');
      setTimeout(() => { location.href = href; }, NAV_HOLD_MS);
    }
  });
})();
"""


class CaptureError(RuntimeError):
    """A step could not be planned or performed."""


def _collect_page_elements(page) -> list:
    """Visible buttons, links, inputs and selects as [{"role", "label"}].

    Only visible text and labels are collected - never field values, so the
    model never sees a typed password.
    """
    return page.evaluate(
        """() => {
          const out = [];
          for (const el of document.querySelectorAll('button, a[href], input, select, textarea')) {
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) continue;
            if (r.bottom < 0 || r.top > window.innerHeight || r.right < 0 || r.left > window.innerWidth) continue;
            const tag = el.tagName.toLowerCase();
            let role = tag;
            if (tag === 'a') role = 'link';
            else if (tag === 'input') {
              const t = (el.type || 'text').toLowerCase();
              role = t === 'checkbox' ? 'checkbox' : t === 'radio' ? 'radio' : 'input';
            }
            let label = '';
            if (el.id) {
              const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
              if (l) label = (l.innerText || '').trim();
            }
            if (!label && el.getAttribute('aria-label')) label = el.getAttribute('aria-label').trim();
            if (!label && el.getAttribute('placeholder')) label = el.getAttribute('placeholder').trim();
            if (!label && (tag === 'button' || tag === 'a')) label = (el.innerText || '').trim().split('\\n')[0].trim();
            out.push({role: role, label: label});
          }
          return out;
        }"""
    )


def _locate(page, target: str):
    """A Playwright locator for a target selector.

    label=<text> and link=<text> are written in the guide and used by the LLM,
    but they are not Playwright selector engines - translate them to the
    get_by_label / get_by_role locator APIs.
    """
    if target.startswith("label="):
        return page.get_by_label(target[len("label="):])
    if target.startswith("link="):
        return page.get_by_role("link", name=target[len("link="):])
    return page.locator(target)


def _visible_boxes(page, target: str) -> list:
    """Bounding boxes of the visible matches for a Playwright selector."""
    locator = _locate(page, target)
    count = locator.count()
    if count == 0:
        raise CaptureError(f"target {target!r} not found on the page")
    boxes = []
    for i in range(count):
        el = locator.nth(i)
        if not el.is_visible():
            continue
        box = el.bounding_box()
        if box:
            boxes.append((el, box))
    if not boxes:
        raise CaptureError(f"target {target!r} is on the page but not visible")
    return boxes


def _interactive_box(page, target: str):
    """Box of the first visible, interactive match (button, link, field, select...)."""
    boxes = _visible_boxes(page, target)
    for el, box in boxes:
        info = el.evaluate(
            "el => ({tag: (el.tagName || '').toLowerCase(), role: el.getAttribute('role') || ''})"
        )
        if info["tag"] in ("button", "a", "input", "select", "textarea") or info["role"] in (
            "button",
            "link",
            "checkbox",
        ):
            return box
    return boxes[0][1]


def _box_center(box) -> tuple:
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _smooth_move(page, cursor_pos, x: float, y: float):
    """Move the mouse in about 25 small moves over 0.6 seconds (smoothstep easing)."""
    for step in range(1, MOVE_STEPS + 1):
        t = step / MOVE_STEPS
        ease = t * t * (3 - 2 * t)
        page.mouse.move(cursor_pos[0] + (x - cursor_pos[0]) * ease,
                        cursor_pos[1] + (y - cursor_pos[1]) * ease)
        time.sleep(MOVE_DURATION_S / MOVE_STEPS)
    return (x, y)


def _resolve_value(raw_value, step) -> str:
    """Replace the credential placeholders just before typing. Never persisted."""
    value = str(raw_value or "")
    if "{{DEMO_USERNAME}}" in value:
        value = value.replace("{{DEMO_USERNAME}}", config.DEMO_USERNAME)
    if "{{DEMO_PASSWORD}}" in value:
        value = value.replace("{{DEMO_PASSWORD}}", config.DEMO_PASSWORD)
    return value


from contextvars import ContextVar

_replay_credential_origin: ContextVar[tuple[str, str, int] | None] = ContextVar('replay_credential_origin', default=None)

USERNAME_PLACEHOLDER = "{{DEMO_USERNAME}}"
PASSWORD_PLACEHOLDER = "{{DEMO_PASSWORD}}"
LOGIN_PLACEHOLDERS = (USERNAME_PLACEHOLDER, PASSWORD_PLACEHOLDER)

_VERIFICATION_FIELD = re.compile(
    r'otp|one.?time|verification.?code|passcode|2fa|two.?factor|mfa|security.?code|auth.?code',
    re.IGNORECASE,
)
_CREDENTIAL_FIELD = re.compile(
    r'password|passwd|username|user.?id|email|e-mail', re.IGNORECASE
)

_FOCUSED_PASSWORD_JS = """() => {
  const el = document.activeElement;
  return !!el && el.tagName === 'INPUT' && (el.type || '').toLowerCase() === 'password';
}"""


def _step_label(step) -> str:
    """'Replay step <id>' for messages, without any typed value."""
    step_id = step.get("step_id") if isinstance(step, dict) else None
    return f"Replay step {step_id}" if type(step_id) is int else "Replay step"


def _origin_stop_message(step) -> str:
    return (f"{_step_label(step)} stopped: the page is not on the product's address "
            "(origin mismatch), so nothing was typed.")


def _perform_action(page, cursor_pos, plan: dict, step) -> tuple:
    """Perform one planned action. Returns the new cursor position."""
    action, target = plan["action"], plan["target"]
    value = plan["value"]

    if action == "wait":
        return cursor_pos
    if action == "navigate":
        if target and target.startswith("http"):
            page.goto(target, wait_until="load", timeout=20000)
        else:
            box = _interactive_box(page, target)
            x, y = _box_center(box)
            cursor_pos = _smooth_move(page, cursor_pos, x, y)
            page.mouse.click(x, y)
        return cursor_pos

    box = _interactive_box(page, target)
    x, y = _box_center(box)
    cursor_pos = _smooth_move(page, cursor_pos, x, y)
    if action == "click":
        page.mouse.click(x, y)
    elif action == "type":
        replay_origin = _replay_credential_origin.get()
        if replay_origin is not None and _url_origin(page.url) != replay_origin:
            raise ValueError(_origin_stop_message(step))
        page.mouse.click(x, y)  # focus the field first
        if replay_origin is not None and _url_origin(page.url) != replay_origin:
            raise ValueError(_origin_stop_message(step))
        if (replay_origin is not None and value == PASSWORD_PLACEHOLDER
                and not page.evaluate(_FOCUSED_PASSWORD_JS)):
            raise ValueError(
                f"{_step_label(step)} stopped: the demo password can only be typed "
                "into a password field, so nothing was typed."
            )
        page.keyboard.type(_resolve_value(value, step), delay=TYPE_DELAY_S * 1000)
    elif action == "select":
        page.mouse.click(x, y)
        locator = _locate(page, target)
        try:
            locator.select_option(label=value)
        except Exception:
            locator.select_option(value=value)
    return cursor_pos


def _settle(page):
    """Wait for the page to settle, then give it 1.2 more seconds."""
    try:
        page.wait_for_load_state("load", timeout=15000)
    except PlaywrightTimeoutError:
        pass
    time.sleep(SETTLE_S)


def _url_origin(url):
    from urllib.parse import urlsplit

    if not isinstance(url, str) or not url or any(ord(c) <= 32 or ord(c) == 127 for c in url) or '\\' in url:
        raise ValueError('Invalid replay origin URL')
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        if scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError('Invalid replay origin URL')
        host = parsed.hostname.encode('idna').decode('ascii').lower()
        port = parsed.port
        if port == 0:
            raise ValueError('Invalid replay origin port')
        return scheme, host, port if port is not None else (443 if scheme == 'https' else 80)
    except (ValueError, UnicodeError) as err:
        raise ValueError('Invalid replay origin URL') from err


def validate_replay_steps(steps, app_url=None):
    """Refuse stored steps that replay cannot perform safely, before any browser starts.

    A type step into a sign-in field is allowed only when its value is exactly
    one of the demo login placeholders; the origin and password-field checks
    then run again at the moment of typing. One-time and verification code
    fields are always refused. Messages name the step and never a value.
    """
    if not isinstance(steps, list) or not steps:
        raise ValueError('Replay requires at least one stored step')
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            raise ValueError(f'Replay step {index} is not an object')
        action, target, value = step.get('action'), step.get('target'), step.get('value')
        if (not isinstance(action, str) or action not in ACTIONS
                or (target is not None and not isinstance(target, str))
                or (value is not None and not isinstance(value, str))
                or (action != 'wait' and (not target or not target.strip()))
                or (action in ('type', 'select') and (not value or not value.strip()))):
            raise ValueError(f'Replay step {index} has a missing or malformed stored action')
        if action == 'type' and _VERIFICATION_FIELD.search(target):
            raise ValueError(
                f'Replay step {index} types into a one-time or verification code field. '
                "These codes change every time, so this step can't be replayed automatically."
            )
        is_placeholder = value in LOGIN_PLACEHOLDERS
        if action == 'type' and _CREDENTIAL_FIELD.search(target) and not is_placeholder:
            raise ValueError(
                f'Replay step {index} types a saved value into a credential field. '
                'Only the demo login placeholders can be replayed.'
            )
        if isinstance(value, str) and any(marker in value for marker in LOGIN_PLACEHOLDERS):
            if action != 'type' or not is_placeholder:
                raise ValueError(
                    f'Replay step {index} uses a demo login placeholder that cannot be replayed. '
                    'A placeholder must be the whole value of a typing step.'
                )
            if app_url is None:
                raise ValueError(
                    f"Replay step {index} types the demo login, but the product's address "
                    'is unknown, so the page cannot be checked first.'
                )
        if app_url is not None and action == 'navigate' and target and target.startswith('http'):
            if _url_origin(target) != _url_origin(app_url):
                raise ValueError(f'Replay step {index} navigation origin mismatch')


def _run_capture_once(project_id: str, replay: bool) -> dict:
    project = storage.read_project(project_id)
    steps = storage.read_steps(project_id)
    if not isinstance(project, dict):
        raise ValueError(f"project.json for {project_id} is not a JSON object")
    if not isinstance(steps, list) or not steps:
        raise ValueError(f"No steps found for project {project_id}")
    app_url = (project.get("app_url") or "").strip()
    if not app_url:
        raise ValueError(f"project.json for {project_id} has no app_url")
    replay_origin = None
    if replay:
        replay_origin = _url_origin(app_url)
        validate_replay_steps(steps, app_url)

    folder = storage.project_path(project_id)
    rec_dir = folder / "recording"
    screens_dir = folder / "screens"
    rec_dir.mkdir(parents=True, exist_ok=True)
    screens_dir.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()  # will be re-set right after the page is created

    action_log = []
    first_failure = None
    steps_ok = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": VIEWPORT_W, "height": VIEWPORT_H},
            record_video_dir=str(rec_dir),
            record_video_size={"width": VIEWPORT_W, "height": VIEWPORT_H},
        )
        page = context.new_page()
        page.add_init_script(_CURSOR_JS)
        start = time.monotonic()  # the recorded video starts with this page
        cursor_pos = [MOUSE_MAX_X, MOUSE_MAX_Y]
        try:
            page.goto(app_url, wait_until="load", timeout=20000)

            for step in steps:
                step_id = step.get("step_id", action_log and action_log[-1]["step_id"] + 1 or 1)
                instruction = step.get("instruction", "")
                print(f"Step {step_id}: {instruction}")
                start_s = round(max(0.0, time.monotonic() - start), 1)

                # a) plan: replay the stored action, or ask the LLM.
                plan = None
                error = None
                if replay:
                    plan = {"action": step["action"], "target": step.get("target"),
                            "value": step.get("value")}
                else:
                    elements = _collect_page_elements(page)
                    try:
                        plan = plan_step(step, elements)
                    except (LLMClientError, ValueError) as err:
                        error = str(err)

                # c)+e) Normal capture may retry; replay never repeats an uncertain action.
                # On the retry, plan_step is called again with the error or the
                # verifier's reason so it can choose a different target.
                verified = False
                note = ""
                screenshot = ""
                for attempt in ((1,) if replay else (1, 2)):
                    if plan is None:
                        try:
                            elements = _collect_page_elements(page)
                            plan = plan_step(step, elements, error=error)
                        except (LLMClientError, ValueError) as err:
                            error = str(err)
                            if attempt == 2:
                                break
                            continue
                    try:
                        if replay and _url_origin(page.url) != replay_origin:
                            raise ValueError('Replay page origin mismatch')
                        token = _replay_credential_origin.set(replay_origin if replay and plan['action'] == 'type' else None)
                        try:
                            cursor_pos = _perform_action(page, cursor_pos, plan, step)
                        finally:
                            _replay_credential_origin.reset(token)
                        _settle(page)
                        if replay and _url_origin(page.url) != replay_origin:
                            raise ValueError('Replay page origin mismatch after action')
                    except Exception as err:  # noqa: BLE001 - any action error triggers the retry
                        error = f"action failed: {err}"
                        plan = None  # force a fresh plan (with the error) on the retry
                        continue
                    shot_name = f"step_{step_id:02d}.png"
                    screenshot = f"screens/{shot_name}"
                    page.screenshot(path=str(screens_dir / shot_name))
                    if replay and _url_origin(page.url) != replay_origin:
                        error = 'action failed: Replay page origin mismatch before verification'
                        plan = None
                        continue
                    try:
                        result = verify_step(str(screens_dir / shot_name),
                                             step.get("expected_screen", ""))
                    except LLMClientError as err:
                        error = f"verification failed: {err}"
                        plan = None
                        continue
                    if result["matches"]:
                        verified = True
                        note = f"recovered after: {error}" if error else ""
                        error = None
                        break
                    error = f"screen did not match: {result['reason']}"
                    plan = None

                end_s = round(max(0.0, time.monotonic() - start), 1)
                status = "ok" if verified else "failed"
                action_log.append({
                    "step_id": step_id,
                    "start_s": start_s,
                    "end_s": end_s,
                    "screenshot": screenshot,
                    "status": status,
                    "verified": verified,
                    "note": note if status == "ok" else (error or ""),
                })

                # f) remember the chosen action in steps.json (never the resolved password).
                if plan:
                    step["action"] = plan["action"]
                    step["target"] = plan["target"]
                    step["value"] = plan["value"]

                if status == "ok" and plan is not None:
                    steps_ok += 1
                    print(f"  ok: {plan['action']}")
                else:
                    first_failure = error
                    print(f"  FAILED: {error}")
                    break  # stop the run on the first failed step
        finally:
            # Turn the browser off so the video file is finalized, then rename it.
            video_path = None
            try:
                if page.video:
                    video_path = Path(str(page.video.path()))
            except Exception:  # noqa: BLE001 - video path may be gone after close
                pass
            context.close()
            browser.close()
            if video_path and video_path.is_file():
                final = rec_dir / "video.webm"
                if final.exists():
                    final.unlink()
                shutil.move(str(video_path), str(final))

    storage.write_action_log(project_id, action_log)
    storage.write_steps(project_id, steps)
    return {"steps_ok": steps_ok, "steps_failed": len(action_log) - steps_ok,
            "first_failure": first_failure}


@locked_project
def run_capture(project_id: str, replay: bool = False) -> dict:
    """Record a demo of one project. Returns {"steps_ok", "steps_failed", "first_failure"}."""
    return _run_capture_once(project_id, replay)
