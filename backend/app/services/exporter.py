"""Rebuild reviewed_text from extracted_text and export reviewed PDF / TXT.

Per ClearDoc Database Design Section 10:
- Rebuild reviewed_text from extracted_text by applying accepted and edited suggestions
  from the END of the page backwards, so earlier offsets remain valid.
- Pending and dismissed suggestions change nothing.
- Original PDF in private storage is NEVER mutated.
"""

from __future__ import annotations

import html
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import Settings

logger = logging.getLogger("cleardoc.exporter")

# Candidate Indic-capable fonts searched in INDIC_FONTS_DIR and standard OS font paths.
FONT_SEARCH_DIRS = [
    Path(r"C:\Windows\Fonts"),
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path("/Library/Fonts"),
    Path("/System/Library/Fonts"),
]

SCRIPT_FONT_CANDIDATES = {
    "te": [
        "NotoSansTelugu-Regular.ttf",
        "NotoSansTelugu.ttf",
        "Nirmala.ttf",
        "Nirmala.ttc",
        "NirmalaS.ttf",
        "Gautami.ttf",
        "Lohit-Telugu.ttf",
    ],
    "bn": [
        "NotoSansBengali-Regular.ttf",
        "NotoSansBengali.ttf",
        "Nirmala.ttf",
        "Nirmala.ttc",
        "NirmalaS.ttf",
        "Vrinda.ttf",
        "Lohit-Bengali.ttf",
    ],
    "hi": [
        "NotoSansDevanagari-Regular.ttf",
        "NotoSansDevanagari.ttf",
        "Nirmala.ttf",
        "Nirmala.ttc",
        "NirmalaS.ttf",
        "Mangal.ttf",
        "Lohit-Devanagari.ttf",
    ],
    "as": [
        "NotoSansBengali-Regular.ttf",
        "NotoSansBengali.ttf",
        "Nirmala.ttf",
        "Nirmala.ttc",
        "NirmalaS.ttf",
        "Vrinda.ttf",
        "Lohit-Assamese.ttf",
    ],
}


def find_indic_font(settings: Settings, lang_code: Optional[str]) -> Optional[Path]:
    """Locate a TTF/OTF font supporting the target Indic script, if present on host."""
    candidates: List[str] = []
    if lang_code and lang_code in SCRIPT_FONT_CANDIDATES:
        candidates.extend(SCRIPT_FONT_CANDIDATES[lang_code])
    else:
        for lst in SCRIPT_FONT_CANDIDATES.values():
            for f in lst:
                if f not in candidates:
                    candidates.append(f)

    # 1. Configured INDIC_FONTS_DIR
    dirs = [settings.indic_fonts_dir] + FONT_SEARCH_DIRS
    for d in dirs:
        if not d.is_dir():
            continue
        for fname in candidates:
            direct = d / fname
            if direct.is_file():
                return direct
        # Search subdirectories up to common font folders
        if d in (Path("/usr/share/fonts"), settings.indic_fonts_dir):
            for fname in candidates:
                matches = list(d.rglob(fname))
                if matches:
                    return matches[0]
    return None


def rebuild_reviewed_text(
    extracted_text: str, approved_suggestions: List[Dict[str, Any]]
) -> str:
    """Apply ONLY accepted/edited suggestions from the end of the page backwards.

    Assumes approved suggestions do not overlap (enforced by HTTP 409 in PATCH /suggestions/{id}).
    """
    text = extracted_text or ""
    ordered = sorted(
        approved_suggestions,
        key=lambda s: (int(s["start_offset"]), int(s["end_offset"])),
        reverse=True,
    )
    for s in ordered:
        start = int(s["start_offset"])
        end = int(s["end_offset"])
        final_text = s.get("final_text")
        if final_text is None:
            continue
        if start < 0 or end < start or end > len(text):
            logger.warning("Skipping out-of-range suggestion offset %s:%s (len=%s)", start, end, len(text))
            continue
        text = text[:start] + str(final_text) + text[end:]
    return text


def export_reviewed_txt(
    *,
    filename: str,
    language_name: Optional[str],
    pages_with_text: List[Tuple[int, str]],
) -> bytes:
    lines: List[str] = [
        f"ClearDoc Reviewed Document: {filename}",
        f"Language: {language_name or 'Unconfirmed'}",
        "=" * 60,
        "",
    ]
    for page_num, text in pages_with_text:
        lines.append(f"--- Page {page_num} ---")
        lines.append(text)
        lines.append("")
    return "\n".join(lines).encode("utf-8")


def export_reviewed_pdf(
    *,
    filename: str,
    language_code: Optional[str],
    language_name: Optional[str],
    pages_with_text: List[Tuple[int, str]],
    settings: Settings,
) -> bytes:
    """Generate a clean reviewed PDF using PyMuPDF Story with Indic font embedding when available."""
    import fitz

    font_path = find_indic_font(settings, language_code)
    archive = fitz.Archive()
    font_css = "sans-serif"
    font_face = ""
    if font_path is not None:
        archive = fitz.Archive(str(font_path.parent))
        font_face = (
            f"@font-face {{ font-family: 'ClearDocIndic'; "
            f"src: url('{font_path.name}'); }}"
        )
        font_css = "'ClearDocIndic', sans-serif"

    import io

    page_rect = fitz.paper_rect("a4")
    margin = 48
    where = fitz.Rect(margin, margin, page_rect.width - margin, page_rect.height - margin)

    story_html = (
        f"<html><head><style>"
        f"{font_face} "
        f"body {{ font-family: {font_css}; font-size: 11pt; line-height: 1.55; color: #161E13; }}"
        f".page-section {{ page-break-after: always; }}"
        f".page-section:last-child {{ page-break-after: auto; }}"
        f"</style></head><body>"
    )
    sections = []
    for page_num, text in pages_with_text:
        escaped_text = html.escape(text or "(No text extracted for this page.)").replace("\n", "<br/>")
        header = (
            f"<div style='border-bottom:1px solid #BDCBB4; padding-bottom:6pt; margin-bottom:12pt; "
            f"font-size:9pt; color:#3E4A38;'>"
            f"<b>{html.escape(filename)}</b> · Reviewed Copy · "
            f"Language: {html.escape(language_name or 'Unconfirmed')} · Page {page_num}"
            f"</div>"
        )
        if font_path is None:
            header += (
                "<div style='background:#FFDAD6; color:#93000A; padding:6pt; margin-bottom:10pt; font-size:8.5pt;'>"
                "Note: No Indic TTF font was found on the server host. Some Telugu/Bengali/Hindi/Assamese glyphs may not render correctly in PDF export. TXT export preserves full UTF-8 text."
                "</div>"
            )
        sections.append(f"<div class='page-section'>{header}<div>{escaped_text}</div></div>")

    if not sections:
        sections.append(f"<div>ClearDoc Reviewed Document: {html.escape(filename)}</div>")
    story_html += "".join(sections) + "</body></html>"

    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    story = fitz.Story(html=story_html, archive=archive)
    more = True
    while more:
        dev = writer.begin_page(page_rect)
        more, _filled = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return buf.getvalue()
