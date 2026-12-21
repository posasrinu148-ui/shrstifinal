"""PyMuPDF PDF extraction & OCR trigger logic."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class WordSpan:
    start_offset: int
    end_offset: int
    x0: float  # normalized 0..1 top-left origin after rotation
    y0: float
    x1: float
    y1: float


@dataclass
class ExtractedPage:
    page_number: int
    extracted_text: str
    extraction_method: str  # "embedded_text" | "ocr"
    ocr_confidence: Optional[float]
    needs_review: bool
    width_pt: float
    height_pt: float
    rotation: int
    word_spans: List[WordSpan] = field(default_factory=list)
    error: Optional[str] = None


def _clamp01(v: float) -> float:
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return round(v, 5)


def normalize_pymupdf_rect(
    fitz_module: object,
    raw_rect: Tuple[float, float, float, float],
    rotation_matrix: object,
    page_rect_width: float,
    page_rect_height: float,
) -> Optional[Tuple[float, float, float, float]]:
    """Apply page.rotation_matrix and divide by displayed page.rect width/height.

    Per ClearDoc Database Design Section 6:
    Boxes are fractions (0-1) of the displayed page after rotation, origin top-left.
    """
    if page_rect_width <= 0 or page_rect_height <= 0:
        return None
    rect = fitz_module.Rect(raw_rect) * rotation_matrix  # type: ignore[attr-defined]
    rect.normalize()
    x0 = _clamp01(rect.x0 / page_rect_width)
    y0 = _clamp01(rect.y0 / page_rect_height)
    x1 = _clamp01(rect.x1 / page_rect_width)
    y1 = _clamp01(rect.y1 / page_rect_height)
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def merge_line_rects(rects: List[Tuple[float, float, float, float]]) -> List[Dict[str, float]]:
    """Merge rects lying on roughly the same horizontal line into clean highlight boxes."""
    if not rects:
        return []
    ordered = sorted(rects, key=lambda r: (round(r[1], 3), r[0]))
    merged: List[List[float]] = []
    for x0, y0, x1, y1 in ordered:
        if merged:
            prev = merged[-1]
            # Same line if vertical centers are within half a line height
            prev_h = max(0.005, prev[3] - prev[1])
            cur_h = max(0.005, y1 - y0)
            prev_cy = (prev[1] + prev[3]) / 2.0
            cur_cy = (y0 + y1) / 2.0
            if abs(prev_cy - cur_cy) <= max(prev_h, cur_h) * 0.6 and x0 <= prev[2] + 0.02:
                prev[0] = min(prev[0], x0)
                prev[1] = min(prev[1], y0)
                prev[2] = max(prev[2], x1)
                prev[3] = max(prev[3], y1)
                continue
        merged.append([x0, y0, x1, y1])
    return [
        {"x0": round(m[0], 5), "y0": round(m[1], 5), "x1": round(m[2], 5), "y1": round(m[3], 5)}
        for m in merged
    ]


def build_bounding_boxes(
    page_number: int,
    start_offset: int,
    end_offset: int,
    word_spans: List[WordSpan],
) -> Optional[Dict[str, object]]:
    """Map Unicode code-point offsets [start_offset, end_offset) to normalized rects."""
    overlapping: List[Tuple[float, float, float, float]] = []
    for ws in word_spans:
        # Match overlapping spans (or touching span for zero-width insertion)
        if end_offset == start_offset:
            if ws.start_offset <= start_offset <= ws.end_offset:
                overlapping.append((ws.x0, ws.y0, ws.x1, ws.y1))
        else:
            if not (ws.end_offset <= start_offset or ws.start_offset >= end_offset):
                overlapping.append((ws.x0, ws.y0, ws.x1, ws.y1))
    rects = merge_line_rects(overlapping)
    if not rects:
        return None
    return {
        "v": 1,
        "page": page_number,
        "unit": "normalized",
        "origin": "top-left",
        "rects": rects,
    }


def extract_page_embedded_text(fitz_module: object, page: object, page_number: int) -> ExtractedPage:
    """Extract selectable text and rotated normalized word boxes using PyMuPDF.

    Do NOT trim or Unicode-normalize extracted_text after computing offsets.
    """
    rotation = int(page.rotation or 0) % 360  # type: ignore[attr-defined]
    if rotation not in (0, 90, 180, 270):
        rotation = 0
    page_rect = page.rect  # type: ignore[attr-defined]
    width_pt = float(page_rect.width) if page_rect.width > 0 else 595.28
    height_pt = float(page_rect.height) if page_rect.height > 0 else 841.89
    rot_matrix = page.rotation_matrix  # type: ignore[attr-defined]

    # Build text from PyMuPDF words grouped by block/line so offsets match bboxes 1:1.
    raw_words = page.get_text("words", sort=False)  # type: ignore[attr-defined]
    if not raw_words:
        raw_text = page.get_text("text") or ""  # type: ignore[attr-defined]
        return ExtractedPage(
            page_number=page_number,
            extracted_text=raw_text,
            extraction_method="embedded_text",
            ocr_confidence=None,
            needs_review=False,
            width_pt=round(width_pt, 2),
            height_pt=round(height_pt, 2),
            rotation=rotation,
            word_spans=[],
        )

    parts: List[str] = []
    word_spans: List[WordSpan] = []
    cursor = 0
    prev_block: Optional[int] = None
    prev_line: Optional[int] = None

    for w in raw_words:
        x0, y0, x1, y1, text, block_no, line_no, _word_no = w
        if prev_block is not None:
            if block_no != prev_block:
                sep = "\n\n"
            elif line_no != prev_line:
                sep = "\n"
            else:
                sep = " "
            parts.append(sep)
            cursor += len(sep)

        start = cursor
        parts.append(text)
        cursor += len(text)
        end = cursor

        norm = normalize_pymupdf_rect(fitz_module, (x0, y0, x1, y1), rot_matrix, width_pt, height_pt)
        if norm is not None:
            word_spans.append(
                WordSpan(
                    start_offset=start,
                    end_offset=end,
                    x0=norm[0],
                    y0=norm[1],
                    x1=norm[2],
                    y1=norm[3],
                )
            )
        prev_block = block_no
        prev_line = line_no

    extracted_text = "".join(parts)
    return ExtractedPage(
        page_number=page_number,
        extracted_text=extracted_text,
        extraction_method="embedded_text",
        ocr_confidence=None,
        needs_review=False,
        width_pt=round(width_pt, 2),
        height_pt=round(height_pt, 2),
        rotation=rotation,
        word_spans=word_spans,
    )


def get_pdf_page_count(pdf_path: str) -> int:
    import fitz

    with fitz.open(pdf_path) as doc:
        return int(doc.page_count)
