"""Checks each captured screen with the vision model. Owned by Phase 4.

verify_step(screenshot_path, expected_screen) asks core/llm_client.vision()
whether the screenshot shows the expected screen and returns
{"matches": bool, "reason": str}.
"""
import json
import re

from core.llm_client import LLMClientError, vision


def _parse_reply(reply: str) -> dict:
    """Parse {"matches": bool, "reason": str} from the vision reply, tolerantly."""
    text = (reply or "").strip()
    if not text:
        return {"matches": False, "reason": "the vision model returned an empty reply"}
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "matches" in data:
            if type(data["matches"]) is not bool:
                return {"matches": False, "reason": "the vision model returned an invalid verdict"}
            return {"matches": data["matches"], "reason": str(data.get("reason", ""))}
    except json.JSONDecodeError:
        pass
    # Fallback: pull the two fields out of surrounding prose.
    match = re.search(r'"matches"\s*:\s*(true|false)', text, flags=re.IGNORECASE)
    reason = re.search(r'"reason"\s*:\s*"([^"]*)"', text)
    if match:
        return {
            "matches": match.group(1).lower() == "true",
            "reason": reason.group(1) if reason else "",
        }
    return {"matches": False, "reason": f"could not parse the vision reply: {text[:120]}"}


def verify_step(screenshot_path: str, expected_screen: str) -> dict:
    """Ask the vision model whether the screenshot shows the expected screen.

    Returns {"matches": true or false, "reason": short text}.
    """
    question = (
        f'Does this screenshot show: {expected_screen}? '
        'Answer with JSON only in exactly this shape: '
        '{"matches": true or false, "reason": "one short sentence explaining why"}.'
    )
    try:
        reply = vision(question, screenshot_path)
    except LLMClientError as err:
        raise LLMClientError(f"Screen verification failed: {err}") from err
    return _parse_reply(reply)
