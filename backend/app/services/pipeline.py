"""Document processing pipeline worker.

Follows DB design Sections 2, 10, and 11:
- Claims document atomically (uploaded/failed/partial -> processing).
- Extracts selectable text with PyMuPDF; runs Tesseract OCR on pages with insufficient text.
- Scales Tesseract 0-100 confidence to 0-1; flags needs_review=true below threshold.
- Detects document language; flags language_needs_review=true below threshold or ambiguous bn/as.
- Does NOT generate language-specific suggestions when language_code is NULL.
- Inserts suggestions with SHA-256 dedupe_key and ON CONFLICT DO NOTHING.
- Sets document status to 'partial' if some pages fail, 'failed' if all fail, 'ready' otherwise.
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional

from app.config import Settings
from app.repository import ClearDocRepository
from app.services.language_id import detect_document_language
from app.services.ocr import run_ocr_on_page
from app.services.pdf_extract import WordSpan, extract_page_embedded_text
from app.services.proofreading import run_proofreading_checks
from app.storage import LocalPrivateStorage

logger = logging.getLogger("cleardoc.pipeline")


def process_document(
    *,
    document_id: str,
    repo: ClearDocRepository,
    storage: LocalPrivateStorage,
    settings: Settings,
    force_claim: bool = True,
) -> Optional[str]:
    """Process a PDF document end-to-end. Returns final processing_status or None if not claimed."""
    if force_claim:
        claimed = repo.claim_document_for_processing(document_id)
        if not claimed:
            logger.info("Document %s not claimed (already processing, ready, or deleted)", document_id)
            return None

    doc = repo.get_document_internal(document_id)
    if doc is None or not doc.get("storage_key"):
        return None

    try:
        pdf_path = storage.get_path(doc["storage_key"])
    except FileNotFoundError:
        repo.update_document_after_processing(
            document_id,
            page_count=None,
            processing_status="failed",
            error_code="STORAGE_FILE_MISSING",
        )
        return "failed"

    try:
        import fitz
    except ImportError:
        repo.update_document_after_processing(
            document_id,
            page_count=None,
            processing_status="failed",
            error_code="PYMUPDF_UNAVAILABLE",
        )
        return "failed"

    page_word_spans: Dict[int, List[WordSpan]] = {}
    page_ids: Dict[int, str] = {}
    page_texts: Dict[int, str] = {}
    failed_pages = 0
    succeeded_pages = 0
    page_count = 0

    hint_lang = doc.get("language_code") if doc.get("language_source") == "manual" else None

    try:
        pdf = fitz.open(str(pdf_path))
    except Exception as exc:
        logger.warning("Failed to open PDF %s: %s", document_id, exc)
        repo.update_document_after_processing(
            document_id,
            page_count=None,
            processing_status="failed",
            error_code="INVALID_PDF",
        )
        return "failed"

    try:
        page_count = int(pdf.page_count)
        if page_count <= 0:
            repo.update_document_after_processing(
                document_id,
                page_count=None,
                processing_status="failed",
                error_code="EMPTY_PDF",
            )
            return "failed"

        for idx in range(page_count):
            page_number = idx + 1
            try:
                page = pdf.load_page(idx)
                extracted = extract_page_embedded_text(fitz, page, page_number)
                non_ws_len = len("".join(extracted.extracted_text.split()))

                if non_ws_len < settings.ocr_min_text_chars:
                    # Page looks scanned / image-only -> attempt Tesseract OCR
                    ocr_res = run_ocr_on_page(fitz, page, settings, hint_language=hint_lang)
                    if ocr_res.error is None:
                        method = "ocr"
                        text = ocr_res.extracted_text
                        ocr_conf = ocr_res.ocr_confidence
                        needs_review = ocr_res.needs_review
                        spans = ocr_res.word_spans
                        status = "ready"
                    else:
                        # OCR unavailable or failed: keep whatever selectable text existed
                        # and flag the page for human review.
                        method = "ocr"
                        text = extracted.extracted_text
                        ocr_conf = 0.0
                        needs_review = True
                        spans = extracted.word_spans
                        # If we had no text at all and OCR failed, mark page failed (partial/failed doc)
                        status = "ready" if non_ws_len > 0 else "failed"
                        logger.info(
                            "OCR unavailable for doc=%s page=%s: %s",
                            document_id,
                            page_number,
                            ocr_res.error,
                        )
                else:
                    method = "embedded_text"
                    text = extracted.extracted_text
                    ocr_conf = None
                    needs_review = False
                    spans = extracted.word_spans
                    status = "ready"

                pid = repo.upsert_page(
                    document_id=document_id,
                    page_number=page_number,
                    extracted_text=text,
                    extraction_method=method,
                    ocr_confidence=ocr_conf,
                    needs_review=needs_review,
                    width_pt=extracted.width_pt,
                    height_pt=extracted.height_pt,
                    rotation=extracted.rotation,
                    processing_status=status,
                )
                if pid is None:
                    # Document was soft-deleted mid-processing; stop immediately.
                    return None
                page_ids[page_number] = pid
                page_texts[page_number] = text
                page_word_spans[page_number] = spans

                if status == "ready":
                    succeeded_pages += 1
                else:
                    failed_pages += 1
            except Exception as exc:
                logger.warning("Page %s failed for doc %s: %s", page_number, document_id, exc)
                failed_pages += 1
                repo.upsert_page(
                    document_id=document_id,
                    page_number=page_number,
                    extracted_text="",
                    extraction_method=None,
                    ocr_confidence=None,
                    needs_review=True,
                    width_pt=595.28,
                    height_pt=841.89,
                    rotation=0,
                    processing_status="failed",
                )
    finally:
        pdf.close()

    # Combine extracted text for language identification (unless reviewer manually chose it)
    combined_text = "\n".join(page_texts.get(i, "") for i in range(1, page_count + 1))

    if doc.get("language_source") == "manual" and doc.get("language_code"):
        effective_lang: Optional[str] = doc["language_code"]
        lang_conf = doc.get("language_confidence")
        lang_source = "manual"
        lang_needs_review = False
    else:
        lid = detect_document_language(combined_text, settings)
        effective_lang = lid.language_code
        lang_conf = lid.confidence
        lang_source = "model" if lid.language_code is not None or lid.backend_used != "none" else None
        lang_needs_review = lid.needs_review

    # Run proofreading checks ONLY when language_code is known (per DB design doc)
    if effective_lang is not None:
        suggestions_to_insert: List[Dict] = []
        for page_number, pid in page_ids.items():
            text = page_texts.get(page_number, "")
            if not text:
                continue
            spans = page_word_spans.get(page_number, [])
            pr = run_proofreading_checks(
                settings=settings,
                page_id=pid,
                page_number=page_number,
                extracted_text=text,
                language_code=effective_lang,
                word_spans=spans,
            )
            for s in pr.suggestions:
                suggestions_to_insert.append(
                    {
                        "page_id": s.page_id,
                        "page_number": s.page_number,
                        "issue_type": s.issue_type,
                        "original_text": s.original_text,
                        "proposed_correction": s.proposed_correction,
                        "explanation": s.explanation,
                        "confidence": s.confidence,
                        "language_code": s.language_code,
                        "start_offset": s.start_offset,
                        "end_offset": s.end_offset,
                        "bounding_boxes": s.bounding_boxes,
                    }
                )
        if suggestions_to_insert:
            repo.insert_suggestions_dedup(document_id, suggestions_to_insert)

    # Determine final document status
    if succeeded_pages == 0:
        final_status = "failed"
        error_code = "NO_TEXT_EXTRACTED_OCR_UNAVAILABLE"
    elif failed_pages > 0:
        final_status = "partial"
        error_code = "SOME_PAGES_FAILED"
    else:
        final_status = "ready"
        error_code = None

    repo.update_document_after_processing(
        document_id,
        page_count=page_count,
        processing_status=final_status,
        error_code=error_code,
        language_code=effective_lang,
        language_confidence=lang_conf,
        language_source=lang_source,
        language_needs_review=lang_needs_review,
        preserve_manual_language=True,
    )
    return final_status


def rerun_checks_for_confirmed_language(
    *,
    document_id: str,
    owner_ref: str,
    language_code: str,
    repo: ClearDocRepository,
    storage: LocalPrivateStorage,
    settings: Settings,
) -> int:
    """Re-run proofreading checks using the reviewer's confirmed language."""
    doc = repo.get_document_detail(document_id, owner_ref)
    if doc is None:
        return 0
    pages = repo.get_pages_for_processing(document_id)
    storage_key = repo.get_document_storage_key(document_id, owner_ref)
    spans_by_page: Dict[int, List[WordSpan]] = {}

    if storage_key and storage.exists(storage_key):
        try:
            import fitz

            pdf_path = storage.get_path(storage_key)
            with fitz.open(str(pdf_path)) as pdf:
                for p in pages:
                    if p.get("extraction_method") == "embedded_text" and p["page_number"] <= pdf.page_count:
                        ex = extract_page_embedded_text(
                            fitz, pdf.load_page(p["page_number"] - 1), p["page_number"]
                        )
                        if ex.extracted_text == p["extracted_text"]:
                            spans_by_page[p["page_number"]] = ex.word_spans
        except Exception:
            spans_by_page = {}

    drafts: List[Dict] = []
    for p in pages:
        if not p.get("extracted_text"):
            continue
        pr = run_proofreading_checks(
            settings=settings,
            page_id=p["id"],
            page_number=p["page_number"],
            extracted_text=p["extracted_text"],
            language_code=language_code,
            word_spans=spans_by_page.get(p["page_number"], []),
        )
        for s in pr.suggestions:
            drafts.append(
                {
                    "page_id": s.page_id,
                    "page_number": s.page_number,
                    "issue_type": s.issue_type,
                    "original_text": s.original_text,
                    "proposed_correction": s.proposed_correction,
                    "explanation": s.explanation,
                    "confidence": s.confidence,
                    "language_code": s.language_code,
                    "start_offset": s.start_offset,
                    "end_offset": s.end_offset,
                    "bounding_boxes": s.bounding_boxes,
                }
            )
    if not drafts:
        return 0
    return repo.insert_suggestions_dedup(document_id, drafts)
