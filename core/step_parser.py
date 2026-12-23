"""Turns one documented step into a browser action. Owned by Phase 4.

plan_step(step, page_elements, error=None) asks the LLM (via core/llm_client.py)
for an action, a Playwright target selector and a value, and returns
{"action", "target", "value"}.

Login credentials are never sent to the model: when a step asks for the demo
login, the model returns the placeholders {{DEMO_USERNAME}} or
{{DEMO_PASSWORD}} as the value, which core/capture.py resolves right before
typing.
"""
from core.llm_client import LLMClientError, chat

ACTIONS = ("navigate", "click", "type", "select", "wait")

_SYSTEM_PROMPT = """You turn one step of a recorded product demo into a single browser action.
Reply with valid JSON only, in exactly this shape:
{"action": "<action>", "target": "<playwright selector>", "value": <text or null>}

action is one of: "navigate", "click", "type", "select", "wait".
- "click": target is a Playwright selector for the button or link to click, built
  from its visible text or label, for example "text=Sign in" or
  'role=button[name="Mark done: Prepare launch checklist"]'.
- "type": target is a Playwright selector for the field to type into, for
  example "label=Email". value is the exact text to type.
- "select": target is a Playwright selector for the dropdown; value is the exact
  visible text of the option to choose.
- "navigate": target is the URL to open (starting with http), value is null.
- "wait": just wait for the page to settle; target and value are null.

Rules:
- Build target selectors only from the visible page elements listed in the
  request. Use the visible text or the label, never ids or classes.
- value is the text to type or the option to select; otherwise null.
- SECURITY: real login credentials are never available to you. When a step asks
  to enter the demo login email, set value to exactly {{DEMO_USERNAME}}; when it
  asks for the demo password, set value to exactly {{DEMO_PASSWORD}}. Never put
  any other email address or password in value."""


def _validate(plan: dict) -> dict:
    """Check the model's answer and return a clean action dict."""
    if not isinstance(plan, dict):
        raise ValueError(f"The model did not return a JSON object (got {type(plan).__name__}).")
    action = str(plan.get("action", "")).strip().lower()
    if action not in ACTIONS:
        raise ValueError(f"The model returned an unknown action {action!r}. Use one of {', '.join(ACTIONS)}.")
    target = plan.get("target")
    if target is not None and not str(target).strip():
        target = None
    value = plan.get("value")
    if action in ("type", "select"):
        if value is None or not str(value).strip():
            raise ValueError(f"Action {action!r} needs a value, but the model returned none.")
        value = str(value)
    elif value is not None and str(value).strip():
        value = str(value)
    else:
        value = None
    if action in ("click", "navigate") and target is None:
        raise ValueError(f"Action {action!r} needs a target, but the model returned none.")
    return {"action": action, "target": str(target) if target is not None else None, "value": value}


def _format_elements(page_elements: list) -> str:
    """Compact, de-duplicated list of visible elements for the prompt."""
    seen = set()
    lines = []
    for e in page_elements:
        role = (e.get("role") or "element").strip()
        label = (e.get("label") or "").strip().replace("\n", " ")[:80]
        key = (role, label)
        if not label or key in seen:
            continue
        seen.add(key)
        lines.append(f"- {role}: {label}")
    if not lines:
        return "- (no visible buttons, links, inputs or selects)"
    return "\n".join(lines[:60])


def plan_step(step: dict, page_elements: list, error: str | None = None) -> dict:
    """Ask the LLM which action performs one step. Returns {"action", "target", "value"}.

    step is one entry of steps.json (instruction and expected_screen are used).
    page_elements is a list of {"role", "label"} for the visible buttons, links,
    inputs and selects on the current page. When error is given (a previous
    attempt failed or the screen did not match), it is included so the model can
    choose a different target.
    """
    instruction = str(step.get("instruction", "")).strip()
    expected = str(step.get("expected_screen", "")).strip()
    if not instruction:
        raise ValueError(f"Step {step.get('step_id')} has no instruction.")

    user = f"Step instruction: {instruction}\n"
    if expected:
        user += f"Expected screen after the step: {expected}\n"
    user += "Visible page elements (role: label):\n" + _format_elements(page_elements)
    user += "\nReturn the single action JSON now."
    if error:
        user += f"\nA previous attempt failed with: {error}. Fix the plan, e.g. choose a different target."

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
    try:
        reply = chat(messages, json_mode=True)
    except LLMClientError as err:
        raise LLMClientError(f"Step planning failed for {instruction!r}: {err}") from err
    if not isinstance(reply, dict):
        raise ValueError(f"The model did not return a JSON object (got {type(reply).__name__}).")
    return _validate(reply)
