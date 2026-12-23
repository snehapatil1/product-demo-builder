"""Calls to the class endpoints. Every other phase uses these four functions.

    chat(messages, json_mode=False) -> str, or parsed JSON when json_mode is True
    vision(prompt, image_path)      -> str
    embed(texts)                    -> list of embedding vectors
    speak(text, out_path)           -> length of the saved .wav file in seconds

Endpoint URLs, model names and the key come from config.py (.env).
"""
import base64
import json
import mimetypes
import re
import wave
from pathlib import Path

from openai import OpenAI

import config

TIMEOUT_S = 120


class LLMClientError(RuntimeError):
    """Raised when a class endpoint call fails. The message names the endpoint."""


_clients: dict = {}


def _client(label: str, base_url: str, model: str, url_var: str, model_var: str) -> OpenAI:
    if not base_url:
        raise LLMClientError(f"The {label} endpoint is not configured: set {url_var} in .env.")
    if not model:
        raise LLMClientError(f"The {label} endpoint has no model: set {model_var} in .env.")
    # Governance (Phase 10): requests may go only to http(s) base URLs, and
    # only to the one configured in .env - never to a path that made it here
    # by accident or from another source.
    if not base_url.startswith(("http://", "https://")):
        raise LLMClientError(
            f"The {label} base URL is not http(s): fix {url_var} in .env "
            "(got a non-http value)."
        )
    if base_url not in _clients:
        _clients[base_url] = OpenAI(
            base_url=base_url,
            api_key=config.API_KEY or "not-needed",
            timeout=TIMEOUT_S,
            max_retries=1,
        )
    return _clients[base_url]


def _fail(label: str, base_url: str, err: Exception) -> LLMClientError:
    return LLMClientError(f"The {label} endpoint at {base_url} failed: {type(err).__name__}: {err}")


def _clean(text) -> str:
    """Remove <think>...</think> reasoning blocks that some models return."""
    text = text or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return text.strip()


def _parse_json(text: str):
    """Parse JSON from a model reply, tolerating ```json fences and text around it."""
    text = _clean(text)
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    if starts:
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        if end > start:
            return json.loads(text[start : end + 1])
    raise json.JSONDecodeError("No JSON found in reply", text, 0)


_JSON_INSTRUCTION = "Reply with valid JSON only. Do not add any text before or after the JSON."


# --------------------------------------------------------------------------
# Credential filter (Phase 10)
# --------------------------------------------------------------------------

def _sanitize(text) -> str:
    """Remove the demo password from any outgoing text, before it is sent.

    Defense in depth: the password is resolved only at the moment of typing
    (core/capture.py), so it should never reach a prompt - but if it ever
    does, it is replaced here instead of being transmitted. The value
    is replaced only as a standalone token (word boundaries), so a short
    password can never corrupt unrelated words that merely contain the same
    letters, and the {{DEMO_PASSWORD}} placeholder is left intact.
    """
    value = config.DEMO_PASSWORD
    if not value or not text:
        return "" if text is None else str(text)
    pattern = re.compile(r"(?<![\w])" + re.escape(value) + r"(?![\w])")
    return pattern.sub("[REDACTED]", str(text))


def _sanitize_messages(messages: list) -> list:
    """Apply _sanitize to every text part of a message list."""
    sanitized = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            content = [
                {**part, "text": _sanitize(part.get("text"))}
                if isinstance(part, dict) and part.get("text") is not None
                else part
                for part in content
            ]
        elif isinstance(content, str):
            content = _sanitize(content)
        sanitized.append({**message, "content": content})
    return sanitized


def _with_json_instruction(messages: list) -> list:
    messages = [dict(m) for m in messages]
    if messages and messages[0].get("role") == "system" and isinstance(messages[0].get("content"), str):
        messages[0]["content"] = messages[0]["content"].rstrip() + "\n\n" + _JSON_INSTRUCTION
    else:
        messages.insert(0, {"role": "system", "content": _JSON_INSTRUCTION})
    return messages


