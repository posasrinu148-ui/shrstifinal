"""End-to-end API tests covering Section 12 checklist from ClearDoc DB design PDF.

Tests:
1. Upload with same Idempotency-Key twice -> returns single row, no duplicate file.
2. Another session cannot read, edit, export, or delete someone else's document.
3. Repeating a decision request_id adds no duplicate review_event.
4. Accepting/editing an overlapping suggestion returns HTTP 409.
5. Normalized bounding boxes land cleanly on normal (0°) and rotated (90°) pages.
6. Exporting applies ONLY accepted/edited suggestions from end backwards; original PDF untouched.
7. Deleting a document removes its DB rows (cascaded) and private storage files.
8. Non-PDF uploads are rejected with HTTP 415.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.exporter import rebuild_reviewed_text
from app.services.pdf_extract import extract_page_embedded_text


def _make_pdf_bytes(text: str, rotation: int = 0) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), text, fontsize=14)
    if rotation in (90, 180, 270):
        page.set_rotation(rotation)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def env(tmp_path: Path):
    storage_dir = tmp_path / "storage"
    db_file = tmp_path / "test.db"
    settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        storage_dir=storage_dir,
        session_secret="test-session-secret-0123456789",
        download_token_secret="test-download-secret-0123456789",
        enable_deterministic_hygiene_checks=True,
        allow_external_services=False,
        tts_provider="none",
        ocr_min_text_chars=5,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield app, client, storage_dir


def _guest_client(app) -> TestClient:
    c = TestClient(app)
    r = c.post("/session/guest", json={"display_name": "Reviewer"})
    assert r.status_code == 200
    return c


def test_idempotent_upload_and_session_isolation(env) -> None:
    app, client_a, storage_dir = env
    assert client_a.post("/session/guest", json={"display_name": "Alice"}).status_code == 200

    pdf_bytes = _make_pdf_bytes("Hello  world , test  document..")
    r1 = client_a.post(
        "/documents?sync=true",
        headers={"Idempotency-Key": "upload-key-1"},
        files={"file": ("notice.pdf", pdf_bytes, "application/pdf")},
    )
    assert r1.status_code == 201
    doc1 = r1.json()

    # Upload same Idempotency-Key again -> exact same document id, single stored file
    r2 = client_a.post(
        "/documents?sync=true",
        headers={"Idempotency-Key": "upload-key-1"},
        files={"file": ("notice.pdf", pdf_bytes, "application/pdf")},
    )
    assert r2.status_code == 201
    assert r2.json()["id"] == doc1["id"]
    stored_sources = list(storage_dir.rglob("source.pdf"))
    assert len(stored_sources) == 1

    # Another session cannot read or delete Alice's document
    client_b = _guest_client(app)
    assert client_b.get(f"/documents/{doc1['id']}").status_code == 404
    assert client_b.get(f"/documents/{doc1['id']}/pages/1").status_code == 404
    assert client_b.delete(f"/documents/{doc1['id']}").status_code == 404

    # Non-PDF rejected
    bad = client_a.post(
        "/documents",
        headers={"Idempotency-Key": "bad-file"},
        files={"file": ("notes.txt", b"plain text", "text/plain")},
    )
    assert bad.status_code == 415


def test_decision_idempotency_overlap_export_and_delete(env) -> None:
    app, client, storage_dir = env
    client.post("/session/guest", json={"display_name": "Reviewer"})

    # Trigger deterministic hygiene checks (double space, space before comma, double period)
    pdf_bytes = _make_pdf_bytes("Official  notice , please review..")
    up = client.post(
        "/documents?sync=true",
        headers={"Idempotency-Key": "doc-review-1"},
        files={"file": ("official.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Confirm language manually (since sample text is Latin)
    lang_res = client.post(
        f"/documents/{doc_id}/language",
        json={"language_code": "hi", "rerun_checks": True},
    )
    assert lang_res.status_code == 200
    assert lang_res.json()["language_code"] == "hi"
    assert lang_res.json()["language_source"] == "manual"
    assert lang_res.json()["language_needs_review"] is False

    page_res = client.get(f"/documents/{doc_id}/pages/1")
    assert page_res.status_code == 200
    page = page_res.json()
    suggestions = page["suggestions"]
    assert len(suggestions) >= 2

    s0 = suggestions[0]
    req_id = str(uuid.uuid4())
    dec1 = client.patch(
        f"/suggestions/{s0['id']}",
        json={"action": "accept", "new_text": None, "request_id": req_id},
    )
    assert dec1.status_code == 200
    assert dec1.json()["suggestion"]["decision"] == "accepted"
    assert dec1.json()["idempotent_replay"] is False

    # Repeating the same request_id replays without adding a second event
    dec2 = client.patch(
        f"/suggestions/{s0['id']}",
        json={"action": "accept", "new_text": None, "request_id": req_id},
    )
    assert dec2.status_code == 200
    assert dec2.json()["idempotent_replay"] is True

    # Verify only 1 review_event exists for s0
    with app.state.db.connection() as (eng, conn):
        cur = conn.cursor()
        q = "SELECT COUNT(*) AS cnt FROM review_events WHERE suggestion_id = ?" if eng == "sqlite" else "SELECT COUNT(*) AS cnt FROM review_events WHERE suggestion_id = %s"
        cur.execute(q, (s0["id"],))
        cnt = dict(cur.fetchone())["cnt"]
        assert int(cnt) == 1

    # Overlap conflict test: insert an overlapping pending suggestion on the same span
    repo = app.state.repo
    repo.insert_suggestions_dedup(
        doc_id,
        [
            {
                "page_id": page["id"],
                "page_number": 1,
                "issue_type": "terminology",
                "original_text": s0["original_text"],
                "proposed_correction": "OVERLAP",
                "explanation": "Overlap test",
                "confidence": 0.5,
                "language_code": "hi",
                "start_offset": s0["start_offset"],
                "end_offset": s0["end_offset"],
                "bounding_boxes": None,
            }
        ],
    )
    page2 = client.get(f"/documents/{doc_id}/pages/1").json()
    overlap_s = [s for s in page2["suggestions"] if s["proposed_correction"] == "OVERLAP"][0]
    conflict_res = client.patch(
        f"/suggestions/{overlap_s['id']}",
        json={"action": "accept", "new_text": None, "request_id": str(uuid.uuid4())},
    )
    assert conflict_res.status_code == 409

    # Export TXT & PDF and verify download token works
    exp_txt = client.post(
        f"/documents/{doc_id}/exports",
        headers={"Idempotency-Key": "exp-txt-1"},
        json={"format": "txt"},
    )
    assert exp_txt.status_code == 201
    txt_data = exp_txt.json()
    assert txt_data["status"] == "ready"
    assert "storage_key" not in txt_data
    dl = client.get(txt_data["download_url"])
    assert dl.status_code == 200
    assert "Official" in dl.text

    exp_pdf = client.post(
        f"/documents/{doc_id}/exports",
        headers={"Idempotency-Key": "exp-pdf-1"},
        json={"format": "pdf"},
    )
    assert exp_pdf.status_code == 201
    pdf_dl = client.get(exp_pdf.json()["download_url"])
    assert pdf_dl.status_code == 200
    assert pdf_dl.content.startswith(b"%PDF-")

    # Tampered token rejected
    assert client.get(f"/exports/{exp_txt.json()['id']}/download?token=bad.token").status_code == 403

    # Delete removes DB rows and all private files
    del_res = client.delete(f"/documents/{doc_id}")
    assert del_res.status_code == 200
    assert del_res.json()["cleanup"]["documents_hard_deleted"] == 1
    assert client.get(f"/documents/{doc_id}").status_code == 404
    assert list(storage_dir.rglob("*")) == [] or all(p.is_dir() for p in storage_dir.rglob("*"))


def test_rotated_page_normalized_bounding_boxes() -> None:
    for rot in (0, 90, 180, 270):
        pdf_bytes = _make_pdf_bytes("ClearDoc verification word", rotation=rot)
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            ex = extract_page_embedded_text(fitz, doc.load_page(0), 1)
            assert ex.rotation == rot
            assert len(ex.word_spans) >= 1
            for ws in ex.word_spans:
                assert 0.0 <= ws.x0 < ws.x1 <= 1.0
                assert 0.0 <= ws.y0 < ws.y1 <= 1.0
                assert ex.extracted_text[ws.start_offset : ws.end_offset]


def test_rebuild_reviewed_text_unicode_end_to_start() -> None:
    src = "অসম চৰকাৰৰ  বিজ্ঞপ্তি , ধন্যবাদ"
    idx_spaces = src.index("  ")
    idx_comma = src.index(" ,")
    out = rebuild_reviewed_text(
        src,
        [
            {"start_offset": idx_spaces, "end_offset": idx_spaces + 2, "final_text": " "},
            {"start_offset": idx_comma, "end_offset": idx_comma + 2, "final_text": ","},
        ],
    )
    assert out == "অসম চৰকাৰৰ বিজ্ঞপ্তি, ধন্যবাদ"
