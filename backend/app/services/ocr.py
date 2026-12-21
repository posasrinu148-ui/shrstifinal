"""Tesseract OCR wrapper for scanned/image-only PDF pages.

Checks actual availability of the Tesseract binary and Indic traineddata
(`tel`, `ben`, `hin`, `asm`) before attempting OCR. Never fabricates OCR output.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from app.config import Settings, TESSERACT_LANG_MAP
from app.services.pdf_extract import WordSpan

logger = logging.getLogger("cleardoc.ocr")

DEFAULT_WINDOWS_TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


@dataclass
class TesseractStatus:
    available: bool
    binary_path: Optional[str]
    version: Optional[str]
    installed_langs: List[str] = field(default_factory=list)
    supported_indic_langs: Dict[str, bool] = field(default_factory=dict)
    reason: Optional[str] = None


def find_tesseract_binary(settings: Settings) -> Optional[str]:
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).is_file():
        return settings.tesseract_cmd
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in DEFAULT_WINDOWS_TESSERACT_PATHS:
        if Path(candidate).is_file():
            return candidate
    return None


def probe_tesseract(settings: Settings) -> TesseractStatus:
    binary = find_tesseract_binary(settings)
    if not binary:
        return TesseractStatus(
            available=False,
            binary_path=None,
            version=None,
            installed_langs=[],
            supported_indic_langs={code: False for code in TESSERACT_LANG_MAP},
            reason="Tesseract OCR binary not installed or not found on PATH.",
        )

    env = os.environ.copy()
    if settings.tessdata_prefix:
        env["TESSDATA_PREFIX"] = settings.tessdata_prefix

    version_str: Optional[str] = None
    installed: List[str] = []
    try:
        ver_proc = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            env=env,
        )
        if ver_proc.returncode == 0 and ver_proc.stdout:
            version_str = ver_proc.stdout.splitlines()[0].strip()

        lang_proc = subprocess.run(
            [binary, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=5,
            env=env,
        )
        if lang_proc.returncode == 0:
            lines = [ln.strip() for ln in lang_proc.stdout.splitlines() if ln.strip()]
            installed = [ln for ln in lines if not ln.lower().startswith("list of available languages")]
    except Exception as exc:
        return TesseractStatus(
            available=False,
            binary_path=binary,
            version=None,
            installed_langs=[],
            supported_indic_langs={code: False for code in TESSERACT_LANG_MAP},
            reason=f"Failed to probe Tesseract: {exc}",
        )

    indic_map = {
        app_code: (tess_code in installed)
        for app_code, tess_code in TESSERACT_LANG_MAP.items()
    }
    return TesseractStatus(
        available=True,
        binary_path=binary,
        version=version_str,
        installed_langs=installed,
        supported_indic_langs=indic_map,
        reason=None,
    )


def choose_ocr_lang_arg(
    status: TesseractStatus, hint_language: Optional[str] = None
) -> Optional[str]:
    if not status.available:
        return None
    if hint_language and hint_language in TESSERACT_LANG_MAP:
        tcode = TESSERACT_LANG_MAP[hint_language]
        if tcode in status.installed_langs:
            if "eng" in status.installed_langs:
                return f"{tcode}+eng"
            return tcode
    # Try whatever Indic packs are installed, optionally with eng
    avail_indic = [
        tcode for tcode in TESSERACT_LANG_MAP.values() if tcode in status.installed_langs
    ]
    if avail_indic:
        if "eng" in status.installed_langs:
            return "+".join(avail_indic + ["eng"])
        return "+".join(avail_indic)
    if "eng" in status.installed_langs:
        return "eng"
    return status.installed_langs[0] if status.installed_langs else None


@dataclass
class OcrPageResult:
    extracted_text: str
    ocr_confidence: Optional[float]  # 0..1 scaled from Tesseract 0..100
    needs_review: bool
    word_spans: List[WordSpan]
    ocr_lang_used: Optional[str]
    error: Optional[str] = None


def run_ocr_on_page(
    fitz_module: object,
    page: object,
    settings: Settings,
    hint_language: Optional[str] = None,
) -> OcrPageResult:
    """Render PDF page to image and run Tesseract OCR with normalized boxes."""
    status = probe_tesseract(settings)
    if not status.available or not status.binary_path:
        return OcrPageResult(
            extracted_text="",
            ocr_confidence=0.0,
            needs_review=True,
            word_spans=[],
            ocr_lang_used=None,
            error=status.reason or "Tesseract OCR unavailable",
        )

    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        return OcrPageResult(
            extracted_text="",
            ocr_confidence=0.0,
            needs_review=True,
            word_spans=[],
            ocr_lang_used=None,
            error=f"Missing Python OCR dependency: {exc}",
        )

    pytesseract.pytesseract.tesseract_cmd = status.binary_path
    lang_arg = choose_ocr_lang_arg(status, hint_language)
    if not lang_arg:
        return OcrPageResult(
            extracted_text="",
            ocr_confidence=0.0,
            needs_review=True,
            word_spans=[],
            ocr_lang_used=None,
            error="No Tesseract language packs installed.",
        )

    config_str = ""
    if settings.tessdata_prefix:
        config_str = f'--tessdata-dir "{settings.tessdata_prefix}"'

    try:
        dpi = max(120, min(400, settings.ocr_dpi))
        pix = page.get_pixmap(dpi=dpi, alpha=False)  # type: ignore[attr-defined]
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        img_w, img_h = float(pix.width), float(pix.height)

        data = pytesseract.image_to_data(
            img,
            lang=lang_arg,
            config=config_str,
            output_type=pytesseract.Output.DICT,
        )
    except Exception as exc:
        logger.warning("OCR failed: %s", exc)
        return OcrPageResult(
            extracted_text="",
            ocr_confidence=0.0,
            needs_review=True,
            word_spans=[],
            ocr_lang_used=lang_arg,
            error=f"Tesseract OCR failed: {exc}",
        )

    n = len(data.get("text", []))
    parts: List[str] = []
    word_spans: List[WordSpan] = []
    confs: List[float] = []
    cursor = 0
    prev_block: Optional[int] = None
    prev_par: Optional[int] = None
    prev_line: Optional[int] = None

    for i in range(n):
        word = (data["text"][i] or "").strip()
        if not word:
            continue
        block = int(data["block_num"][i])
        par = int(data["par_num"][i])
        line = int(data["line_num"][i])
        try:
            raw_conf = float(data["conf"][i])
        except (TypeError, ValueError):
            raw_conf = -1.0
        if raw_conf >= 0:
            confs.append(max(0.0, min(1.0, raw_conf / 100.0)))

        if prev_block is not None:
            if block != prev_block or par != prev_par:
                sep = "\n\n"
            elif line != prev_line:
                sep = "\n"
            else:
                sep = " "
            parts.append(sep)
            cursor += len(sep)

        start = cursor
        parts.append(word)
        cursor += len(word)
        end = cursor

        left = float(data["left"][i])
        top = float(data["top"][i])
        w = float(data["width"][i])
        h = float(data["height"][i])
        if img_w > 0 and img_h > 0 and w > 0 and h > 0:
            x0 = max(0.0, min(1.0, left / img_w))
            y0 = max(0.0, min(1.0, top / img_h))
            x1 = max(0.0, min(1.0, (left + w) / img_w))
            y1 = max(0.0, min(1.0, (top + h) / img_h))
            if x1 > x0 and y1 > y0:
                word_spans.append(WordSpan(start, end, round(x0, 5), round(y0, 5), round(x1, 5), round(y1, 5)))

        prev_block, prev_par, prev_line = block, par, line

    avg_conf = round(sum(confs) / len(confs), 4) if confs else 0.0
    needs_review = avg_conf < settings.ocr_confidence_threshold
    # Also flag if requested Indic lang pack wasn't installed
    if hint_language and not status.supported_indic_langs.get(hint_language, False):
        needs_review = True

    return OcrPageResult(
        extracted_text="".join(parts),
        ocr_confidence=avg_conf,
        needs_review=needs_review,
        word_spans=word_spans,
        ocr_lang_used=lang_arg,
        error=None,
    )
