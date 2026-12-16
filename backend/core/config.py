import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


def load_environment() -> None:
    """Load .env from backend/ or project root."""
    if (BACKEND_DIR / ".env").exists():
        load_dotenv(dotenv_path=BACKEND_DIR / ".env")
    elif (ROOT_DIR / ".env").exists():
        load_dotenv(dotenv_path=ROOT_DIR / ".env")
    else:
        load_dotenv()


load_environment()

MAX_ACTIVE_SESSIONS = 10
MODEL_CACHE_TTL_SEC = 600.0
EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

PREFERRED_GROQ_MODELS = [
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]

NON_CHAT_MODEL_TOKENS = ("whisper", "guard", "orpheus", "tts", "playai", "embed")


def resolve_api_key(provided_key: Optional[str]) -> str:
    """Normalize API key from request payload or environment variable."""
    raw_key = provided_key or os.getenv("GROQ_API_KEY") or ""
    api_key = raw_key.strip().strip('"').strip("'")
    if api_key.startswith("GROQ_API_KEY="):
        api_key = api_key.replace("GROQ_API_KEY=", "").strip().strip('"').strip("'")
    return api_key
