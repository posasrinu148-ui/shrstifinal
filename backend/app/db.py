"""Database connection and schema bootstrap.

Primary engine: PostgreSQL 13+ via psycopg v3, using migrations/001_initial.sql.
Dev-only fallback: SQLite (enabled ONLY when DATABASE_URL starts with sqlite://)
with mirrored table names, columns, CHECK constraints, foreign keys, composite FK,
unique constraints, and updated_at triggers so local development/tests work even
when PostgreSQL is not installed on the machine.
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Tuple

from app.config import BACKEND_DIR, Settings

logger = logging.getLogger("cleardoc.db")

MIGRATION_001_PATH = BACKEND_DIR / "migrations" / "001_initial.sql"

# SQLite mirror of migrations/001_initial.sql for explicit dev-only fallback.
SQLITE_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS languages (
    code TEXT PRIMARY KEY CHECK (length(code) <= 3),
    name TEXT NOT NULL UNIQUE CHECK (length(name) <= 40)
);

INSERT OR IGNORE INTO languages (code, name) VALUES
    ('te', 'Telugu'),
    ('bn', 'Bengali'),
    ('hi', 'Hindi'),
    ('as', 'Assamese');

CREATE TABLE IF NOT EXISTS documents (
    id                    TEXT PRIMARY KEY,
    owner_ref             TEXT NOT NULL CHECK (length(owner_ref) <= 128),
    idempotency_key       TEXT NOT NULL CHECK (length(idempotency_key) <= 128),
    original_filename     TEXT NOT NULL CHECK (length(original_filename) <= 255),
    storage_key           TEXT UNIQUE,
    mime_type             TEXT NOT NULL CHECK (mime_type = 'application/pdf'),
    file_size_bytes       INTEGER NOT NULL CHECK (file_size_bytes > 0),
    sha256                TEXT NOT NULL CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    page_count            INTEGER CHECK (page_count IS NULL OR page_count > 0),
    processing_status     TEXT NOT NULL DEFAULT 'uploaded'
                          CHECK (processing_status IN ('uploaded', 'processing', 'ready', 'partial', 'failed')),
    error_code            TEXT CHECK (error_code IS NULL OR length(error_code) <= 50),
    language_code         TEXT REFERENCES languages(code) ON DELETE RESTRICT,
    language_confidence   REAL CHECK (language_confidence IS NULL OR (language_confidence >= 0 AND language_confidence <= 1)),
    language_source       TEXT CHECK (language_source IS NULL OR language_source IN ('model', 'manual')),
    language_needs_review INTEGER NOT NULL DEFAULT 1 CHECK (language_needs_review IN (0, 1)),
    delete_after          TEXT NOT NULL,
    deleted_at            TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    UNIQUE (owner_ref, idempotency_key),
    CHECK (storage_key IS NOT NULL OR deleted_at IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_documents_owner
    ON documents (owner_ref, created_at DESC)
    WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_documents_expiry
    ON documents (delete_after);

CREATE TABLE IF NOT EXISTS document_pages (
    id                TEXT PRIMARY KEY,
    document_id       TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number       INTEGER NOT NULL CHECK (page_number >= 1),
    extracted_text    TEXT NOT NULL DEFAULT '',
    reviewed_text     TEXT,
    extraction_method TEXT CHECK (extraction_method IS NULL OR extraction_method IN ('embedded_text', 'ocr')),
    ocr_confidence    REAL CHECK (ocr_confidence IS NULL OR (ocr_confidence >= 0 AND ocr_confidence <= 1)),
    needs_review      INTEGER NOT NULL DEFAULT 0 CHECK (needs_review IN (0, 1)),
    width_pt          REAL CHECK (width_pt IS NULL OR width_pt > 0),
    height_pt         REAL CHECK (height_pt IS NULL OR height_pt > 0),
    rotation          INTEGER NOT NULL DEFAULT 0 CHECK (rotation IN (0, 90, 180, 270)),
    processing_status TEXT NOT NULL DEFAULT 'pending'
                      CHECK (processing_status IN ('pending', 'processing', 'ready', 'failed')),
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE (document_id, page_number),
    UNIQUE (id, document_id),
    CHECK (processing_status <> 'ready' OR extraction_method IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS proofreading_suggestions (
    id                  TEXT PRIMARY KEY,
    document_id         TEXT NOT NULL,
    page_id             TEXT NOT NULL,
    issue_type          TEXT NOT NULL CHECK (issue_type IN ('spelling', 'grammar', 'punctuation', 'terminology', 'formatting')),
    original_text       TEXT NOT NULL,
    proposed_correction TEXT NOT NULL,
    final_text          TEXT,
    explanation         TEXT,
    confidence          REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    language_code       TEXT NOT NULL REFERENCES languages(code) ON DELETE RESTRICT,
    start_offset        INTEGER NOT NULL CHECK (start_offset >= 0),
    end_offset          INTEGER NOT NULL,
    bounding_boxes      TEXT CHECK (bounding_boxes IS NULL OR (json_valid(bounding_boxes) AND json_type(bounding_boxes, '$.rects') = 'array')),
    decision            TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending', 'accepted', 'edited', 'dismissed')),
    dedupe_key          TEXT NOT NULL CHECK (length(dedupe_key) = 64),
    reviewed_at         TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    FOREIGN KEY (page_id, document_id) REFERENCES document_pages (id, document_id) ON DELETE CASCADE,
    UNIQUE (document_id, dedupe_key),
    CHECK (end_offset >= start_offset),
    CHECK (
        (decision IN ('pending', 'dismissed') AND final_text IS NULL) OR
        (decision = 'accepted' AND final_text IS NOT NULL AND final_text = proposed_correction) OR
        (decision = 'edited' AND final_text IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_suggestions_page
    ON proofreading_suggestions (page_id, start_offset);
CREATE INDEX IF NOT EXISTS idx_suggestions_pending
    ON proofreading_suggestions (document_id, issue_type)
    WHERE decision = 'pending';

CREATE TABLE IF NOT EXISTS review_events (
    id            TEXT PRIMARY KEY,
    suggestion_id TEXT NOT NULL REFERENCES proofreading_suggestions(id) ON DELETE CASCADE,
    request_id    TEXT NOT NULL UNIQUE,
    action        TEXT NOT NULL CHECK (action IN ('accept', 'edit', 'dismiss')),
    previous_text TEXT,
    new_text      TEXT,
    created_at    TEXT NOT NULL,
    CHECK ((action = 'edit' AND new_text IS NOT NULL) OR (action <> 'edit' AND new_text IS NULL))
);

CREATE INDEX IF NOT EXISTS idx_events_suggestion
    ON review_events (suggestion_id, created_at);

CREATE TABLE IF NOT EXISTS exports (
    id              TEXT PRIMARY KEY,
    document_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    idempotency_key TEXT NOT NULL CHECK (length(idempotency_key) <= 128),
    format          TEXT NOT NULL DEFAULT 'pdf' CHECK (format IN ('pdf', 'txt')),
    status          TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'processing', 'ready', 'failed')),
    storage_key     TEXT UNIQUE,
    error_code      TEXT CHECK (error_code IS NULL OR length(error_code) <= 50),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    UNIQUE (document_id, idempotency_key),
    CHECK (status <> 'ready' OR storage_key IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_exports_document
    ON exports (document_id, created_at DESC);

CREATE TRIGGER IF NOT EXISTS t_documents AFTER UPDATE ON documents
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE documents SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS t_pages AFTER UPDATE ON document_pages
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE document_pages SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS t_suggestions AFTER UPDATE ON proofreading_suggestions
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE proofreading_suggestions SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS t_exports AFTER UPDATE ON exports
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE exports SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = NEW.id;
END;
"""


