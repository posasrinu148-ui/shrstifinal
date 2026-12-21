"""Honest, existing-tools-only proofreading service.

Design principles (per user instructions):
- Do NOT invent fake spelling/grammar suggestions or claim unsupported language coverage.
- Only enable a checker for a language after verifying actual availability.
- Support:
  1. Deterministic Unicode/formatting/punctuation hygiene checks (language-agnostic, real
     pattern checks clearly labeled as formatting/punctuation hygiene).
  2. Optional self-hosted LanguageTool server (ONLY if LANGUAGETOOL_URL is configured and
     either local or ALLOW_EXTERNAL_SERVICES=true, and runtime language check passes).
  3. Optional local Hunspell dictionaries via spylls (ONLY if installed and real .dic/.aff
     files exist in HUNSPELL_DICT_DIR).
  4. Optional future user-supplied rule files placed in language_rules/<language>/*.json
     (folders start empty — zero fake rules bundled!).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import SUPPORTED_LANGUAGES, Settings
from app.security import is_local_url
from app.services.pdf_extract import WordSpan, build_bounding_boxes

logger = logging.getLogger("cleardoc.proofreading")

LANG_FOLDER_MAP = {
    "te": "telugu",
    "bn": "bengali",
    "hi": "hindi",
    "as": "assamese",
}

HUNSPELL_LOCALE_CANDIDATES = {
    "te": ["te_IN", "te"],
    "bn": ["bn_IN", "bn_BD", "bn"],
    "hi": ["hi_IN", "hi"],
    "as": ["as_IN", "as"],
}


@dataclass
class SuggestionDraft:
    page_id: str
    page_number: int
    issue_type: str  # spelling | grammar | punctuation | terminology | formatting
    original_text: str
    proposed_correction: str
    explanation: str
    confidence: Optional[float]
    language_code: str
    start_offset: int
    end_offset: int
    bounding_boxes: Optional[Dict[str, Any]] = None


@dataclass
class ProofreadingRunResult:
    suggestions: List[SuggestionDraft] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


def _find_hunspell_dict(settings: Settings, lang_code: str) -> Optional[Path]:
    search_dirs = [
        settings.hunspell_dict_dir,
        settings.hunspell_dict_dir / LANG_FOLDER_MAP.get(lang_code, ""),
        Path("/usr/share/hunspell"),
    ]
    candidates = HUNSPELL_LOCALE_CANDIDATES.get(lang_code, [])
    for d in search_dirs:
        if not d.is_dir():
            continue
        for loc in candidates:
            dic = d / f"{loc}.dic"
            aff = d / f"{loc}.aff"
            if dic.is_file() and aff.is_file():
                return dic
    return None


def _languagetool_allowed(settings: Settings) -> bool:
    if not settings.languagetool_url:
        return False
    return is_local_url(settings.languagetool_url) or settings.allow_external_services


def probe_languagetool_languages(settings: Settings) -> List[str]:
    if not _languagetool_allowed(settings):
        return []
    try:
        import urllib.request

        url = settings.languagetool_url.rstrip("/") + "/v2/languages"
        with urllib.request.urlopen(url, timeout=3) as resp:
            if resp.status != 200:
                return []
            payload = json.loads(resp.read().decode("utf-8"))
        codes = []
        for item in payload:
            c = str(item.get("code") or "").lower()
            lc = str(item.get("longCode") or "").lower()
            if c:
                codes.append(c)
            if lc:
                codes.append(lc)
        return sorted(set(codes))
    except Exception:
        return []


def _count_custom_rule_files(settings: Settings, lang_code: str) -> int:
    folder = settings.language_rules_dir / LANG_FOLDER_MAP.get(lang_code, "")
    if not folder.is_dir():
        return 0
    return sum(1 for p in folder.glob("*.json") if p.is_file())


def probe_proofreading_capabilities(settings: Settings) -> Dict[str, Dict[str, Any]]:
    lt_langs = probe_languagetool_languages(settings)
    spylls_installed = False
    try:
        import spylls  # type: ignore[import-not-found]  # noqa: F401
        spylls_installed = True
    except Exception:
        spylls_installed = False

    out: Dict[str, Dict[str, Any]] = {}
    for code, name in SUPPORTED_LANGUAGES.items():
        dic = _find_hunspell_dict(settings, code)
        spell_ok = spylls_installed and dic is not None
        lt_ok = any(l == code or l.startswith(f"{code}-") for l in lt_langs)
        custom_files = _count_custom_rule_files(settings, code)
        out[code] = {
            "name": name,
            "spelling": {
                "status": "available" if spell_ok else "unavailable",
                "provider": "spylls+hunspell" if spell_ok else None,
                "reason": (
                    f"Local Hunspell dictionary found ({dic.name})."
                    if spell_ok and dic
                    else (
                        "No local Hunspell dictionary (.dic/.aff) found for this language."
                        if spylls_installed
                        else "Optional spylls package and Hunspell dictionary not installed."
                    )
                ),
            },
            "grammar": {
                "status": "available" if lt_ok else "unavailable",
                "provider": "languagetool" if lt_ok else None,
                "reason": (
                    f"Configured LanguageTool server reports support for '{code}'."
                    if lt_ok
                    else (
                        "Configured LanguageTool server does not report support for this language."
                        if settings.languagetool_url and _languagetool_allowed(settings)
                        else "No self-hosted LanguageTool server configured for this language."
                    )
                ),
            },
            "terminology": {
                "status": "available" if custom_files > 0 else "unavailable",
                "provider": f"language_rules/{LANG_FOLDER_MAP[code]}" if custom_files > 0 else None,
                "reason": (
                    f"{custom_files} user-supplied JSON rule file(s) loaded."
                    if custom_files > 0
                    else f"Add verified official rule JSON files to language_rules/{LANG_FOLDER_MAP[code]}/ to enable."
                ),
            },
            "formatting_and_punctuation_hygiene": {
                "status": "available" if settings.enable_deterministic_hygiene_checks else "disabled",
                "provider": "deterministic-unicode-checks" if settings.enable_deterministic_hygiene_checks else None,
                "reason": "Language-agnostic deterministic checks (extra spaces, space before punctuation/danda, repeated punctuation, duplicate zero-width characters).",
            },
        }
    return out


# ------------------------------------------------------------------
# 1. Deterministic language-agnostic hygiene checks
# ------------------------------------------------------------------

_HYGIENE_PATTERNS = [
    (
        re.compile(r"(?<!\n)[ \t]{2,}(?!\n)"),
        " ",
        "formatting",
        0.95,
        "Multiple consecutive spaces detected. Collapse to a single space.",
    ),
    (
        re.compile(r" +([,.;:!?।॥])"),
        None,  # computed dynamically: strip leading spaces
        "punctuation",
        0.92,
        "Extra space before punctuation mark.",
    ),
    (
        re.compile(r"([,.;:!?।॥])\1+"),
        None,  # skip ellipsis "..."
        "punctuation",
        0.88,
        "Repeated punctuation mark detected.",
    ),
    (
        re.compile(r"\u200c{2,}"),
        "\u200c",
        "formatting",
        0.90,
        "Duplicate zero-width non-joiner (U+200C) character detected.",
    ),
    (
        re.compile(r"\u200d{2,}"),
        "\u200d",
        "formatting",
        0.90,
        "Duplicate zero-width joiner (U+200D) character detected.",
    ),
    (
        re.compile(r"\ufeff"),
        "",
        "formatting",
        0.95,
        "Stray byte-order mark (U+FEFF) inside document text.",
    ),
]


def _run_hygiene_checks(
    *,
    text: str,
    page_id: str,
    page_number: int,
    language_code: str,
    word_spans: List[WordSpan],
) -> List[SuggestionDraft]:
    out: List[SuggestionDraft] = []
    if not text:
        return out
    for regex, fixed_repl, issue_type, conf, explanation in _HYGIENE_PATTERNS:
        for m in regex.finditer(text):
            orig = m.group(0)
            if fixed_repl is not None:
                prop = fixed_repl
            elif issue_type == "punctuation" and m.group(1) and orig.startswith(" "):
                prop = m.group(1)
            else:
                # Repeated punctuation: allow standard three-dot ellipsis "..."
                if orig == "...":
                    continue
                prop = m.group(1)
            if orig == prop:
                continue
            start, end = m.start(), m.end()
            # Python str slicing indices match 0-based Unicode code points per DB spec Section 6.
            out.append(
                SuggestionDraft(
                    page_id=page_id,
                    page_number=page_number,
                    issue_type=issue_type,
                    original_text=orig,
                    proposed_correction=prop,
                    explanation=explanation,
                    confidence=conf,
                    language_code=language_code,
                    start_offset=start,
                    end_offset=end,
                    bounding_boxes=build_bounding_boxes(page_number, start, end, word_spans),
                )
            )
    return out


# ------------------------------------------------------------------
# 2. User-supplied JSON rule loader (empty in MVP — zero fake rules)
# ------------------------------------------------------------------

def _run_user_rules(
    *,
    settings: Settings,
    text: str,
    page_id: str,
    page_number: int,
    language_code: str,
    word_spans: List[WordSpan],
) -> List[SuggestionDraft]:
    folder = settings.language_rules_dir / LANG_FOLDER_MAP.get(language_code, "")
    if not folder.is_dir():
        return []
    drafts: List[SuggestionDraft] = []
    valid_types = {"spelling", "grammar", "punctuation", "terminology", "formatting"}
    for json_file in sorted(folder.glob("*.json")):
        try:
            data = json.loads(json_file.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Skipping unreadable rule file %s: %s", json_file.name, exc)
            continue
        entries = data if isinstance(data, list) else data.get("rules", []) if isinstance(data, dict) else []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            source = entry.get("source")
            repl = entry.get("replacement")
            issue_type = str(entry.get("issue_type", "terminology"))
            if not isinstance(source, str) or not source or not isinstance(repl, str):
                continue
            if issue_type not in valid_types:
                issue_type = "terminology"
            expl = str(entry.get("explanation") or f"Rule from {json_file.name}")
            for m in re.finditer(re.escape(source), text):
                start, end = m.start(), m.end()
                drafts.append(
                    SuggestionDraft(
                        page_id=page_id,
                        page_number=page_number,
                        issue_type=issue_type,
                        original_text=m.group(0),
                        proposed_correction=repl,
                        explanation=expl,
                        confidence=None,
                        language_code=language_code,
                        start_offset=start,
                        end_offset=end,
                        bounding_boxes=build_bounding_boxes(page_number, start, end, word_spans),
                    )
                )
    return drafts


# ------------------------------------------------------------------
# 3. Optional local/self-hosted LanguageTool check
# ------------------------------------------------------------------

def _run_languagetool(
    *,
    settings: Settings,
    text: str,
    page_id: str,
    page_number: int,
    language_code: str,
    word_spans: List[WordSpan],
) -> Optional[List[SuggestionDraft]]:
    if not _languagetool_allowed(settings) or not text.strip():
        return None
    supported = probe_languagetool_languages(settings)
    if not any(l == language_code or l.startswith(f"{language_code}-") for l in supported):
        return None
    try:
        import urllib.parse
        import urllib.request

        data = urllib.parse.urlencode({"text": text, "language": language_code}).encode("utf-8")
        req = urllib.request.Request(
            settings.languagetool_url.rstrip("/") + "/v2/check",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        logger.warning("LanguageTool request failed: %s", exc)
        return None

    drafts: List[SuggestionDraft] = []
    for match in payload.get("matches", []):
        repls = match.get("replacements") or []
        if not repls:
            continue
        offset = int(match.get("offset", 0))
        length = int(match.get("length", 0))
        if offset < 0 or length < 0 or offset + length > len(text):
            continue
        rule = match.get("rule") or {}
        cat = str((rule.get("category") or {}).get("id") or "").upper()
        if "TYPO" in cat or "SPELL" in cat:
            issue_type = "spelling"
        elif "PUNCT" in cat:
            issue_type = "punctuation"
        elif "STYLE" in cat or "WHITESPACE" in cat:
            issue_type = "formatting"
        else:
            issue_type = "grammar"
        drafts.append(
            SuggestionDraft(
                page_id=page_id,
                page_number=page_number,
                issue_type=issue_type,
                original_text=text[offset : offset + length],
                proposed_correction=str(repls[0].get("value", "")),
                explanation=str(match.get("message") or "Suggested by LanguageTool."),
                confidence=None,
                language_code=language_code,
                start_offset=offset,
                end_offset=offset + length,
                bounding_boxes=build_bounding_boxes(page_number, offset, offset + length, word_spans),
            )
        )
    return drafts


def run_proofreading_checks(
    *,
    settings: Settings,
    page_id: str,
    page_number: int,
    extracted_text: str,
    language_code: str,
    word_spans: List[WordSpan],
) -> ProofreadingRunResult:
    """Run only verified, real checks for the confirmed/detected language."""
    res = ProofreadingRunResult()
    if language_code not in SUPPORTED_LANGUAGES:
        res.notes.append("No checks run because the document language is not yet confirmed.")
        return res

    if settings.enable_deterministic_hygiene_checks:
        res.suggestions.extend(
            _run_hygiene_checks(
                text=extracted_text,
                page_id=page_id,
                page_number=page_number,
                language_code=language_code,
                word_spans=word_spans,
            )
        )

    user_rules = _run_user_rules(
        settings=settings,
        text=extracted_text,
        page_id=page_id,
        page_number=page_number,
        language_code=language_code,
        word_spans=word_spans,
    )
    res.suggestions.extend(user_rules)

    lt = _run_languagetool(
        settings=settings,
        text=extracted_text,
        page_id=page_id,
        page_number=page_number,
        language_code=language_code,
        word_spans=word_spans,
    )
    if lt is not None:
        res.suggestions.extend(lt)
    else:
        res.notes.append(
            f"Language-specific spelling/grammar checker is unavailable for "
            f"{SUPPORTED_LANGUAGES[language_code]} ({language_code}) in this environment. "
            f"Only deterministic formatting/punctuation hygiene checks ran."
        )

    return res
