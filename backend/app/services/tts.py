"""On-demand Text-to-Speech (Read-Aloud) adapter.

Per DB design doc: no audio files are stored in the database or kept long-term.
Per privacy rules: never sends document text to external services unless
ALLOW_EXTERNAL_SERVICES=true or endpoint is localhost.
"""

from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from app.config import SUPPORTED_LANGUAGES, Settings
from app.security import is_local_url

logger = logging.getLogger("cleardoc.tts")

LOCALE_HINTS = {
    "te": ("te", "te-in", "telugu"),
    "bn": ("bn", "bn-in", "bn-bd", "bengali", "bangla"),
    "hi": ("hi", "hi-in", "hindi"),
    "as": ("as", "as-in", "assamese"),
}


@dataclass
class TtsAudioResult:
    audio_bytes: bytes
    media_type: str
    provider: str


def _probe_pyttsx3_voices() -> Dict[str, str]:
    found: Dict[str, str] = {}
    try:
        import pyttsx3  # type: ignore[import-not-found]

        engine = pyttsx3.init()
        voices = engine.getProperty("voices") or []
        for v in voices:
            meta = f"{getattr(v, 'id', '')} {getattr(v, 'name', '')} {' '.join(str(x) for x in getattr(v, 'languages', []) or [])}".lower()
            for code, hints in LOCALE_HINTS.items():
                if code not in found and any(h in meta for h in hints):
                    found[code] = str(getattr(v, "id", ""))
    except Exception:
        return {}
    return found


def probe_tts_capabilities(settings: Settings) -> Dict[str, Any]:
    provider = settings.tts_provider
    by_lang: Dict[str, Dict[str, Any]] = {}

    if provider == "pyttsx3":
        voices = _probe_pyttsx3_voices()
        for code, name in SUPPORTED_LANGUAGES.items():
            ok = code in voices
            by_lang[code] = {
                "status": "available" if ok else "unavailable",
                "provider": "pyttsx3" if ok else None,
                "reason": (
                    f"Local OS speech voice detected for {name}."
                    if ok
                    else f"No local OS voice installed for {name} ({code})."
                ),
            }
        return {
            "provider": "pyttsx3",
            "configured": True,
            "languages": by_lang,
            "browser_fallback_note": "Browser Web Speech API availability depends on the user's OS and browser voices.",
        }

    if provider == "custom_http" and settings.tts_http_url:
        allowed = is_local_url(settings.tts_http_url) or settings.allow_external_services
        for code, name in SUPPORTED_LANGUAGES.items():
            by_lang[code] = {
                "status": "unverified" if allowed else "blocked",
                "provider": "custom_http" if allowed else None,
                "reason": (
                    "Custom HTTP TTS endpoint configured; language voice coverage depends on that service."
                    if allowed
                    else "External TTS blocked because ALLOW_EXTERNAL_SERVICES=false."
                ),
            }
        return {
            "provider": "custom_http",
            "configured": allowed,
            "languages": by_lang,
            "browser_fallback_note": "Browser Web Speech API availability depends on the user's OS and browser voices.",
        }

    for code, name in SUPPORTED_LANGUAGES.items():
        by_lang[code] = {
            "status": "unavailable",
            "provider": None,
            "reason": f"No server-side TTS provider configured (TTS_PROVIDER=none). The UI may check local browser Web Speech voices for {name}.",
        }
    return {
        "provider": "none",
        "configured": False,
        "languages": by_lang,
        "browser_fallback_note": "No server TTS configured; read-aloud checks browser speechSynthesis voices client-side and disables itself if none match.",
    }


def synthesize_speech(
    text: str, language_code: str, settings: Settings
) -> Optional[TtsAudioResult]:
    if not text or not text.strip():
        return None
    if language_code not in SUPPORTED_LANGUAGES:
        return None

    if settings.tts_provider == "pyttsx3":
        voices = _probe_pyttsx3_voices()
        voice_id = voices.get(language_code)
        if not voice_id:
            return None
        try:
            import pyttsx3  # type: ignore[import-not-found]

            engine = pyttsx3.init()
            engine.setProperty("voice", voice_id)
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            try:
                engine.save_to_file(text[:2500], str(tmp_path))
                engine.runAndWait()
                data = tmp_path.read_bytes()
                return TtsAudioResult(audio_bytes=data, media_type="audio/wav", provider="pyttsx3")
            finally:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
        except Exception as exc:
            logger.warning("pyttsx3 synthesis failed: %s", exc)
            return None

    if settings.tts_provider == "custom_http" and settings.tts_http_url:
        if not (is_local_url(settings.tts_http_url) or settings.allow_external_services):
            return None
        try:
            import urllib.request

            body = json.dumps({"text": text[:2500], "language": language_code}).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            if settings.tts_http_api_key:
                headers["Authorization"] = f"Bearer {settings.tts_http_api_key}"
            req = urllib.request.Request(
                settings.tts_http_url,
                data=body,
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                ctype = resp.headers.get("Content-Type", "audio/wav")
                return TtsAudioResult(
                    audio_bytes=resp.read(),
                    media_type=ctype,
                    provider="custom_http",
                )
        except Exception as exc:
            logger.warning("Custom HTTP TTS failed: %s", exc)
            return None

    return None
