"""Parameterized SQL repository implementing Sections 8, 9, 10, and 11 of the DB design.

Never logs document text. Never accepts owner_ref from client payloads.
Supports PostgreSQL 13+ natively and mirrors identical semantics for dev-only SQLite.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.db import Database


class ConflictError(Exception):
    """HTTP 409 conflict (e.g., overlapping accepted/edited suggestion or mismatched request_id)."""


class NotFoundError(Exception):
    """HTTP 404 resource not found or owned by another session."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _row_to_dict(row: Any) -> Dict[str, Any]:
    if row is None:
        return {}
    return dict(row)


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return bool(int(value)) if value is not None else False


def _as_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    return float(value)


def _parse_json(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return json.loads(value)
    return None


def compute_dedupe_key(
    page_number: int,
    start_offset: int,
    end_offset: int,
    issue_type: str,
    proposed_correction: str,
) -> str:
    payload = f"{page_number}|{start_offset}|{end_offset}|{issue_type}|{proposed_correction}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _q(engine: str, sql: str) -> str:
    """Convert %s placeholders to ? for SQLite fallback."""
    if engine == "sqlite":
        return sql.replace("%s", "?")
    return sql


class ClearDocRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Documents
    # ------------------------------------------------------------------

    def create_document_idempotent(
        self,
        *,
        document_id: str,
        owner_ref: str,
        idempotency_key: str,
        original_filename: str,
        storage_key: str,
        file_size_bytes: int,
        sha256: str,
        retention_days: int = 7,
    ) -> Tuple[Dict[str, Any], bool]:
        """Insert document with UNIQUE (owner_ref, idempotency_key).

        Returns (row_dict, created_new). If created_new is False, caller must remove
        the redundant newly uploaded file from private storage.
        """
        now = utc_now()
        delete_after = now + timedelta(days=max(1, retention_days))
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            if eng == "postgresql":
                cur.execute(
                    """
                    INSERT INTO documents (
                        id, owner_ref, idempotency_key, original_filename, storage_key,
                        mime_type, file_size_bytes, sha256, processing_status,
                        language_needs_review, delete_after, created_at, updated_at
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        'application/pdf', %s, %s, 'uploaded',
                        true, %s, %s, %s
                    )
                    ON CONFLICT (owner_ref, idempotency_key) DO NOTHING
                    RETURNING *
                    """,
                    (
                        document_id,
                        owner_ref,
                        idempotency_key,
                        original_filename[:255],
                        storage_key,
                        file_size_bytes,
                        sha256,
                        delete_after,
                        now,
                        now,
                    ),
                )
                row = cur.fetchone()
                if row is not None:
                    return self._normalize_document(_row_to_dict(row)), True
                cur.execute(
                    """
                    SELECT d.*, l.name AS language
                    FROM documents d
                    LEFT JOIN languages l ON l.code = d.language_code
                    WHERE d.owner_ref = %s AND d.idempotency_key = %s
                    """,
                    (owner_ref, idempotency_key),
                )
                existing = cur.fetchone()
                if existing is None:
                    raise RuntimeError("Idempotent insert conflict but existing row missing")
                return self._normalize_document(_row_to_dict(existing)), False
            else:
                cur.execute(
                    """
                    INSERT OR IGNORE INTO documents (
                        id, owner_ref, idempotency_key, original_filename, storage_key,
                        mime_type, file_size_bytes, sha256, processing_status,
                        language_needs_review, delete_after, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'application/pdf', ?, ?, 'uploaded', 1, ?, ?, ?)
                    """,
                    (
                        document_id,
                        owner_ref,
                        idempotency_key,
                        original_filename[:255],
                        storage_key,
                        file_size_bytes,
                        sha256,
                        iso_utc(delete_after),
                        iso_utc(now),
                        iso_utc(now),
                    ),
                )
                created = cur.rowcount == 1
                cur.execute(
                    """
                    SELECT d.*, l.name AS language
                    FROM documents d
                    LEFT JOIN languages l ON l.code = d.language_code
                    WHERE d.owner_ref = ? AND d.idempotency_key = ?
                    """,
                    (owner_ref, idempotency_key),
                )
                existing = cur.fetchone()
                return self._normalize_document(_row_to_dict(existing)), created

    def list_documents(self, owner_ref: str, limit: int = 50) -> List[Dict[str, Any]]:
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT d.id, d.original_filename, d.file_size_bytes, d.page_count,
                           d.processing_status, d.error_code, d.language_code,
                           l.name AS language, d.language_confidence, d.language_source,
                           d.language_needs_review, d.created_at, d.updated_at,
                           COALESCE(s.pending_count, 0) AS pending_issues_count,
                           COALESCE(s.total_count, 0) AS total_issues_count,
                           COALESCE(p.needs_review_count, 0) AS needs_review_pages_count
                    FROM documents d
                    LEFT JOIN languages l ON l.code = d.language_code
                    LEFT JOIN (
                        SELECT document_id,
                               COUNT(*) AS total_count,
                               SUM(CASE WHEN decision = 'pending' THEN 1 ELSE 0 END) AS pending_count
                        FROM proofreading_suggestions
                        GROUP BY document_id
                    ) s ON s.document_id = d.id
                    LEFT JOIN (
                        SELECT document_id,
                               SUM(CASE WHEN needs_review THEN 1 ELSE 0 END) AS needs_review_count
                        FROM document_pages
                        GROUP BY document_id
                    ) p ON p.document_id = d.id
                    WHERE d.owner_ref = %s AND d.deleted_at IS NULL
                    ORDER BY d.created_at DESC
                    LIMIT %s
                    """,
                ),
                (owner_ref, limit),
            )
            rows = cur.fetchall()
            return [self._normalize_document(_row_to_dict(r)) for r in rows]

    def get_document_detail(self, document_id: str, owner_ref: str) -> Optional[Dict[str, Any]]:
        """Implements Query 1 + Query 3 + page summaries."""
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            # Query 1
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT d.id, d.original_filename, d.mime_type, d.file_size_bytes, d.sha256,
                           d.page_count, d.processing_status, d.error_code,
                           d.language_code, l.name AS language,
                           d.language_confidence, d.language_source, d.language_needs_review,
                           d.delete_after, d.created_at, d.updated_at
                    FROM documents d
                    LEFT JOIN languages l ON l.code = d.language_code
                    WHERE d.id = %s AND d.owner_ref = %s AND d.deleted_at IS NULL
                    """,
                ),
                (document_id, owner_ref),
            )
            row = cur.fetchone()
            if row is None:
                return None
            doc = self._normalize_document(_row_to_dict(row))

            # Query 3: pending suggestions by issue_type
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT s.issue_type, COUNT(*) AS pending
                    FROM proofreading_suggestions s
                    JOIN documents d ON d.id = s.document_id
                    WHERE d.id = %s AND d.owner_ref = %s
                      AND d.deleted_at IS NULL AND s.decision = 'pending'
                    GROUP BY s.issue_type
                    ORDER BY s.issue_type
                    """,
                ),
                (document_id, owner_ref),
            )
            pending_by_type = {str(r["issue_type"] if isinstance(r, dict) else r[0]): int(r["pending"] if isinstance(r, dict) else r[1]) for r in cur.fetchall()}

            cur.execute(
                _q(
                    eng,
                    """
                    SELECT COUNT(*) AS total_count
                    FROM proofreading_suggestions s
                    JOIN documents d ON d.id = s.document_id
                    WHERE d.id = %s AND d.owner_ref = %s AND d.deleted_at IS NULL
                    """,
                ),
                (document_id, owner_ref),
            )
            total_row = cur.fetchone()
            total_count = int(total_row["total_count"] if isinstance(total_row, dict) else total_row[0])

            cur.execute(
                _q(
                    eng,
                    """
                    SELECT p.page_number, p.extraction_method, p.ocr_confidence,
                           p.needs_review, p.width_pt, p.height_pt, p.rotation,
                           p.processing_status,
                           COALESCE(sc.pending_count, 0) AS pending_issues_count,
                           COALESCE(sc.total_count, 0) AS total_issues_count
                    FROM document_pages p
                    LEFT JOIN (
                        SELECT page_id,
                               COUNT(*) AS total_count,
                               SUM(CASE WHEN decision = 'pending' THEN 1 ELSE 0 END) AS pending_count
                        FROM proofreading_suggestions
                        GROUP BY page_id
                    ) sc ON sc.page_id = p.id
                    WHERE p.document_id = %s
                    ORDER BY p.page_number ASC
                    """,
                ),
                (document_id,),
            )
            pages = []
            needs_review_pages = 0
            for pr in cur.fetchall():
                pd = _row_to_dict(pr)
                nr = _as_bool(pd.get("needs_review"))
                if nr:
                    needs_review_pages += 1
                pages.append(
                    {
                        "page_number": int(pd["page_number"]),
                        "extraction_method": pd.get("extraction_method"),
                        "ocr_confidence": _as_float(pd.get("ocr_confidence")),
                        "needs_review": nr,
                        "width_pt": _as_float(pd.get("width_pt")),
                        "height_pt": _as_float(pd.get("height_pt")),
                        "rotation": int(pd.get("rotation") or 0),
                        "processing_status": pd["processing_status"],
                        "pending_issues_count": int(pd.get("pending_issues_count") or 0),
                        "total_issues_count": int(pd.get("total_issues_count") or 0),
                    }
                )

            doc["pending_by_type"] = pending_by_type
            doc["pending_issues_count"] = sum(pending_by_type.values())
            doc["total_issues_count"] = total_count
            doc["needs_review_pages_count"] = needs_review_pages
            doc["pages"] = pages
            return doc

    def get_document_storage_key(self, document_id: str, owner_ref: str) -> Optional[str]:
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT storage_key FROM documents
                    WHERE id = %s AND owner_ref = %s AND deleted_at IS NULL
                    """,
                ),
                (document_id, owner_ref),
            )
            row = cur.fetchone()
            if not row:
                return None
            return row["storage_key"] if isinstance(row, dict) else row[0]

    def get_document_internal(self, document_id: str) -> Optional[Dict[str, Any]]:
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    "SELECT * FROM documents WHERE id = %s AND deleted_at IS NULL",
                ),
                (document_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            return self._normalize_document(_row_to_dict(row), include_internal=True)

    # ------------------------------------------------------------------
    # Processing Claim & Worker Updates (Section 11)
    # ------------------------------------------------------------------

    def reset_stale_processing(self, stale_minutes: int = 15) -> int:
        cutoff = utc_now() - timedelta(minutes=max(1, stale_minutes))
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            if eng == "postgresql":
                cur.execute(
                    """
                    UPDATE documents
                    SET processing_status = 'failed', error_code = 'PROCESSING_TIMEOUT'
                    WHERE deleted_at IS NULL
                      AND processing_status = 'processing'
                      AND updated_at < %s
                    """,
                    (cutoff,),
                )
            else:
                cur.execute(
                    """
                    UPDATE documents
                    SET processing_status = 'failed', error_code = 'PROCESSING_TIMEOUT'
                    WHERE deleted_at IS NULL
                      AND processing_status = 'processing'
                      AND updated_at < ?
                    """,
                    (iso_utc(cutoff),),
                )
            return cur.rowcount or 0

    def claim_document_for_processing(self, document_id: str) -> bool:
        """Atomically transition uploaded/failed/partial -> processing."""
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            if eng == "postgresql":
                cur.execute(
                    """
                    UPDATE documents
                    SET processing_status = 'processing', error_code = NULL
                    WHERE id = %s AND deleted_at IS NULL
                      AND processing_status IN ('uploaded', 'failed', 'partial')
                    RETURNING id
                    """,
                    (document_id,),
                )
                return cur.fetchone() is not None
            else:
                cur.execute(
                    """
                    UPDATE documents
                    SET processing_status = 'processing', error_code = NULL
                    WHERE id = ? AND deleted_at IS NULL
                      AND processing_status IN ('uploaded', 'failed', 'partial')
                    """,
                    (document_id,),
                )
                return cur.rowcount == 1

    def update_document_after_processing(
        self,
        document_id: str,
        *,
        page_count: Optional[int],
        processing_status: str,
        error_code: Optional[str],
        language_code: Optional[str] = None,
        language_confidence: Optional[float] = None,
        language_source: Optional[str] = None,
        language_needs_review: Optional[bool] = None,
        preserve_manual_language: bool = True,
    ) -> bool:
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            # Stop workers from writing to deleted documents
            cur.execute(
                _q(
                    eng,
                    "SELECT deleted_at, language_source FROM documents WHERE id = %s",
                ),
                (document_id,),
            )
            row = cur.fetchone()
            if not row:
                return False
            rd = _row_to_dict(row)
            if rd.get("deleted_at") is not None:
                return False

            keep_manual = preserve_manual_language and rd.get("language_source") == "manual"
            if keep_manual:
                cur.execute(
                    _q(
                        eng,
                        """
                        UPDATE documents
                        SET page_count = COALESCE(%s, page_count),
                            processing_status = %s,
                            error_code = %s
                        WHERE id = %s AND deleted_at IS NULL
                        """,
                    ),
                    (page_count, processing_status, error_code, document_id),
                )
            else:
                lang_review_val = (
                    language_needs_review
                    if eng == "postgresql"
                    else (1 if language_needs_review else 0)
                    if language_needs_review is not None
                    else None
                )
                cur.execute(
                    _q(
                        eng,
                        """
                        UPDATE documents
                        SET page_count = COALESCE(%s, page_count),
                            processing_status = %s,
                            error_code = %s,
                            language_code = %s,
                            language_confidence = %s,
                            language_source = %s,
                            language_needs_review = COALESCE(%s, language_needs_review)
                        WHERE id = %s AND deleted_at IS NULL
                        """,
                    ),
                    (
                        page_count,
                        processing_status,
                        error_code,
                        language_code,
                        language_confidence,
                        language_source,
                        lang_review_val,
                        document_id,
                    ),
                )
            return cur.rowcount == 1

    def set_manual_language(
        self, document_id: str, owner_ref: str, language_code: str
    ) -> Dict[str, Any]:
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            false_val = False if eng == "postgresql" else 0
            cur.execute(
                _q(
                    eng,
                    """
                    UPDATE documents
                    SET language_code = %s,
                        language_source = 'manual',
                        language_needs_review = %s
                    WHERE id = %s AND owner_ref = %s AND deleted_at IS NULL
                    """,
                ),
                (language_code, false_val, document_id, owner_ref),
            )
            if cur.rowcount == 0:
                raise NotFoundError("Document not found")
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT d.*, l.name AS language
                    FROM documents d LEFT JOIN languages l ON l.code = d.language_code
                    WHERE d.id = %s
                    """,
                ),
                (document_id,),
            )
            return self._normalize_document(_row_to_dict(cur.fetchone()))

    def upsert_page(
        self,
        *,
        document_id: str,
        page_number: int,
        extracted_text: str,
        extraction_method: Optional[str],
        ocr_confidence: Optional[float],
        needs_review: bool,
        width_pt: Optional[float],
        height_pt: Optional[float],
        rotation: int,
        processing_status: str,
    ) -> Optional[str]:
        """Upsert page on (document_id, page_number).

        Per Section 11: Do NOT overwrite extracted_text once suggestions exist.
        Returns page_id, or None if document was soft-deleted.
        """
        now = utc_now()
        page_id = str(uuid.uuid4())
        rotation_norm = rotation if rotation in (0, 90, 180, 270) else 0
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(eng, "SELECT deleted_at FROM documents WHERE id = %s"),
                (document_id,),
            )
            drow = cur.fetchone()
            if not drow or _row_to_dict(drow).get("deleted_at") is not None:
                return None

            cur.execute(
                _q(
                    eng,
                    "SELECT id FROM document_pages WHERE document_id = %s AND page_number = %s",
                ),
                (document_id, page_number),
            )
            existing = cur.fetchone()
            if existing:
                eid = _row_to_dict(existing)["id"]
                cur.execute(
                    _q(
                        eng,
                        "SELECT COUNT(*) AS cnt FROM proofreading_suggestions WHERE page_id = %s",
                    ),
                    (eid,),
                )
                cnt = int(_row_to_dict(cur.fetchone())["cnt"])
                if cnt == 0:
                    nr_val = needs_review if eng == "postgresql" else (1 if needs_review else 0)
                    cur.execute(
                        _q(
                            eng,
                            """
                            UPDATE document_pages
                            SET extracted_text = %s,
                                reviewed_text = NULL,
                                extraction_method = %s,
                                ocr_confidence = %s,
                                needs_review = %s,
                                width_pt = %s,
                                height_pt = %s,
                                rotation = %s,
                                processing_status = %s
                            WHERE id = %s
                            """,
                        ),
                        (
                            extracted_text,
                            extraction_method,
                            ocr_confidence,
                            nr_val,
                            width_pt,
                            height_pt,
                            rotation_norm,
                            processing_status,
                            eid,
                        ),
                    )
                return str(eid)

            nr_val = needs_review if eng == "postgresql" else (1 if needs_review else 0)
            now_val = now if eng == "postgresql" else iso_utc(now)
            cur.execute(
                _q(
                    eng,
                    """
                    INSERT INTO document_pages (
                        id, document_id, page_number, extracted_text, reviewed_text,
                        extraction_method, ocr_confidence, needs_review,
                        width_pt, height_pt, rotation, processing_status,
                        created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                ),
                (
                    page_id,
                    document_id,
                    page_number,
                    extracted_text,
                    extraction_method,
                    ocr_confidence,
                    nr_val,
                    width_pt,
                    height_pt,
                    rotation_norm,
                    processing_status,
                    now_val,
                    now_val,
                ),
            )
            return page_id

    def get_pages_for_processing(self, document_id: str) -> List[Dict[str, Any]]:
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT * FROM document_pages
                    WHERE document_id = %s
                    ORDER BY page_number ASC
                    """,
                ),
                (document_id,),
            )
            return [self._normalize_page(_row_to_dict(r)) for r in cur.fetchall()]

    def insert_suggestions_dedup(
        self, document_id: str, suggestions: List[Dict[str, Any]]
    ) -> int:
        """Insert suggestions with ON CONFLICT (document_id, dedupe_key) DO NOTHING."""
        if not suggestions:
            return 0
        now = utc_now()
        inserted = 0
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(eng, "SELECT deleted_at FROM documents WHERE id = %s"),
                (document_id,),
            )
            drow = cur.fetchone()
            if not drow or _row_to_dict(drow).get("deleted_at") is not None:
                return 0

            for s in suggestions:
                dedupe_key = compute_dedupe_key(
                    s["page_number"],
                    s["start_offset"],
                    s["end_offset"],
                    s["issue_type"],
                    s["proposed_correction"],
                )
                bbox_val = s.get("bounding_boxes")
                bbox_param = json.dumps(bbox_val) if bbox_val is not None else None
                sid = str(uuid.uuid4())
                now_val = now if eng == "postgresql" else iso_utc(now)
                if eng == "postgresql":
                    cur.execute(
                        """
                        INSERT INTO proofreading_suggestions (
                            id, document_id, page_id, issue_type, original_text,
                            proposed_correction, final_text, explanation, confidence,
                            language_code, start_offset, end_offset, bounding_boxes,
                            decision, dedupe_key, reviewed_at, created_at, updated_at
                        ) VALUES (
                            %s, %s, %s, %s, %s,
                            %s, NULL, %s, %s,
                            %s, %s, %s, %s::jsonb,
                            'pending', %s, NULL, %s, %s
                        )
                        ON CONFLICT (document_id, dedupe_key) DO NOTHING
                        """,
                        (
                            sid,
                            document_id,
                            s["page_id"],
                            s["issue_type"],
                            s["original_text"],
                            s["proposed_correction"],
                            s.get("explanation"),
                            s.get("confidence"),
                            s["language_code"],
                            s["start_offset"],
                            s["end_offset"],
                            bbox_param,
                            dedupe_key,
                            now_val,
                            now_val,
                        ),
                    )
                else:
                    cur.execute(
                        """
                        INSERT OR IGNORE INTO proofreading_suggestions (
                            id, document_id, page_id, issue_type, original_text,
                            proposed_correction, final_text, explanation, confidence,
                            language_code, start_offset, end_offset, bounding_boxes,
                            decision, dedupe_key, reviewed_at, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL, ?, ?)
                        """,
                        (
                            sid,
                            document_id,
                            s["page_id"],
                            s["issue_type"],
                            s["original_text"],
                            s["proposed_correction"],
                            s.get("explanation"),
                            s.get("confidence"),
                            s["language_code"],
                            s["start_offset"],
                            s["end_offset"],
                            bbox_param,
                            dedupe_key,
                            now_val,
                            now_val,
                        ),
                    )
                inserted += max(0, cur.rowcount or 0)
        return inserted

    # ------------------------------------------------------------------
    # Page View (Query 2)
    # ------------------------------------------------------------------

    def get_page_with_suggestions(
        self, document_id: str, owner_ref: str, page_number: int
    ) -> Optional[Dict[str, Any]]:
        """Implements Query 2: group rows into one page with ordered suggestions array."""
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT p.id AS page_id, p.document_id, p.page_number,
                           p.extracted_text, p.reviewed_text, p.extraction_method,
                           p.ocr_confidence, p.needs_review, p.width_pt, p.height_pt,
                           p.rotation, p.processing_status,
                           s.id AS suggestion_id, s.issue_type, s.original_text,
                           s.proposed_correction, s.final_text, s.explanation,
                           s.confidence, s.language_code, s.start_offset, s.end_offset,
                           s.bounding_boxes, s.decision, s.reviewed_at
                    FROM documents d
                    JOIN document_pages p ON p.document_id = d.id
                    LEFT JOIN proofreading_suggestions s ON s.page_id = p.id
                    WHERE d.id = %s AND d.owner_ref = %s
                      AND d.deleted_at IS NULL AND p.page_number = %s
                    ORDER BY s.start_offset, s.id
                    """,
                ),
                (document_id, owner_ref, page_number),
            )
            rows = cur.fetchall()
            if not rows:
                return None

            first = _row_to_dict(rows[0])
            page = {
                "id": str(first["page_id"]),
                "document_id": str(first["document_id"]),
                "page_number": int(first["page_number"]),
                "extracted_text": first["extracted_text"] or "",
                "reviewed_text": first.get("reviewed_text"),
                "extraction_method": first.get("extraction_method"),
                "ocr_confidence": _as_float(first.get("ocr_confidence")),
                "needs_review": _as_bool(first.get("needs_review")),
                "width_pt": _as_float(first.get("width_pt")),
                "height_pt": _as_float(first.get("height_pt")),
                "rotation": int(first.get("rotation") or 0),
                "processing_status": first["processing_status"],
                "suggestions": [],
            }
            for r in rows:
                rd = _row_to_dict(r)
                if rd.get("suggestion_id") is not None:
                    page["suggestions"].append(
                        {
                            "id": str(rd["suggestion_id"]),
                            "document_id": str(rd["document_id"]),
                            "page_id": str(rd["page_id"]),
                            "page_number": int(rd["page_number"]),
                            "issue_type": rd["issue_type"],
                            "original_text": rd["original_text"],
                            "proposed_correction": rd["proposed_correction"],
                            "final_text": rd.get("final_text"),
                            "explanation": rd.get("explanation"),
                            "confidence": _as_float(rd.get("confidence")),
                            "language_code": rd["language_code"],
                            "start_offset": int(rd["start_offset"]),
                            "end_offset": int(rd["end_offset"]),
                            "bounding_boxes": _parse_json(rd.get("bounding_boxes")),
                            "decision": rd["decision"],
                            "reviewed_at": iso_utc(rd.get("reviewed_at")),
                        }
                    )
            return page

    # ------------------------------------------------------------------
    # Reviewer Decision Transaction (Section 10 + Query 4)
    # ------------------------------------------------------------------

    def record_suggestion_decision(
        self,
        *,
        suggestion_id: str,
        owner_ref: str,
        action: str,
        new_text: Optional[str],
        request_id: str,
    ) -> Tuple[Dict[str, Any], bool, Optional[str]]:
        """Exact Section 10 transactional strategy.

        1. Lock the page row (FOR UPDATE in Postgres / BEGIN IMMEDIATE in SQLite).
        2. Check request_id in review_events (idempotent replay if same suggestion+action).
        3. When accept/edit, reject with ConflictError (HTTP 409) on overlapping accepted/edited range.
        4. Update suggestion & insert review_event atomically (Query 4).
        5. Set document_pages.reviewed_text = NULL.
        """
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()

            # Locate suggestion + verify ownership & non-deleted document
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT s.id, s.document_id, s.page_id, s.start_offset, s.end_offset,
                           s.original_text, s.proposed_correction, s.final_text,
                           p.page_number
                    FROM proofreading_suggestions s
                    JOIN documents d ON d.id = s.document_id
                    JOIN document_pages p ON p.id = s.page_id AND p.document_id = d.id
                    WHERE s.id = %s AND d.owner_ref = %s AND d.deleted_at IS NULL
                    """,
                ),
                (suggestion_id, owner_ref),
            )
            srow = cur.fetchone()
            if not srow:
                raise NotFoundError("Suggestion not found")
            target = _row_to_dict(srow)
            page_id = str(target["page_id"])

            # Step 1: lock the page row in Postgres (SQLite uses BEGIN IMMEDIATE above)
            if eng == "postgresql":
                cur.execute(
                    "SELECT id FROM document_pages WHERE id = %s FOR UPDATE",
                    (page_id,),
                )
                cur.fetchone()

            # Step 2: check request_id idempotency
            cur.execute(
                _q(
                    eng,
                    "SELECT id, suggestion_id, action, new_text FROM review_events WHERE request_id = %s",
                ),
                (request_id,),
            )
            ev = cur.fetchone()
            if ev is not None:
                evd = _row_to_dict(ev)
                if str(evd["suggestion_id"]) == str(suggestion_id) and evd["action"] == action:
                    cur.execute(
                        _q(
                            eng,
                            """
                            SELECT s.*, p.page_number
                            FROM proofreading_suggestions s
                            JOIN document_pages p ON p.id = s.page_id
                            WHERE s.id = %s
                            """,
                        ),
                        (suggestion_id,),
                    )
                    return self._normalize_suggestion(_row_to_dict(cur.fetchone())), True, str(evd["id"])
                raise ConflictError("request_id was already used for a different suggestion or action")

            # Step 3: reject overlapping accepted/edited suggestions on the same page
            if action in ("accept", "edit"):
                start_o = int(target["start_offset"])
                end_o = int(target["end_offset"])
                cur.execute(
                    _q(
                        eng,
                        """
                        SELECT id, start_offset, end_offset
                        FROM proofreading_suggestions
                        WHERE page_id = %s
                          AND id <> %s
                          AND decision IN ('accepted', 'edited')
                          AND NOT (end_offset <= %s OR start_offset >= %s)
                        """,
                    ),
                    (page_id, suggestion_id, start_o, end_o),
                )
                # Handle zero-length insertion ranges identically (same start == end)
                overlap = cur.fetchone()
                if overlap is None and start_o == end_o:
                    cur.execute(
                        _q(
                            eng,
                            """
                            SELECT id FROM proofreading_suggestions
                            WHERE page_id = %s
                              AND id <> %s
                              AND decision IN ('accepted', 'edited')
                              AND start_offset <= %s AND end_offset >= %s
                            """,
                        ),
                        (page_id, suggestion_id, start_o, end_o),
                    )
                    overlap = cur.fetchone()
                if overlap is not None:
                    raise ConflictError(
                        "Another accepted or edited suggestion overlaps this text span."
                    )

            # Step 4: Query 4 (update suggestion + append-only review_event)
            event_id = str(uuid.uuid4())
            now = utc_now()
            if eng == "postgresql":
                cur.execute(
                    """
                    WITH old AS (
                        SELECT s.id, COALESCE(s.final_text, s.original_text) AS previous_text
                        FROM proofreading_suggestions s
                        JOIN documents d ON d.id = s.document_id
                        WHERE s.id = %s AND d.owner_ref = %s AND d.deleted_at IS NULL
                        FOR UPDATE OF s
                    ), upd AS (
                        UPDATE proofreading_suggestions s SET
                            decision = CASE %s WHEN 'accept' THEN 'accepted'
                                               WHEN 'edit' THEN 'edited'
                                               ELSE 'dismissed' END,
                            final_text = CASE %s WHEN 'accept' THEN s.proposed_correction
                                                 WHEN 'edit' THEN %s
                                                 ELSE NULL END,
                            reviewed_at = now()
                        FROM old WHERE s.id = old.id
                        RETURNING s.id, old.previous_text
                    )
                    INSERT INTO review_events
                        (id, suggestion_id, request_id, action, previous_text, new_text)
                    SELECT %s, id, %s, %s, previous_text, %s FROM upd
                    RETURNING id
                    """,
                    (
                        suggestion_id,
                        owner_ref,
                        action,
                        action,
                        new_text,
                        event_id,
                        request_id,
                        action,
                        new_text,
                    ),
                )
                ev_inserted = cur.fetchone()
                if ev_inserted is None:
                    raise NotFoundError("Suggestion not found")
                event_id = str(_row_to_dict(ev_inserted)["id"])
            else:
                previous_text = (
                    target["final_text"]
                    if target.get("final_text") is not None
                    else target["original_text"]
                )
                new_decision = (
                    "accepted" if action == "accept" else "edited" if action == "edit" else "dismissed"
                )
                new_final = (
                    target["proposed_correction"]
                    if action == "accept"
                    else new_text
                    if action == "edit"
                    else None
                )
                now_iso = iso_utc(now)
                cur.execute(
                    """
                    UPDATE proofreading_suggestions
                    SET decision = ?, final_text = ?, reviewed_at = ?
                    WHERE id = ?
                    """,
                    (new_decision, new_final, now_iso, suggestion_id),
                )
                if cur.rowcount == 0:
                    raise NotFoundError("Suggestion not found")
                cur.execute(
                    """
                    INSERT INTO review_events
                        (id, suggestion_id, request_id, action, previous_text, new_text, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (event_id, suggestion_id, request_id, action, previous_text, new_text, now_iso),
                )

            # Step 5: invalidate cached reviewed_text on the page
            cur.execute(
                _q(
                    eng,
                    "UPDATE document_pages SET reviewed_text = NULL WHERE id = %s",
                ),
                (page_id,),
            )

            cur.execute(
                _q(
                    eng,
                    """
                    SELECT s.*, p.page_number
                    FROM proofreading_suggestions s
                    JOIN document_pages p ON p.id = s.page_id
                    WHERE s.id = %s
                    """,
                ),
                (suggestion_id,),
            )
            return self._normalize_suggestion(_row_to_dict(cur.fetchone())), False, event_id

    def get_review_events_for_suggestion(self, suggestion_id: str, owner_ref: str) -> List[Dict[str, Any]]:
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT e.id, e.suggestion_id, e.request_id, e.action,
                           e.previous_text, e.new_text, e.created_at
                    FROM review_events e
                    JOIN proofreading_suggestions s ON s.id = e.suggestion_id
                    JOIN documents d ON d.id = s.document_id
                    WHERE e.suggestion_id = %s AND d.owner_ref = %s AND d.deleted_at IS NULL
                    ORDER BY e.created_at ASC
                    """,
                ),
                (suggestion_id, owner_ref),
            )
            return [_row_to_dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------
    # Reviewed text rebuild & Exports (Query 5 + Section 10)
    # ------------------------------------------------------------------

    def get_pages_and_approved_suggestions(
        self, document_id: str, owner_ref: str
    ) -> Optional[List[Dict[str, Any]]]:
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    "SELECT id FROM documents WHERE id = %s AND owner_ref = %s AND deleted_at IS NULL",
                ),
                (document_id, owner_ref),
            )
            if cur.fetchone() is None:
                return None

            cur.execute(
                _q(
                    eng,
                    """
                    SELECT id, page_number, extracted_text, width_pt, height_pt, rotation
                    FROM document_pages
                    WHERE document_id = %s
                    ORDER BY page_number ASC
                    """,
                ),
                (document_id,),
            )
            pages = [_row_to_dict(r) for r in cur.fetchall()]

            cur.execute(
                _q(
                    eng,
                    """
                    SELECT page_id, start_offset, end_offset, final_text, decision
                    FROM proofreading_suggestions
                    WHERE document_id = %s AND decision IN ('accepted', 'edited')
                    ORDER BY start_offset DESC, end_offset DESC
                    """,
                ),
                (document_id,),
            )
            by_page: Dict[str, List[Dict[str, Any]]] = {}
            for r in cur.fetchall():
                rd = _row_to_dict(r)
                by_page.setdefault(str(rd["page_id"]), []).append(rd)

            for p in pages:
                p["approved_suggestions"] = by_page.get(str(p["id"]), [])
            return pages

    def save_reviewed_text(self, page_id: str, reviewed_text: str) -> None:
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    "UPDATE document_pages SET reviewed_text = %s WHERE id = %s",
                ),
                (reviewed_text, page_id),
            )

    def create_export_idempotent(
        self,
        *,
        document_id: str,
        owner_ref: str,
        idempotency_key: str,
        export_format: str,
    ) -> Tuple[Dict[str, Any], bool]:
        export_id = str(uuid.uuid4())
        now = utc_now()
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    "SELECT id FROM documents WHERE id = %s AND owner_ref = %s AND deleted_at IS NULL",
                ),
                (document_id, owner_ref),
            )
            if cur.fetchone() is None:
                raise NotFoundError("Document not found")

            now_val = now if eng == "postgresql" else iso_utc(now)
            if eng == "postgresql":
                cur.execute(
                    """
                    INSERT INTO exports (id, document_id, idempotency_key, format, status, created_at, updated_at)
                    VALUES (%s, %s, %s, %s, 'queued', %s, %s)
                    ON CONFLICT (document_id, idempotency_key) DO NOTHING
                    RETURNING *
                    """,
                    (export_id, document_id, idempotency_key, export_format, now_val, now_val),
                )
                row = cur.fetchone()
                if row is not None:
                    return self._normalize_export(_row_to_dict(row)), True
                cur.execute(
                    "SELECT * FROM exports WHERE document_id = %s AND idempotency_key = %s",
                    (document_id, idempotency_key),
                )
                return self._normalize_export(_row_to_dict(cur.fetchone())), False
            else:
                cur.execute(
                    """
                    INSERT OR IGNORE INTO exports (id, document_id, idempotency_key, format, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'queued', ?, ?)
                    """,
                    (export_id, document_id, idempotency_key, export_format, now_val, now_val),
                )
                created = cur.rowcount == 1
                cur.execute(
                    "SELECT * FROM exports WHERE document_id = ? AND idempotency_key = ?",
                    (document_id, idempotency_key),
                )
                return self._normalize_export(_row_to_dict(cur.fetchone())), created

    def update_export_status(
        self,
        export_id: str,
        *,
        status: str,
        storage_key: Optional[str] = None,
        error_code: Optional[str] = None,
    ) -> None:
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    """
                    UPDATE exports
                    SET status = %s, storage_key = %s, error_code = %s
                    WHERE id = %s
                    """,
                ),
                (status, storage_key, error_code, export_id),
            )

    def list_exports(self, document_id: str, owner_ref: str) -> Optional[List[Dict[str, Any]]]:
        """Implements Query 5."""
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    "SELECT id FROM documents WHERE id = %s AND owner_ref = %s AND deleted_at IS NULL",
                ),
                (document_id, owner_ref),
            )
            if cur.fetchone() is None:
                return None

            cur.execute(
                _q(
                    eng,
                    """
                    SELECT e.id, e.document_id, e.format, e.status,
                           e.storage_key, e.error_code, e.created_at
                    FROM exports e
                    JOIN documents d ON d.id = e.document_id
                    WHERE d.id = %s AND d.owner_ref = %s AND d.deleted_at IS NULL
                    ORDER BY e.created_at DESC
                    """,
                ),
                (document_id, owner_ref),
            )
            return [self._normalize_export(_row_to_dict(r), include_storage_key=True) for r in cur.fetchall()]

    def get_export_for_download(self, export_id: str, owner_ref: str) -> Optional[Dict[str, Any]]:
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT e.id, e.document_id, e.format, e.status, e.storage_key,
                           d.original_filename
                    FROM exports e
                    JOIN documents d ON d.id = e.document_id
                    WHERE e.id = %s AND d.owner_ref = %s AND d.deleted_at IS NULL
                    """,
                ),
                (export_id, owner_ref),
            )
            row = cur.fetchone()
            return _row_to_dict(row) if row else None

    # ------------------------------------------------------------------
    # Soft delete & Safe Cleanup (Section 4)
    # ------------------------------------------------------------------

    def soft_delete_document(self, document_id: str, owner_ref: str) -> bool:
        now = utc_now()
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            now_val = now if eng == "postgresql" else iso_utc(now)
            cur.execute(
                _q(
                    eng,
                    """
                    UPDATE documents
                    SET deleted_at = %s
                    WHERE id = %s AND owner_ref = %s AND deleted_at IS NULL
                    """,
                ),
                (now_val, document_id, owner_ref),
            )
            return cur.rowcount == 1

    def list_documents_due_for_cleanup(self, limit: int = 100) -> List[Dict[str, Any]]:
        now = utc_now()
        with self.db.connection() as (eng, conn):
            cur = conn.cursor()
            now_val = now if eng == "postgresql" else iso_utc(now)
            cur.execute(
                _q(
                    eng,
                    """
                    SELECT id, storage_key
                    FROM documents
                    WHERE deleted_at IS NOT NULL OR delete_after <= %s
                    LIMIT %s
                    """,
                ),
                (now_val, limit),
            )
            docs = [_row_to_dict(r) for r in cur.fetchall()]
            for d in docs:
                cur.execute(
                    _q(
                        eng,
                        "SELECT storage_key FROM exports WHERE document_id = %s AND storage_key IS NOT NULL",
                    ),
                    (d["id"],),
                )
                d["export_storage_keys"] = [
                    str(_row_to_dict(er)["storage_key"]) for er in cur.fetchall()
                ]
            return docs

    def mark_document_deleted_if_needed(self, document_id: str) -> None:
        now = utc_now()
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            now_val = now if eng == "postgresql" else iso_utc(now)
            cur.execute(
                _q(
                    eng,
                    "UPDATE documents SET deleted_at = COALESCE(deleted_at, %s) WHERE id = %s",
                ),
                (now_val, document_id),
            )

    def hard_delete_document(self, document_id: str) -> bool:
        """Called ONLY after all storage files have been successfully removed."""
        with self.db.connection(write=True) as (eng, conn):
            cur = conn.cursor()
            cur.execute(
                _q(eng, "DELETE FROM documents WHERE id = %s"),
                (document_id,),
            )
            return cur.rowcount == 1

    # ------------------------------------------------------------------
    # Normalization helpers
    # ------------------------------------------------------------------

    def _normalize_document(
        self, d: Dict[str, Any], include_internal: bool = False
    ) -> Dict[str, Any]:
        out = {
            "id": str(d["id"]),
            "original_filename": d["original_filename"],
            "file_size_bytes": int(d["file_size_bytes"]),
            "page_count": int(d["page_count"]) if d.get("page_count") is not None else None,
            "processing_status": d["processing_status"],
            "error_code": d.get("error_code"),
            "language_code": d.get("language_code"),
            "language": d.get("language"),
            "language_confidence": _as_float(d.get("language_confidence")),
            "language_source": d.get("language_source"),
            "language_needs_review": _as_bool(d.get("language_needs_review")),
            "pending_issues_count": int(d.get("pending_issues_count") or 0),
            "total_issues_count": int(d.get("total_issues_count") or 0),
            "needs_review_pages_count": int(d.get("needs_review_pages_count") or 0),
            "created_at": iso_utc(d.get("created_at")) or "",
            "updated_at": iso_utc(d.get("updated_at")) or "",
        }
        if "mime_type" in d:
            out["mime_type"] = d["mime_type"]
        if "sha256" in d:
            out["sha256"] = d["sha256"]
        if "delete_after" in d:
            out["delete_after"] = iso_utc(d.get("delete_after")) or ""
        if include_internal:
            out["storage_key"] = d.get("storage_key")
            out["owner_ref"] = d.get("owner_ref")
        return out

    def _normalize_page(self, p: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": str(p["id"]),
            "document_id": str(p["document_id"]),
            "page_number": int(p["page_number"]),
            "extracted_text": p.get("extracted_text") or "",
            "reviewed_text": p.get("reviewed_text"),
            "extraction_method": p.get("extraction_method"),
            "ocr_confidence": _as_float(p.get("ocr_confidence")),
            "needs_review": _as_bool(p.get("needs_review")),
            "width_pt": _as_float(p.get("width_pt")),
            "height_pt": _as_float(p.get("height_pt")),
            "rotation": int(p.get("rotation") or 0),
            "processing_status": p["processing_status"],
        }

    def _normalize_suggestion(self, s: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": str(s["id"]),
            "document_id": str(s["document_id"]),
            "page_id": str(s["page_id"]),
            "page_number": int(s.get("page_number") or 1),
            "issue_type": s["issue_type"],
            "original_text": s["original_text"],
            "proposed_correction": s["proposed_correction"],
            "final_text": s.get("final_text"),
            "explanation": s.get("explanation"),
            "confidence": _as_float(s.get("confidence")),
            "language_code": s["language_code"],
            "start_offset": int(s["start_offset"]),
            "end_offset": int(s["end_offset"]),
            "bounding_boxes": _parse_json(s.get("bounding_boxes")),
            "decision": s["decision"],
            "reviewed_at": iso_utc(s.get("reviewed_at")),
        }

    def _normalize_export(
        self, e: Dict[str, Any], include_storage_key: bool = False
    ) -> Dict[str, Any]:
        out = {
            "id": str(e["id"]),
            "document_id": str(e["document_id"]),
            "format": e["format"],
            "status": e["status"],
            "error_code": e.get("error_code"),
            "created_at": iso_utc(e.get("created_at")) or "",
        }
        if include_storage_key:
            out["storage_key"] = e.get("storage_key")
        return out