def chat(messages, json_mode=False):
    """Send chat messages to the LLM. Returns the reply text, or parsed JSON when json_mode is True.

    messages is a list of {"role": ..., "content": ...} dicts (a plain string is treated as one user message).
    In JSON mode, if the reply cannot be parsed, the model is asked once more for valid JSON only.
    """
    label, base_url = "LLM", config.LLM_BASE_URL
    client = _client(label, base_url, config.LLM_MODEL, "LLM_BASE_URL", "LLM_MODEL")
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    if json_mode:
        messages = _with_json_instruction(messages)
    messages = _sanitize_messages(messages)

    def _ask(msgs) -> str:
        try:
            resp = client.chat.completions.create(model=config.LLM_MODEL, messages=msgs)
        except Exception as err:
            raise _fail(label, base_url, err) from err
        return _clean(resp.choices[0].message.content)

    reply = _ask(messages)
    if not json_mode:
        return reply
    try:
        return _parse_json(reply)
    except json.JSONDecodeError:
        retry = messages + [
            {"role": "assistant", "content": reply},
            {"role": "user", "content": "Your last reply was not valid JSON. " + _JSON_INSTRUCTION},
        ]
        reply = _ask(retry)
        try:
            return _parse_json(reply)
        except json.JSONDecodeError as err:
            raise LLMClientError(
                f"The {label} endpoint at {base_url} did not return valid JSON after one retry. "
                f"Reply started with: {reply[:200]!r}"
            ) from err


def vision(prompt, image_path):
    """Ask the vision model a question about one image. Returns the reply text."""
    label, base_url = "vision", config.VISION_BASE_URL
    client = _client(label, base_url, config.VISION_MODEL, "VISION_BASE_URL", "VISION_MODEL")
    path = Path(image_path)
    if not path.is_file():
        raise LLMClientError(f"The {label} endpoint was not called: image not found at {path}.")
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    data_url = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": _sanitize(prompt)},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        }
    ]
    try:
        resp = client.chat.completions.create(model=config.VISION_MODEL, messages=messages)
    except Exception as err:
        raise _fail(label, base_url, err) from err
    return _clean(resp.choices[0].message.content)


def embed(texts):
    """Return one embedding vector per input text, in the same order."""
    label, base_url = "embeddings", config.EMBED_BASE_URL
    client = _client(label, base_url, config.EMBED_MODEL, "EMBED_BASE_URL", "EMBED_MODEL")
    if isinstance(texts, str):
        texts = [texts]
    if not texts:
        return []
    try:
        resp = client.embeddings.create(model=config.EMBED_MODEL, input=[_sanitize(t) for t in list(texts)])
    except Exception as err:
        raise _fail(label, base_url, err) from err
    return [item.embedding for item in sorted(resp.data, key=lambda d: d.index)]


def speak(text, out_path):
    """Turn text into speech, save it as a .wav file at out_path, and return its length in seconds."""
    label, base_url = "text-to-speech", config.TTS_BASE_URL
    client = _client(label, base_url, config.TTS_MODEL, "TTS_BASE_URL", "TTS_MODEL")
    if not text or not text.strip():
        raise LLMClientError(f"The {label} endpoint was not called: the text is empty.")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        resp = client.audio.speech.create(
            model=config.TTS_MODEL, voice=config.TTS_VOICE, input=_sanitize(text), response_format="wav"
        )
        out.write_bytes(resp.content)
    except Exception as err:
        raise _fail(label, base_url, err) from err
    try:
        with wave.open(str(out), "rb") as wav:
            return wav.getnframes() / float(wav.getframerate())
    except (wave.Error, EOFError) as err:
        raise LLMClientError(
            f"The {label} endpoint at {base_url} returned audio that is not a valid .wav file ({err})."
        ) from err
