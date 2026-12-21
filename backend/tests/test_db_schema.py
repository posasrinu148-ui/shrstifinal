"""Database schema contract tests matching ClearDoc DB design PDF."""

from __future__ import annotations

from pathlib import Path

MIGRATION_PATH = Path(__file__).resolve().parents[1] / "migrations" / "001_initial.sql"


def test_migration_contains_all_required_tables_constraints_and_indexes() -> None:
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    for table in [
        "CREATE TABLE languages",
        "CREATE TABLE documents",
        "CREATE TABLE document_pages",
        "CREATE TABLE proofreading_suggestions",
        "CREATE TABLE review_events",
        "CREATE TABLE exports",
    ]:
        assert table in sql, f"Missing {table}"

    # Verify required seeds
    for seed in ["'te', 'Telugu'", "'bn', 'Bengali'", "'hi', 'Hindi'", "'as', 'Assamese'"]:
        assert seed in sql, f"Missing language seed {seed}"

    # Verify key constraints
    assert "gen_random_uuid()" in sql
    assert "mime_type = 'application/pdf'" in sql
    assert "sha256 ~ '^[0-9a-f]{64}$'" in sql
    assert "UNIQUE (owner_ref, idempotency_key)" in sql
    assert "CHECK (storage_key IS NOT NULL OR deleted_at IS NOT NULL)" in sql
    assert "UNIQUE (id, document_id)" in sql
    assert "FOREIGN KEY (page_id, document_id)" in sql
    assert "REFERENCES document_pages (id, document_id) ON DELETE CASCADE" in sql
    assert "UNIQUE (document_id, dedupe_key)" in sql
    assert "request_id    uuid NOT NULL UNIQUE" in sql
    assert "touch_updated_at()" in sql

    # Verify review_events is append-only (no updated_at column inside review_events block)
    re_start = sql.index("CREATE TABLE review_events")
    re_end = sql.index("CREATE INDEX idx_events_suggestion")
    re_block = sql[re_start:re_end]
    assert "updated_at" not in re_block

    # Verify indexes
    for idx in [
        "idx_documents_owner",
        "idx_documents_expiry",
        "idx_suggestions_page",
        "idx_suggestions_pending",
        "idx_events_suggestion",
        "idx_exports_document",
    ]:
        assert idx in sql, f"Missing index {idx}"
