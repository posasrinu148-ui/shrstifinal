"""Language identification adapter for Telugu, Bengali, Hindi, and Assamese.

Tries existing libraries in order:
1. AI4Bharat IndicLID (if installed and model weights are present)
2. langdetect (if installed — supports te, bn, hi; cannot reliably distinguish Assamese vs Bengali)
3. Transparent Unicode script-range heuristic fallback (always clearly marked with conservative
   confidence so uncertain/ambiguous texts, especially Bengali vs Assamese, trigger human review)

Per ClearDoc DB design Section 2:
- If confidence < LANGUAGE_CONFIDENCE_THRESHOLD (default 0.80), language_needs_review = true.
- If language is unsupported or unknown, leave language_code = None.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, Optional

from app.config import SUPPORTED_LANGUAGES, Settings

logger = logging.getLogger("cleardoc.lid")


@dataclass
class LanguagePrediction:
    language_code: Optional[str]  # 'te' | 'bn' | 'hi' | 'as' | None
    confidence: Optional[float]  # 0..1
    needs_review: bool
    backend_used: str
    note: str


@dataclass
class LidAvailability:
    active_backend: str
    indiclid_available: bool
    langdetect_available: bool
    note: str


def probe_lid(settings: Settings) -> LidAvailability:
    indiclid_ok = False
    langdetect_ok = False
    try:
        import IndicLID  # type: ignore[import-not-found]  # noqa: F401
        indiclid_ok = True
    except Exception:
        indiclid_ok = False
    try:
        import langdetect  # type: ignore[import-not-found]  # noqa: F401
        langdetect_ok = True
    except Exception:
        langdetect_ok = False

    pref = settings.language_id_backend
    if pref == "indiclid" and indiclid_ok:
        active = "indiclid"
        note = "AI4Bharat IndicLID detected."
    elif pref == "langdetect" and langdetect_ok:
        active = "langdetect"
        note = "langdetect active (supports te, bn, hi; Assamese vs Bengali requires human review)."
    elif pref == "script":
        active = "unicode_script_fallback"
        note = "Unicode script-range heuristic active (fallback; always prompts human review on low confidence or bn/as)."
    elif indiclid_ok:
        active = "indiclid"
        note = "AI4Bharat IndicLID detected."
    elif langdetect_ok:
        active = "langdetect"
        note = "langdetect active (IndicLID not installed; Assamese vs Bengali requires human review)."
    else:
        active = "unicode_script_fallback"
        note = "Neither IndicLID nor langdetect is installed; using conservative Unicode script-range fallback."

    return LidAvailability(
        active_backend=active,
        indiclid_available=indiclid_ok,
        langdetect_available=langdetect_ok,
        note=note,
    )


def _try_indiclid(text: str, threshold: float) -> Optional[LanguagePrediction]:
    try:
        from IndicLID import IndicLID  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        detector = IndicLID(input_threshold=0.5, roman_threshold=0.6)
        outputs = detector.batch_predict([text[:2000]], batch_size=1)
        if not outputs:
            return None
        _sample, label, score = outputs[0]
        # IndicLID labels look like 'tel_Telu', 'ben_Beng', 'hin_Deva', 'asm_Beng'
        prefix_map = {
            "tel": "te",
            "ben": "bn",
            "hin": "hi",
            "asm": "as",
        }
        code = prefix_map.get(str(label).split("_")[0].lower())
        conf = round(max(0.0, min(1.0, float(score))), 4)
        if code not in SUPPORTED_LANGUAGES:
            return LanguagePrediction(
                language_code=None,
                confidence=conf,
                needs_review=True,
                backend_used="indiclid",
                note=f"IndicLID predicted unsupported language '{label}'. Please select manually.",
            )
        return LanguagePrediction(
            language_code=code,
            confidence=conf,
            needs_review=conf < threshold,
            backend_used="indiclid",
            note="Predicted by AI4Bharat IndicLID.",
        )
    except Exception as exc:
        logger.warning("IndicLID inference failed: %s", exc)
        return None


def _try_langdetect(text: str, threshold: float) -> Optional[LanguagePrediction]:
    try:
        from langdetect import detect_langs  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        probs = detect_langs(text[:3000])
        if not probs:
            return None
        top = probs[0]
        code = str(top.lang).lower()
        conf = round(max(0.0, min(1.0, float(top.prob))), 4)
        if code not in SUPPORTED_LANGUAGES:
            return LanguagePrediction(
                language_code=None,
                confidence=conf,
                needs_review=True,
                backend_used="langdetect",
                note=f"langdetect predicted unsupported language '{code}'. Confirm manually.",
            )
        # Check for Assamese-specific characters inside Bengali script block
        note = "Predicted by langdetect."
        needs_review = conf < threshold
        if code == "bn":
            if "ৰ" in text or "ৱ" in text:
                code = "as"
                conf = min(conf, 0.72)
                needs_review = True
                note = (
                    "Assamese-specific characters (ৰ/ৱ) found inside Bengali script; "
                    "langdetect does not model Assamese directly — please confirm."
                )
            else:
                conf = min(conf, 0.78)
                needs_review = True
                note = (
                    "Bengali/Assamese share the same Unicode script and langdetect does not "
                    "model Assamese separately — please confirm language."
                )
        return LanguagePrediction(
            language_code=code,
            confidence=conf,
            needs_review=needs_review,
            backend_used="langdetect",
            note=note,
        )
    except Exception as exc:
        logger.warning("langdetect failed: %s", exc)
        return None


def _script_fallback(text: str, threshold: float) -> LanguagePrediction:
    counts: Dict[str, int] = {"te": 0, "deva": 0, "beng": 0, "latin": 0}
    as_markers = 0  # ৰ (U+09F0), ৱ (U+09F1)
    bn_ra = 0  # র (U+09B0)

    for ch in text:
        cp = ord(ch)
        if 0x0C00 <= cp <= 0x0C7F:
            counts["te"] += 1
        elif 0x0900 <= cp <= 0x097F:
            counts["deva"] += 1
        elif 0x0980 <= cp <= 0x09FF:
            counts["beng"] += 1
            if cp in (0x09F0, 0x09F1):
                as_markers += 1
            elif cp == 0x09B0:
                bn_ra += 1
        elif ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            counts["latin"] += 1

    indic_total = counts["te"] + counts["deva"] + counts["beng"]
    all_total = indic_total + counts["latin"]
    if indic_total == 0:
        if counts["latin"] > 0:
            return LanguagePrediction(
                language_code=None,
                confidence=0.0,
                needs_review=True,
                backend_used="unicode_script_fallback",
                note="Detected primarily Latin script (English or other unsupported language). Select target language manually if needed.",
            )
        return LanguagePrediction(
            language_code=None,
            confidence=0.0,
            needs_review=True,
            backend_used="unicode_script_fallback",
            note="Not enough text to detect language.",
        )

    dominant = max(("te", "deva", "beng"), key=lambda k: counts[k])
    share = counts[dominant] / max(1, all_total)

    if dominant == "te":
        # Conservative confidence for script-only fallback (capped below 0.90)
        conf = round(min(0.88, share * 0.88), 4)
        return LanguagePrediction(
            language_code="te",
            confidence=conf,
            needs_review=True if indic_total < 20 else conf < threshold,
            backend_used="unicode_script_fallback",
            note="Detected Telugu script via Unicode fallback (IndicLID not installed). Please confirm.",
        )
    if dominant == "deva":
        # Devanagari is used by Hindi, Marathi, Sanskrit, etc. — always prompt review.
        conf = round(min(0.76, share * 0.76), 4)
        return LanguagePrediction(
            language_code="hi",
            confidence=conf,
            needs_review=True,
            backend_used="unicode_script_fallback",
            note="Detected Devanagari script via Unicode fallback (cannot distinguish Hindi from Marathi/Sanskrit without IndicLID). Please confirm.",
        )

    # Bengali-Assamese shared script block
    if as_markers > 0:
        conf = round(min(0.75, share * 0.75), 4)
        return LanguagePrediction(
            language_code="as",
            confidence=conf,
            needs_review=True,
            backend_used="unicode_script_fallback",
            note=f"Detected Bengali-Assamese script with Assamese marker characters (ৰ/ৱ × {as_markers}). Please confirm Assamese vs Bengali.",
        )
    if bn_ra > 0:
        conf = round(min(0.74, share * 0.74), 4)
        return LanguagePrediction(
            language_code="bn",
            confidence=conf,
            needs_review=True,
            backend_used="unicode_script_fallback",
            note=f"Detected Bengali-Assamese script with Bengali 'র' (× {bn_ra}). Please confirm Bengali vs Assamese.",
        )
    return LanguagePrediction(
        language_code="bn",
        confidence=round(min(0.55, share * 0.55), 4),
        needs_review=True,
        backend_used="unicode_script_fallback",
        note="Detected shared Bengali-Assamese script with no distinguishing characters (ৰ/ৱ/র). Human confirmation required.",
    )


def detect_document_language(text: str, settings: Settings) -> LanguagePrediction:
    sample = (text or "").strip()
    if len(sample) < 3:
        return LanguagePrediction(
            language_code=None,
            confidence=0.0,
            needs_review=True,
            backend_used="none",
            note="Insufficient text extracted for language identification.",
        )

    threshold = settings.language_confidence_threshold
    pref = settings.language_id_backend

    if pref in ("auto", "indiclid"):
        res = _try_indiclid(sample, threshold)
        if res is not None:
            return res
    if pref in ("auto", "langdetect"):
        res = _try_langdetect(sample, threshold)
        if res is not None:
            return res
    return _script_fallback(sample, threshold)
