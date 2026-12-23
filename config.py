"""Loads every setting from the .env file in the project folder.

Other code imports settings from here and never hard-codes a URL, password or key.
Copy .env.example to .env and fill in the values.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# Class endpoints
LLM_BASE_URL = _get("LLM_BASE_URL")
LLM_MODEL = _get("LLM_MODEL")
VISION_BASE_URL = _get("VISION_BASE_URL")
VISION_MODEL = _get("VISION_MODEL")
EMBED_BASE_URL = _get("EMBED_BASE_URL")
EMBED_MODEL = _get("EMBED_MODEL")
TTS_BASE_URL = _get("TTS_BASE_URL")
TTS_MODEL = _get("TTS_MODEL")
TTS_VOICE = _get("TTS_VOICE", "default")  # optional; voice name sent to the TTS endpoint
API_KEY = _get("API_KEY")

# Demo environment login (never sent to any model)
DEMO_USERNAME = _get("DEMO_USERNAME")
DEMO_PASSWORD = _get("DEMO_PASSWORD")

# Paths (a relative DATA_DIR is resolved from the project folder)
_data_dir = Path(_get("DATA_DIR", "data/projects"))
DATA_DIR = _data_dir if _data_dir.is_absolute() else BASE_DIR / _data_dir