def _sqlite_path_from_url(database_url: str) -> Path:
    # Supports sqlite:///relative/path.db, sqlite:////abs/path.db, or sqlite:///:memory:
    if database_url == "sqlite:///:memory:":
        return Path(":memory:")
    raw = database_url.removeprefix("sqlite:///")
    p = Path(raw)
    if not p.is_absolute():
        repo_root = Path(__file__).resolve().parents[2]
        p = (repo_root / p).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


class Database:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.database_url = settings.database_url
        if settings.is_postgres:
            self.engine = "postgresql"
            self._sqlite_path = None
        elif settings.is_sqlite:
            self.engine = "sqlite"
            self._sqlite_path = _sqlite_path_from_url(settings.database_url)
            logger.warning(
                "Using dev-only SQLite fallback (%s). Production requires PostgreSQL 13+.",
                self._sqlite_path.name,
            )
        else:
            raise ValueError(
                f"Unsupported DATABASE_URL scheme. Expected postgresql:// or sqlite://."
            )

    def init_schema(self) -> None:
        if self.engine == "postgresql":
            import psycopg

            with psycopg.connect(self.database_url, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT to_regclass('public.documents') IS NOT NULL"
                    )
                    exists = cur.fetchone()[0]
                    if not exists:
                        sql = MIGRATION_001_PATH.read_text(encoding="utf-8")
                        cur.execute(sql)
                        logger.info("Applied PostgreSQL migration 001_initial.sql")
                    else:
                        # Ensure seed languages exist
                        cur.execute(
                            """
                            INSERT INTO languages (code, name) VALUES
                                ('te', 'Telugu'), ('bn', 'Bengali'),
                                ('hi', 'Hindi'), ('as', 'Assamese')
                            ON CONFLICT (code) DO NOTHING
                            """
                        )
        else:
            with self._connect_sqlite() as conn:
                conn.executescript(SQLITE_SCHEMA_SQL)
                conn.commit()

    def _connect_sqlite(self) -> sqlite3.Connection:
        assert self._sqlite_path is not None
        conn = sqlite3.connect(
            str(self._sqlite_path),
            timeout=15.0,
            isolation_level=None,  # explicit BEGIN / COMMIT / ROLLBACK
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    @contextmanager
    def connection(self, write: bool = False) -> Iterator[Tuple[str, object]]:
        """Yields (engine, conn) inside a transaction. Commits on success, rolls back on error."""
        if self.engine == "postgresql":
            import psycopg
            from psycopg.rows import dict_row

            conn = psycopg.connect(
                self.database_url, row_factory=dict_row, autocommit=False
            )
            try:
                yield ("postgresql", conn)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            conn = self._connect_sqlite()
            try:
                conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield ("sqlite", conn)
                conn.execute("COMMIT")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    def ping(self) -> bool:
        try:
            with self.connection() as (eng, conn):
                cur = conn.cursor()
                cur.execute("SELECT 1")
                cur.fetchone()
            return True
        except Exception as exc:
            logger.error("Database ping failed: %s", exc)
            return False
