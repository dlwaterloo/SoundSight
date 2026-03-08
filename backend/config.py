"""App configuration from environment."""
import os
from pathlib import Path

from dotenv import dotenv_values

# Backend .env files override cwd so backend/.env.local (with ELEVENLABS_API_KEY etc.) is always used
_backend_dir = Path(__file__).resolve().parent
_env = {
    **dotenv_values(".env.local"),
    **dotenv_values(".env"),
    **dotenv_values(_backend_dir / ".env.local"),
    **dotenv_values(_backend_dir / ".env"),
    **os.environ,
}


class Config:
    GEMINI_API_KEY: str = _env.get("GEMINI_API_KEY", "")
    NANO_BANANA_API_KEY: str = _env.get("NANO_BANANA_API_KEY", "") or _env.get("GEMINI_API_KEY", "")
    CHROMA_PERSIST_DIR: Path = Path(_env.get("CHROMA_PERSIST_DIR", "./data/chroma"))
    UPLOAD_DIR: Path = Path(_env.get("UPLOAD_DIR", "./data/uploads"))
    FRAME_INTERVAL_SECONDS: float = float(_env.get("FRAME_INTERVAL_SECONDS", "2.0"))
    GEMINI_MODEL: str = _env.get("GEMINI_MODEL", "gemini-2.5-flash")
    GEMINI_LIVE_MODEL: str = _env.get("GEMINI_LIVE_MODEL", "gemini-2.0-flash-live-001")
    NANO_BANANA_BASE_URL: str = _env.get(
        "NANO_BANANA_BASE_URL", "https://api.replicate.com/v1"
    )
    ELEVENLABS_API_KEY: str = _env.get("ELEVENLABS_API_KEY", "")


config = Config()
