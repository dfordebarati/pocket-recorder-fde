"""App settings, read once from the environment and the .env file.
Other modules read them as config.NAME when they run, so tests can point them at a temp folder."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT / "data")))
AUDIO_DIR = DATA_DIR / "audio"
DB_PATH = DATA_DIR / "app.db"
MODELS_DIR = ROOT / "models"

# Keep Hugging Face downloads inside the project instead of the user's home cache.
os.environ.setdefault("HF_HOME", str(MODELS_DIR / "hf"))

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
RUN_WORKER = os.getenv("RUN_WORKER", "1") == "1"

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "en") or None
# Names and words Whisper should expect, comma separated. Without them it heard "Mohan ji" as "Moenji".
WHISPER_HOTWORDS = os.getenv("WHISPER_HOTWORDS", "") or None

MAX_AUDIO_BYTES = 50 * 1024 * 1024

# Claude does the analysis and the chat. Without a key the app still transcribes and searches.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "claude-opus-5-5")
LLM_ENABLED = bool(ANTHROPIC_API_KEY)
