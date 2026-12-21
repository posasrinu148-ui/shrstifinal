"""Environment-driven configuration for ClearDoc backend."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]  # repo root
BACKEND_DIR = Path(__file__).resolve().parents[1]

# Load .env from repo root if present; never log secret values.
load_dotenv(BASE_DIR / ".env", override=False)


def _get_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def _resolve_path(raw: str, default: Path) -> Path:
    if not raw or not raw.strip():
        return default.resolve()
    p = Path(raw.strip())
    if not p.is_absolute():
        p = (BASE_DIR / p).resolve()
    return p


def _default_data_dir() -> Path:
    if os.getenv("VERCEL"):
        return Path("/tmp/cleardoc")
    return BASE_DIR / "data"


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL",
            f"sqlite:///{(_default_data_dir() / 'cleardoc_dev.db').as_posix()}",
        ).strip()
    )
    storage_backend: str = field(
        default_factory=lambda: os.getenv("STORAGE_BACKEND", "local").strip().lower()
    )
    storage_dir: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("STORAGE_DIR", ""), _default_data_dir() / "storage"
        )
    )
    max_upload_bytes: int = field(
        default_factory=lambda: _get_int("MAX_UPLOAD_BYTES", 25 * 1024 * 1024)
    )

    session_secret: str = field(
        default_factory=lambda: os.getenv("SESSION_SECRET", "").strip()
        or secrets.token_urlsafe(32)
    )
    download_token_secret: str = field(
        default_factory=lambda: os.getenv("DOWNLOAD_TOKEN_SECRET", "").strip()
        or secrets.token_urlsafe(32)
    )
    session_cookie_name: str = field(
        default_factory=lambda: os.getenv("SESSION_COOKIE_NAME", "cleardoc_session").strip()
    )
    session_cookie_secure: bool = field(
        default_factory=lambda: _get_bool("SESSION_COOKIE_SECURE", False)
    )
    download_token_ttl_seconds: int = field(
        default_factory=lambda: _get_int("DOWNLOAD_TOKEN_TTL_SECONDS", 300)
    )
    retention_days: int = field(
        default_factory=lambda: _get_int("RETENTION_DAYS", 7)
    )
    admin_cleanup_token: str = field(
        default_factory=lambda: os.getenv("ADMIN_CLEANUP_TOKEN", "").strip()
    )

    google_client_id: str = field(
        default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", "").strip()
    )
    google_drive_api_key: str = field(
        default_factory=lambda: os.getenv("GOOGLE_DRIVE_API_KEY", "").strip()
    )

    cors_origins: List[str] = field(
        default_factory=lambda: [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if origin.strip()
        ]
    )

    tesseract_cmd: str = field(
        default_factory=lambda: os.getenv("TESSERACT_CMD", "").strip()
    )
    tessdata_prefix: str = field(
        default_factory=lambda: os.getenv("TESSDATA_PREFIX", "").strip()
    )
    ocr_dpi: int = field(default_factory=lambda: _get_int("OCR_DPI", 250))
    ocr_min_text_chars: int = field(
        default_factory=lambda: _get_int("OCR_MIN_TEXT_CHARS", 20)
    )
    ocr_confidence_threshold: float = field(
        default_factory=lambda: _get_float("OCR_CONFIDENCE_THRESHOLD", 0.70)
    )

    language_id_backend: str = field(
        default_factory=lambda: os.getenv("LANGUAGE_ID_BACKEND", "auto").strip().lower()
    )
    language_confidence_threshold: float = field(
        default_factory=lambda: _get_float("LANGUAGE_CONFIDENCE_THRESHOLD", 0.80)
    )

    languagetool_url: str = field(
        default_factory=lambda: os.getenv("LANGUAGETOOL_URL", "").strip()
    )
    allow_external_services: bool = field(
        default_factory=lambda: _get_bool("ALLOW_EXTERNAL_SERVICES", False)
    )
    enable_deterministic_hygiene_checks: bool = field(
        default_factory=lambda: _get_bool("ENABLE_DETERMINISTIC_HYGIENE_CHECKS", True)
    )
    hunspell_dict_dir: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("HUNSPELL_DICT_DIR", ""), BASE_DIR / "datasets"
        )
    )
    language_rules_dir: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("LANGUAGE_RULES_DIR", ""), BASE_DIR / "language_rules"
        )
    )

    tts_provider: str = field(
        default_factory=lambda: os.getenv("TTS_PROVIDER", "none").strip().lower()
    )
    tts_http_url: str = field(
        default_factory=lambda: os.getenv("TTS_HTTP_URL", "").strip()
    )
    tts_http_api_key: str = field(
        default_factory=lambda: os.getenv("TTS_HTTP_API_KEY", "").strip()
    )

    indic_fonts_dir: Path = field(
        default_factory=lambda: _resolve_path(
            os.getenv("INDIC_FONTS_DIR", ""), BACKEND_DIR / "fonts"
        )
    )

    processing_stale_minutes: int = field(
        default_factory=lambda: _get_int("PROCESSING_STALE_MINUTES", 15)
    )

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgresql://", "postgres://"))

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite://")

    @property
    def auth_configured(self) -> bool:
        return bool(self.google_client_id)

    @property
    def session_secret_is_ephemeral(self) -> bool:
        return not bool(os.getenv("SESSION_SECRET", "").strip())


SUPPORTED_LANGUAGES = {
    "te": "Telugu",
    "bn": "Bengali",
    "hi": "Hindi",
    "as": "Assamese",
}

TESSERACT_LANG_MAP = {
    "te": "tel",
    "bn": "ben",
    "hi": "hin",
    "as": "asm",
}


def load_settings() -> Settings:
    return Settings()
