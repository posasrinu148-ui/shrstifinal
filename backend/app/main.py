"""ClearDoc FastAPI Application.

Implements all endpoints mapped in ClearDoc Database Design Section 9 & 10:
- GET    /health
- GET    /capabilities
- GET    /session
- POST   /session/guest
- POST   /session/logout
- POST   /documents                 (Idempotency-Key header, PDF validation, private storage)
- GET    /documents
- GET    /documents/{id}
- DELETE /documents/{id}            (soft-delete + immediate safe cleanup)
- GET    /documents/{id}/file       (private authenticated PDF stream for PDF.js preview)
- POST   /documents/{id}/process    (atomic claim + re-process)
- POST   /documents/{id}/language   (manual language confirm/override)
- GET    /documents/{id}/pages/{page_number}
- PATCH  /suggestions/{id}          (transactional decision + idempotency + overlap 409)
- POST   /documents/{id}/exports    (idempotency-key, rebuild reviewed_text end->start)
- GET    /documents/{id}/exports    (short-lived signed download links, never storage_key)
- GET    /exports/{export_id}/download?token=...
- POST   /documents/{id}/pages/{page_number}/speak
- POST   /admin/cleanup
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import (
    BackgroundTasks,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from app.config import SUPPORTED_LANGUAGES, Settings, load_settings
from app.db import Database
from app.repository import ClearDocRepository, ConflictError, NotFoundError
from app.schemas import (
    DocumentDetail,
    DocumentSummary,
    ExportCreateRequest,
    ExportItem,
    GuestSessionRequest,
    LanguageUpdateRequest,
    PageDetailResponse,
    SessionResponse,
    SpeakRequest,
    SuggestionDecisionRequest,
    SuggestionDecisionResponse,
)
from app.security import (
    create_download_token,
    create_session_token,
    generate_owner_ref,
    verify_download_token,
    verify_session_token,
)
from app.services.cleanup import cleanup_deleted_and_expired
from app.services.exporter import (
    export_reviewed_pdf,
    export_reviewed_txt,
    find_indic_font,
    rebuild_reviewed_text,
)
from app.services.language_id import probe_lid
from app.services.ocr import probe_tesseract
from app.services.pipeline import process_document, rerun_checks_for_confirmed_language
from app.services.proofreading import probe_proofreading_capabilities
from app.services.tts import probe_tts_capabilities, synthesize_speech
from app.storage import LocalPrivateStorage

logger = logging.getLogger("cleardoc.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_SAFE_FILENAME_RE = re.compile(r"[^\w.\- ()\u0900-\u0DFF]+")


def _sanitize_filename(name: Optional[str]) -> str:
    if not name:
        return "document.pdf"
    base = name.replace("\\", "/").split("/")[-1].strip()
    base = _SAFE_FILENAME_RE.sub("_", base)
    if not base.lower().endswith(".pdf"):
        base += ".pdf"
    return base[:255] or "document.pdf"


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    settings = custom_settings or load_settings()
    db = Database(settings)
    storage = LocalPrivateStorage(settings.storage_dir)
    repo = ClearDocRepository(db)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        db.init_schema()
        try:
            reset_cnt = repo.reset_stale_processing(settings.processing_stale_minutes)
            if reset_cnt:
                logger.info("Reset %d stale 'processing' document(s).", reset_cnt)
        except Exception as exc:
            logger.warning("Could not reset stale documents at startup: %s", exc)
        yield

    app = FastAPI(
        title="ClearDoc API",
        version="0.1.0",
        description="Multilingual government PDF proofreading MVP (Telugu, Bengali, Hindi, Assamese).",
        lifespan=lifespan,
    )

    # Ensure schema is initialized even in serverless runtimes that skip ASGI lifespan
    import os
    _is_serverless = bool(os.getenv("VERCEL"))
    try:
        db.init_schema()
    except Exception as exc:
        logger.warning("Eager schema init deferred: %s", exc)

    # Expose internals cleanly on app.state for tests
    app.state.settings = settings
    app.state.db = db
    app.state.storage = storage
    app.state.repo = repo

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-Admin-Token"],
        expose_headers=["Content-Disposition"],
    )

    # ------------------------------------------------------------------
    # Session helpers — owner_ref is ALWAYS server-issued
    # ------------------------------------------------------------------

    def _read_session(request: Request) -> Optional[Dict[str, str]]:
        token = request.cookies.get(settings.session_cookie_name)
        if not token:
            return None
        return verify_session_token(token, settings.session_secret)

    def _set_session_cookie(
        response: Response, owner_ref: str, display_name: str, auth_mode: str = "guest"
    ) -> None:
        token = create_session_token(
            owner_ref=owner_ref,
            secret=settings.session_secret,
            display_name=display_name,
            auth_mode=auth_mode,
        )
        response.set_cookie(
            key=settings.session_cookie_name,
            value=token,
            httponly=True,
            secure=settings.session_cookie_secure,
            samesite="lax",
            path="/",
            max_age=60 * 60 * 24 * 7,
        )

    def _require_owner(request: Request) -> str:
        sess = _read_session(request)
        if not sess:
            raise HTTPException(
                status_code=401,
                detail="No active session. Start a guest session via POST /session/guest.",
            )
        return sess["owner_ref"]

    def _owner_hint(owner_ref: str) -> str:
        return owner_ref[:10] + "…" if len(owner_ref) > 10 else owner_ref

    # ------------------------------------------------------------------
    # Health & Capabilities
    # ------------------------------------------------------------------

    @app.get("/")
    def root() -> Dict[str, Any]:
        return {
            "service": "ClearDoc API",
            "status": "ok",
            "docs": "/docs",
            "health": "/health",
            "capabilities": "/capabilities",
        }

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {
            "status": "ok" if db.ping() else "degraded",
            "database_engine": db.engine,
            "database_warning": (
                None
                if db.engine == "postgresql"
                else "Using dev-only SQLite fallback. Configure PostgreSQL 13+ DATABASE_URL for production."
            ),
            "storage_backend": settings.storage_backend,
            "auth_configured": settings.auth_configured,
            "external_services_allowed": settings.allow_external_services,
        }

    @app.get("/capabilities")
    def capabilities() -> Dict[str, Any]:
        tess = probe_tesseract(settings)
        lid = probe_lid(settings)
        proof = probe_proofreading_capabilities(settings)
        tts = probe_tts_capabilities(settings)
        pymupdf_ok = False
        try:
            import fitz  # noqa: F401
            pymupdf_ok = True
        except Exception:
            pymupdf_ok = False

        fonts = {
            code: (find_indic_font(settings, code).name if find_indic_font(settings, code) else None)
            for code in SUPPORTED_LANGUAGES
        }

        languages_report: Dict[str, Dict[str, Any]] = {}
        for code, name in SUPPORTED_LANGUAGES.items():
            languages_report[code] = {
                "code": code,
                "name": name,
                "embedded_text_extraction": {
                    "status": "available" if pymupdf_ok else "unavailable",
                    "provider": "PyMuPDF" if pymupdf_ok else None,
                },
                "ocr": {
                    "status": "available" if tess.supported_indic_langs.get(code) else "unavailable",
                    "provider": "tesseract" if tess.available else None,
                    "reason": (
                        f"Tesseract language pack installed."
                        if tess.supported_indic_langs.get(code)
                        else (
                            f"Tesseract installed but '{code}' traineddata is missing."
                            if tess.available
                            else tess.reason
                        )
                    ),
                },
                "language_id": {
                    "status": "available" if lid.active_backend == "indiclid" else "fallback",
                    "provider": lid.active_backend,
                    "note": lid.note,
                },
                "spelling": proof[code]["spelling"],
                "grammar": proof[code]["grammar"],
                "terminology": proof[code]["terminology"],
                "formatting_and_punctuation_hygiene": proof[code]["formatting_and_punctuation_hygiene"],
                "read_aloud_server": tts["languages"][code],
                "pdf_export_font": {
                    "status": "available" if fonts[code] else "missing",
                    "font_file": fonts[code],
                },
            }

        return {
            "database_engine": db.engine,
            "pymupdf_available": pymupdf_ok,
            "tesseract": {
                "available": tess.available,
                "version": tess.version,
                "installed_langs": tess.installed_langs,
                "reason": tess.reason,
            },
            "language_id": {
                "active_backend": lid.active_backend,
                "indiclid_available": lid.indiclid_available,
                "langdetect_available": lid.langdetect_available,
                "confidence_threshold": settings.language_confidence_threshold,
                "note": lid.note,
            },
            "tts": {
                "provider": tts["provider"],
                "configured": tts["configured"],
                "browser_fallback_note": tts["browser_fallback_note"],
            },
            "auth": {
                "configured": settings.auth_configured,
                "mode": "oauth" if settings.auth_configured else "guest_only",
                "google_drive_configured": bool(settings.google_drive_api_key),
                "note": (
                    "Authentication is not configured in this MVP; continuing as a guest creates "
                    "a private server-issued session cookie."
                    if not settings.auth_configured
                    else "External auth configured."
                ),
            },
            "privacy": {
                "external_services_allowed": settings.allow_external_services,
                "retention_days": settings.retention_days,
                "note": "Uploaded PDFs are kept in private local storage and never sent to external APIs unless explicitly configured.",
            },
            "languages": languages_report,
        }

    # ------------------------------------------------------------------
    # Session
    # ------------------------------------------------------------------

    @app.get("/session", response_model=SessionResponse)
    def get_session(request: Request) -> SessionResponse:
        sess = _read_session(request)
        if not sess:
            return SessionResponse(
                authenticated=False,
                auth_mode="none",
                auth_configured=settings.auth_configured,
                display_name="Guest",
                owner_hint="",
            )
        return SessionResponse(
            authenticated=True,
            auth_mode=sess["auth_mode"],
            auth_configured=settings.auth_configured,
            display_name=sess["display_name"],
            owner_hint=_owner_hint(sess["owner_ref"]),
        )

    @app.post("/session/guest", response_model=SessionResponse)
    def start_guest_session(
        payload: GuestSessionRequest, request: Request, response: Response
    ) -> SessionResponse:
        existing = _read_session(request)
        owner_ref = existing["owner_ref"] if existing else generate_owner_ref()
        display_name = (payload.display_name or "").strip() or "Guest Reviewer"
        _set_session_cookie(response, owner_ref, display_name, auth_mode="guest")
        return SessionResponse(
            authenticated=True,
            auth_mode="guest",
            auth_configured=settings.auth_configured,
            display_name=display_name,
            owner_hint=_owner_hint(owner_ref),
        )

    @app.post("/session/logout")
    def logout(response: Response) -> Dict[str, str]:
        response.delete_cookie(key=settings.session_cookie_name, path="/")
        return {"status": "signed_out"}

    # ------------------------------------------------------------------
    # Documents
    # ------------------------------------------------------------------

    @app.post("/documents", response_model=DocumentDetail, status_code=201)
    async def upload_document(
        request: Request,
        background_tasks: BackgroundTasks,
        file: UploadFile = File(...),
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
        sync: bool = Query(default=False, description="Process synchronously (useful for tests/CLI)."),
    ) -> DocumentDetail:
        owner_ref = _require_owner(request)
        idem = (idempotency_key or "").strip()
        if not idem:
            raise HTTPException(
                status_code=400,
                detail="Idempotency-Key header is required.",
            )
        if len(idem) > 128:
            raise HTTPException(status_code=400, detail="Idempotency-Key must be <= 128 characters.")

        filename = _sanitize_filename(file.filename)
        if file.filename and not file.filename.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=415,
                detail="Only PDF files are supported in the ClearDoc MVP.",
            )

        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum size of {settings.max_upload_bytes} bytes.",
            )
        # Validate PDF magic header
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise HTTPException(
                status_code=415,
                detail="Invalid PDF file (missing %PDF- signature).",
            )

        sha256_hex = hashlib.sha256(data).hexdigest()
        document_id = str(uuid.uuid4())
        storage_key = f"private/{document_id}/source.pdf"

        storage.put_bytes(storage_key, data)
        try:
            row, created_new = repo.create_document_idempotent(
                document_id=document_id,
                owner_ref=owner_ref,
                idempotency_key=idem,
                original_filename=filename,
                storage_key=storage_key,
                file_size_bytes=len(data),
                sha256=sha256_hex,
                retention_days=settings.retention_days,
            )
        except Exception:
            storage.delete(storage_key)
            raise

        if not created_new:
            # Remove the redundant newly uploaded copy per Section 9
            storage.delete(storage_key)
            target_id = row["id"]
        else:
            target_id = document_id
            if sync or _is_serverless:
                process_document(
                    document_id=target_id,
                    repo=repo,
                    storage=storage,
                    settings=settings,
                    force_claim=True,
                )
            else:
                background_tasks.add_task(
                    process_document,
                    document_id=target_id,
                    repo=repo,
                    storage=storage,
                    settings=settings,
                    force_claim=True,
                )

        detail = repo.get_document_detail(target_id, owner_ref)
        if detail is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        return _attach_check_notes(detail, settings)

    @app.get("/documents", response_model=List[DocumentSummary])
    def list_documents(request: Request) -> List[DocumentSummary]:
        owner_ref = _require_owner(request)
        return [DocumentSummary(**d) for d in repo.list_documents(owner_ref)]

    @app.get("/documents/{document_id}", response_model=DocumentDetail)
    def get_document(document_id: str, request: Request) -> DocumentDetail:
        owner_ref = _require_owner(request)
        detail = repo.get_document_detail(document_id, owner_ref)
        if detail is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        return _attach_check_notes(detail, settings)

    @app.post("/documents/{document_id}/process", response_model=DocumentDetail)
    def trigger_reprocess(
        document_id: str,
        request: Request,
        background_tasks: BackgroundTasks,
        sync: bool = Query(default=False),
    ) -> DocumentDetail:
        owner_ref = _require_owner(request)
        detail = repo.get_document_detail(document_id, owner_ref)
        if detail is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        if sync or _is_serverless:
            process_document(
                document_id=document_id,
                repo=repo,
                storage=storage,
                settings=settings,
                force_claim=True,
            )
        else:
            background_tasks.add_task(
                process_document,
                document_id=document_id,
                repo=repo,
                storage=storage,
                settings=settings,
                force_claim=True,
            )
        updated = repo.get_document_detail(document_id, owner_ref)
        if updated is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        return _attach_check_notes(updated, settings)

    @app.post("/documents/{document_id}/language", response_model=DocumentDetail)
    def update_document_language(
        document_id: str, payload: LanguageUpdateRequest, request: Request
    ) -> DocumentDetail:
        owner_ref = _require_owner(request)
        try:
            repo.set_manual_language(document_id, owner_ref, payload.language_code)
        except NotFoundError:
            raise HTTPException(status_code=404, detail="Document not found.")

        if payload.rerun_checks:
            rerun_checks_for_confirmed_language(
                document_id=document_id,
                owner_ref=owner_ref,
                language_code=payload.language_code,
                repo=repo,
                storage=storage,
                settings=settings,
            )

        detail = repo.get_document_detail(document_id, owner_ref)
        if detail is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        return _attach_check_notes(detail, settings)

    @app.get("/documents/{document_id}/file")
    def get_document_pdf(document_id: str, request: Request) -> FileResponse:
        owner_ref = _require_owner(request)
        key = repo.get_document_storage_key(document_id, owner_ref)
        if not key:
            raise HTTPException(status_code=404, detail="Document not found.")
        try:
            path = storage.get_path(key)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Stored PDF file not found.")
        return FileResponse(
            path=str(path),
            media_type="application/pdf",
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.delete("/documents/{document_id}")
    def delete_document(document_id: str, request: Request) -> Dict[str, Any]:
        owner_ref = _require_owner(request)
        ok = repo.soft_delete_document(document_id, owner_ref)
        if not ok:
            raise HTTPException(status_code=404, detail="Document not found.")
        # Run safe cleanup immediately so private files & cascaded rows are removed
        cleanup_stats = cleanup_deleted_and_expired(repo, storage, limit=10)
        return {"status": "deleted", "cleanup": cleanup_stats}

    # ------------------------------------------------------------------
    # Pages & Suggestions
    # ------------------------------------------------------------------

    @app.get("/documents/{document_id}/pages/{page_number}", response_model=PageDetailResponse)
    def get_page(document_id: str, page_number: int, request: Request) -> PageDetailResponse:
        owner_ref = _require_owner(request)
        if page_number < 1:
            raise HTTPException(status_code=400, detail="page_number must be >= 1.")
        page = repo.get_page_with_suggestions(document_id, owner_ref, page_number)
        if page is None:
            raise HTTPException(status_code=404, detail="Page not found.")
        return PageDetailResponse(**page)

    @app.patch("/suggestions/{suggestion_id}", response_model=SuggestionDecisionResponse)
    def decide_suggestion(
        suggestion_id: str, payload: SuggestionDecisionRequest, request: Request
    ) -> SuggestionDecisionResponse:
        owner_ref = _require_owner(request)
        try:
            suggestion, replayed, event_id = repo.record_suggestion_decision(
                suggestion_id=suggestion_id,
                owner_ref=owner_ref,
                action=payload.action,
                new_text=payload.new_text,
                request_id=str(payload.request_id),
            )
        except NotFoundError:
            raise HTTPException(status_code=404, detail="Suggestion not found.")
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

        return SuggestionDecisionResponse(
            suggestion=suggestion,
            idempotent_replay=replayed,
            event_id=event_id,
        )

    # ------------------------------------------------------------------
    # Exports
    # ------------------------------------------------------------------

    @app.post("/documents/{document_id}/exports", response_model=ExportItem, status_code=201)
    def create_export(
        document_id: str,
        payload: ExportCreateRequest,
        request: Request,
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    ) -> ExportItem:
        owner_ref = _require_owner(request)
        idem = (idempotency_key or "").strip()
        if not idem:
            raise HTTPException(status_code=400, detail="Idempotency-Key header is required.")

        detail = repo.get_document_detail(document_id, owner_ref)
        if detail is None:
            raise HTTPException(status_code=404, detail="Document not found.")

        try:
            exp, created_new = repo.create_export_idempotent(
                document_id=document_id,
                owner_ref=owner_ref,
                idempotency_key=idem,
                export_format=payload.format,
            )
        except NotFoundError:
            raise HTTPException(status_code=404, detail="Document not found.")

        if created_new or exp["status"] in ("queued", "failed"):
            repo.update_export_status(exp["id"], status="processing")
            try:
                pages = repo.get_pages_and_approved_suggestions(document_id, owner_ref)
                if pages is None:
                    raise NotFoundError("Document not found")

                rebuilt_pages = []
                for p in pages:
                    reviewed = rebuild_reviewed_text(
                        p["extracted_text"], p.get("approved_suggestions", [])
                    )
                    repo.save_reviewed_text(str(p["id"]), reviewed)
                    rebuilt_pages.append((int(p["page_number"]), reviewed))

                if payload.format == "txt":
                    artifact = export_reviewed_txt(
                        filename=detail["original_filename"],
                        language_name=detail.get("language"),
                        pages_with_text=rebuilt_pages,
                    )
                    ext = "txt"
                else:
                    artifact = export_reviewed_pdf(
                        filename=detail["original_filename"],
                        language_code=detail.get("language_code"),
                        language_name=detail.get("language"),
                        pages_with_text=rebuilt_pages,
                        settings=settings,
                    )
                    ext = "pdf"

                storage_key = f"private/{document_id}/exports/{exp['id']}.{ext}"
                storage.put_bytes(storage_key, artifact)
                repo.update_export_status(
                    exp["id"], status="ready", storage_key=storage_key, error_code=None
                )
                exp["status"] = "ready"
            except Exception as exc:
                logger.error("Export failed for doc=%s export=%s: %s", document_id, exp["id"], exc)
                repo.update_export_status(
                    exp["id"], status="failed", storage_key=None, error_code="EXPORT_GENERATION_FAILED"
                )
                exp["status"] = "failed"
                exp["error_code"] = "EXPORT_GENERATION_FAILED"

        return _format_export_item(exp, owner_ref, settings)

    @app.get("/documents/{document_id}/exports", response_model=List[ExportItem])
    def list_exports(document_id: str, request: Request) -> List[ExportItem]:
        owner_ref = _require_owner(request)
        items = repo.list_exports(document_id, owner_ref)
        if items is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        return [_format_export_item(item, owner_ref, settings) for item in items]

    @app.get("/exports/{export_id}/download")
    def download_export(
        export_id: str,
        token: str = Query(...),
    ) -> FileResponse:
        owner_ref = verify_download_token(
            token, expected_export_id=export_id, secret=settings.download_token_secret
        )
        if not owner_ref:
            raise HTTPException(status_code=403, detail="Invalid or expired download link.")
        row = repo.get_export_for_download(export_id, owner_ref)
        if not row or row.get("status") != "ready" or not row.get("storage_key"):
            raise HTTPException(status_code=404, detail="Export file not available.")
        try:
            path = storage.get_path(str(row["storage_key"]))
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Export file missing from storage.")

        fmt = str(row["format"])
        media_type = "application/pdf" if fmt == "pdf" else "text/plain; charset=utf-8"
        base = str(row["original_filename"]).rsplit(".", 1)[0]
        download_name = f"{base}_reviewed.{fmt}"
        encoded_name = quote(download_name)
        return FileResponse(
            path=str(path),
            media_type=media_type,
            headers={
                "Content-Disposition": f"attachment; filename=\"reviewed.{fmt}\"; filename*=UTF-8''{encoded_name}",
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    # ------------------------------------------------------------------
    # Read-Aloud (On-Demand TTS)
    # ------------------------------------------------------------------

    @app.post("/documents/{document_id}/pages/{page_number}/speak")
    def speak_page(
        document_id: str,
        page_number: int,
        payload: SpeakRequest,
        request: Request,
    ) -> StreamingResponse:
        owner_ref = _require_owner(request)
        doc = repo.get_document_detail(document_id, owner_ref)
        if doc is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        page = repo.get_page_with_suggestions(document_id, owner_ref, page_number)
        if page is None:
            raise HTTPException(status_code=404, detail="Page not found.")

        lang = payload.language_code or doc.get("language_code")
        if not lang or lang not in SUPPORTED_LANGUAGES:
            raise HTTPException(
                status_code=400,
                detail="Confirm document language before using read-aloud.",
            )
        text = (payload.text or page.get("reviewed_text") or page.get("extracted_text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="No text available on this page to read aloud.")

        result = synthesize_speech(text, lang, settings)
        if result is None:
            raise HTTPException(
                status_code=501,
                detail=(
                    f"No server-side speech provider is configured or supports "
                    f"{SUPPORTED_LANGUAGES[lang]} ({lang}). "
                    f"The UI can fall back to local browser Web Speech voices if installed."
                ),
            )
        return StreamingResponse(
            iter([result.audio_bytes]),
            media_type=result.media_type,
            headers={"Cache-Control": "private, no-store"},
        )

    # ------------------------------------------------------------------
    # Cleanup job endpoint
    # ------------------------------------------------------------------

    @app.post("/admin/cleanup")
    def run_cleanup(
        request: Request,
        x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token"),
    ) -> Dict[str, int]:
        if settings.admin_cleanup_token:
            if not x_admin_token or x_admin_token != settings.admin_cleanup_token:
                raise HTTPException(status_code=403, detail="Invalid admin cleanup token.")
        else:
            client_host = request.client.host if request.client else ""
            if client_host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
                raise HTTPException(
                    status_code=403,
                    detail="Set ADMIN_CLEANUP_TOKEN to call /admin/cleanup remotely.",
                )
        return cleanup_deleted_and_expired(repo, storage)

    return app


def _format_export_item(
    exp: Dict[str, Any], owner_ref: str, settings: Settings
) -> ExportItem:
    download_url = None
    expires_at = None
    if exp.get("status") == "ready":
        token, expires_at = create_download_token(
            export_id=str(exp["id"]),
            owner_ref=owner_ref,
            secret=settings.download_token_secret,
            ttl_seconds=settings.download_token_ttl_seconds,
        )
        download_url = f"/exports/{exp['id']}/download?token={token}"
    # Never expose raw storage_key to client
    return ExportItem(
        id=str(exp["id"]),
        document_id=str(exp["document_id"]),
        format=exp["format"],
        status=exp["status"],
        error_code=exp.get("error_code"),
        download_url=download_url,
        expires_at=expires_at,
        created_at=exp["created_at"],
    )


def _attach_check_notes(detail: Dict[str, Any], settings: Settings) -> DocumentDetail:
    notes: List[str] = []
    lang = detail.get("language_code")
    if detail.get("language_needs_review"):
        if not lang:
            notes.append(
                "Language could not be confidently determined. Confirm Telugu, Bengali, Hindi, or Assamese before proofreading checks run."
            )
        else:
            notes.append(
                f"Predicted language ({detail.get('language') or lang}) has low confidence or shared script ambiguity — please confirm."
            )
    if detail.get("needs_review_pages_count", 0) > 0:
        notes.append(
            f"{detail['needs_review_pages_count']} page(s) require manual review (low-confidence OCR or missing Tesseract OCR pack)."
        )
    if lang and lang in SUPPORTED_LANGUAGES:
        proof = probe_proofreading_capabilities(settings).get(lang, {})
        if proof.get("spelling", {}).get("status") != "available":
            notes.append(
                f"Language-specific spelling checker unavailable for {SUPPORTED_LANGUAGES[lang]} ({lang})."
            )
        if proof.get("grammar", {}).get("status") != "available":
            notes.append(
                f"Language-specific grammar checker unavailable for {SUPPORTED_LANGUAGES[lang]} ({lang})."
            )
        if settings.enable_deterministic_hygiene_checks:
            notes.append(
                "Deterministic formatting & punctuation hygiene checks are active."
            )
    detail["check_notes"] = notes
    return DocumentDetail(**detail)


app = create_app()
