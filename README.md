# ClearDoc — Multilingual Government PDF Proofreading MVP

ClearDoc is a private-by-default proofreading workbench for government PDFs targeting **Telugu (`te`)**, **Bengali (`bn`)**, **Hindi (`hi`)**, and **Assamese (`as`)**.

Every automated suggestion is strictly opt-in: **nothing is applied unless a human reviewer explicitly accepts or edits it**, and original uploaded PDFs remain untouched.

---

## Key Screens & Architecture

- **Frontend (`frontend/`)**: React 18 + Vite + TypeScript + Tailwind CSS + PDF.js (`pdfjs-dist`).
  - Matches the attached Stitch design tokens, light/dark green editorial palette, typography (`Red Hat Display`, `Commissioner`, `Spline Sans Mono`, `Material Symbols Outlined`), and the extracted ClearDoc logo mark (`frontend/public/assets/cleardoc-logo.png`).
  - Includes Indic font fallbacks (`Noto Sans Telugu`, `Noto Sans Bengali`, `Noto Sans Devanagari`) so all four scripts render legibly.
  - Preserves all 7 screens from the design: **Landing**, **Login Modal**, **Login Page**, **Sign Up Page**, **Home (Recents + Upload PDF)**, **Analyzing / Loading Progress Screen**, and **Editing / Review Workspace** (Text View with exact Unicode code-point offsets + PDF Overlay View with normalized 0–1 bounding boxes, including rotated pages).
- **Backend (`backend/`)**: Python + FastAPI.
  - **PostgreSQL 13+** primary schema in [backend/migrations/001_initial.sql](backend/migrations/001_initial.sql) matching Section 5 of the database design document verbatim (`languages`, `documents`, `document_pages`, `proofreading_suggestions`, `review_events`, `exports`, triggers, constraints, composite FK, partial indexes).
  - **Private local file storage** (`backend/app/storage.py`): PDFs and exports are stored outside the database and outside any public static directory; the database holds only relative `storage_key` references.
  - **PyMuPDF** selectable-text extraction with `page.rotation_matrix` normalization (`backend/app/services/pdf_extract.py`).
  - **Tesseract OCR** wrapper (`backend/app/services/ocr.py`) for scanned/image-only pages, with `tel`, `ben`, `hin`, `asm` support probed dynamically at runtime. Confidence scores (0–100) are scaled to `0–1`; low confidence flags `document_pages.needs_review = true`.
  - **Language ID** (`backend/app/services/language_id.py`): tries AI4Bharat IndicLID → `langdetect` → transparent Unicode script-range fallback (detecting Assamese `ৰ`/`ৱ` vs Bengali `র` and always flagging uncertain or shared-script documents for human confirmation).
  - **Honest proofreading** (`backend/app/services/proofreading.py`): runs only real, verified tools — deterministic formatting/punctuation hygiene checks, optional self-hosted LanguageTool (only if `LANGUAGETOOL_URL` is configured and runtime `/v2/languages` confirms support), optional local Hunspell (`spylls`), and future JSON rules placed in `language_rules/<lang>/` (currently empty).
  - **Read-aloud** (`backend/app/services/tts.py`): on-demand only (no stored audio files). Supports optional `pyttsx3` or configured private HTTP TTS endpoint; client checks local browser Web Speech voices if server TTS is unavailable.
  - **Safe soft-delete & cleanup** (`backend/app/services/cleanup.py`): sets `deleted_at`, deletes private source and export files first, and only then hard-deletes the `documents` row (cascading to pages, suggestions, review events, and exports).

---

## Feature Status by Language

Exact honesty matrix reflecting what is implemented and verified vs. unavailable in a default environment without extra OS packs or commercial APIs:

| Feature | Telugu (`te`) | Bengali (`bn`) | Hindi (`hi`) | Assamese (`as`) | Notes |
| --- | --- | --- | --- | --- | --- |
| PDF selectable-text extraction (PyMuPDF) | Implemented | Implemented | Implemented | Implemented | Includes normalized rotated bounding boxes |
| Scanned-page OCR (Tesseract) | Wired; requires `tesseract` + `tel.traineddata` | Wired; requires `tesseract` + `ben.traineddata` | Wired; requires `tesseract` + `hin.traineddata` | Wired; requires `tesseract` + `asm.traineddata` | Unavailable if Tesseract binary or traineddata missing; page flagged `needs_review=true` |
| Language identification | Fallback active (IndicLID optional) | Fallback active (IndicLID optional) | Fallback active (IndicLID optional) | Fallback active (IndicLID optional) | Script fallback checks `ৰ`/`ৱ` vs `র`; shared script / Devanagari always prompts manual confirmation |
| Formatting & punctuation hygiene checks | Implemented | Implemented | Implemented | Implemented | Language-agnostic deterministic checks (extra spaces, space before `,`/`।`/`॥`, repeated punctuation, duplicate ZWNJ/ZWJ, stray BOM) |
| Language-specific spelling checker | Unavailable by default | Unavailable by default | Unavailable by default | Unavailable by default | Requires optional `spylls` + real `.dic`/`.aff` Hunspell files in `HUNSPELL_DICT_DIR` |
| Language-specific grammar checker | Unavailable by default | Unavailable by default | Unavailable by default | Unavailable by default | Standard LanguageTool does not ship verified `te`/`bn`/`hi`/`as` grammar rules; only enabled if a configured server reports support via `/v2/languages` |
| Official terminology/style rules | Empty placeholder | Empty placeholder | Empty placeholder | Empty placeholder | Add verified JSON rule files to `language_rules/<lang>/` |
| Server-side Read-Aloud (TTS) | Unavailable by default | Unavailable by default | Unavailable by default | Unavailable by default | Requires `TTS_PROVIDER=pyttsx3` with matching OS voices or a private `TTS_HTTP_URL` |
| Client-side Read-Aloud (Web Speech API) | Browser/OS-dependent | Browser/OS-dependent | Browser/OS-dependent | Browser/OS-dependent | Checks `speechSynthesis.getVoices()` dynamically; disabled with notice if no matching voice exists |
| Reviewed PDF & UTF-8 TXT Export | Implemented | Implemented | Implemented | Implemented | Applies accepted/edited suggestions end-to-start. PDF Indic glyph rendering requires TTF font on host (e.g., `Nirmala.ttf` on Windows or `NotoSans*.ttf` in `backend/fonts/`); TXT always preserves UTF-8 |

Check live runtime availability at any time via `GET /capabilities` or the **Live Language & Engine Status** panel in the UI.

---

## Implementation Choices & DB Design Interpretations

1. **Authentication / Guest Mode**: The database design PDF explicitly lists user accounts/passwords as out of MVP scope and defines `owner_ref` as an opaque server-issued session or user ID. The UI preserves the Stitch Login/Sign-up screens and modal, transparently notes when external auth is not configured, and issues an HttpOnly HMAC-signed guest session cookie (`cleardoc_session`). `owner_ref` is **never** accepted from request bodies.
2. **PostgreSQL Primary + Dev-Only SQLite Fallback**: `backend/migrations/001_initial.sql` implements the exact PostgreSQL 13+ DDL from Section 5 of the database design document. If PostgreSQL is unavailable locally during development, setting `DATABASE_URL=sqlite:///./data/cleardoc_dev.db` enables an explicitly-warned dev-only SQLite fallback that mirrors the exact 6 table names, CHECK constraints, foreign keys, composite FK, unique constraints, and `updated_at` triggers. Do **not** use SQLite in production.
3. **PDF-Only Upload in MVP**: The Stitch mockup displays `.docx, .pdf, and .txt`, whereas the database schema enforces `CHECK (mime_type = 'application/pdf')` and the prompt targets PDFs. Non-PDF uploads are cleanly rejected with HTTP `415`.
4. **Google Drive & Google OAuth**: The Stitch design buttons are preserved visually, but external Google calls are disabled unless configured via environment variables. Clicking them displays a clear local-privacy notice rather than failing silently.
5. **Private File Streaming**: For PDF.js overlay rendering, `GET /documents/{id}/file` streams the private source PDF with `Cache-Control: private, no-store` strictly scoped to the session's `owner_ref`. Export downloads use short-lived HMAC-signed URLs (`GET /exports/{export_id}/download?token=...`) and never expose raw `storage_key` values.
6. **Footer Contact Text**: The Stitch mockup included personal contact details; these were replaced with neutral ClearDoc product copy to avoid committing personal contact information.
7. **Deterministic Hygiene Checks vs. Fake Linguistic Checkers**: No fake spelling/grammar suggestions or synthetic rules are generated. When no language-specific checker is installed, only real deterministic Unicode/formatting/punctuation checks run, and the UI clearly labels what ran and what is unavailable.
8. **Section 10 Decision Transaction**: `PATCH /suggestions/{id}` locks the page row (`SELECT ... FOR UPDATE` in PostgreSQL; `BEGIN IMMEDIATE` in SQLite), checks `review_events.request_id` for idempotent replay, rejects overlapping accepted/edited spans with HTTP `409`, atomically updates `proofreading_suggestions` and appends to `review_events`, and sets `document_pages.reviewed_text = NULL`.
9. **Offsets**: All suggestion offsets are 0-based Unicode code-point indices matching Python string slicing and JavaScript `Array.from(text).slice(start, end)`. `extracted_text` is never trimmed or Unicode-normalized after offsets are computed.

---

## Setup Instructions

### 1. Environment Configuration

Copy `.env.example` to `.env` and fill in secrets (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Generate secrets:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 2. Database (PostgreSQL 13+ Recommended)

With Docker Compose (automatically applies `backend/migrations/001_initial.sql`):

```powershell
docker compose up -d postgres
```

Or apply the migration manually to any PostgreSQL 13+ database:

```powershell
cd backend
python scripts/migrate.py
```

### 3. Backend (Python + FastAPI)

> **Python note**: PyMuPDF (`fitz`) and `psycopg[binary]` wheels may not yet be published for very new Python versions (e.g., Python 3.15). Python **3.11–3.13** is recommended for installing all binary dependencies cleanly.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Optional language ID (note IndicLID typically requires Python 3.9-3.11 + PyTorch):
# pip install langdetect
uvicorn app.main:app --reload --port 8000
```

### 4. Optional OS Dependencies

- **Tesseract OCR**: Install Tesseract 5+ and add language data packs for `tel`, `ben`, `hin`, and `asm` (`TESSERACT_CMD` and `TESSDATA_PREFIX` in `.env` if not on PATH).
- **Indic Fonts for PDF Export**: Place `NotoSansTelugu-Regular.ttf`, `NotoSansBengali-Regular.ttf`, and `NotoSansDevanagari-Regular.ttf` in `backend/fonts/` (or set `INDIC_FONTS_DIR`). On Windows, `Nirmala.ttc` / `Nirmala.ttf` in `C:\Windows\Fonts` is auto-detected.

### 5. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 6. Deploy the backend to Render

The root `render.yaml` defines a Docker web service in Singapore with a persistent
10 GB disk for private PDF storage. A persistent disk requires a paid Render
service; review the plan and disk pricing before confirming deployment.

1. Create a PostgreSQL database with Neon and copy its connection string. Keep it
   private; do not commit it or paste it into chat.
2. In Render, choose **New → Blueprint**, connect this GitHub repository, and
   apply the Blueprint from `render.yaml`.
3. When prompted, enter the Neon connection string for `DATABASE_URL`. Use the
   connection string with SSL enabled (typically `sslmode=require`). Render
   generates stable `SESSION_SECRET` and `DOWNLOAD_TOKEN_SECRET` values.
4. After the Render service is live, open `https://<render-service>.onrender.com/health`
   and confirm the database is PostgreSQL and the status is `ok`.
5. Update the API rewrite destination in `frontend/vercel.json` to the new
   Render service URL, then push the change so Vercel redeploys the frontend.

The backend uses the Render disk at `/data/storage`; keep the service to one
instance while using local disk storage. Google OAuth is not enabled by this
Blueprint: its frontend buttons are placeholders until the OAuth flow is
implemented and configured with credentials stored in Render's environment
settings. Never put OAuth secrets in frontend variables or source control.

---

## Demo Instructions

1. Ensure backend (`http://localhost:8000`) and frontend (`http://localhost:5173`) are running.
2. Generate sample multilingual PDFs (including a 90° rotated Telugu notice and formatting/punctuation hygiene test cases):
   ```powershell
   cd backend
   python scripts/generate_demo_pdfs.py
   ```
   Files are written to `data/demo_pdfs/` (gitignored).
3. On `http://localhost:5173`, click **Login → Continue as Guest** (or **Open Workspace**).
4. Upload any generated PDF (e.g., `demo_assamese_notice.pdf` or `demo_telugu_notice_rotated90.pdf`).
5. Confirm the detected language in the banner (for Assamese/Bengali/Devanagari fallback predictions, human confirmation is requested).
6. Toggle between **Text View** and **PDF Overlay** to inspect inline highlights and normalized bounding boxes on both normal and rotated pages.
7. Test **Accept**, **Edit**, and **Dismiss** on suggestions.
8. Click **Read aloud** to test speech availability (honestly reports if no server TTS or matching browser voice is installed).
9. Click **Export** to preview the rebuilt reviewed text and download PDF or UTF-8 TXT via a short-lived signed URL.

---

## Tests & Cleanup Job

Run backend tests:

```powershell
cd backend
pytest -v
```

Run retention / soft-delete cleanup manually:

```powershell
cd backend
python scripts/cleanup_job.py
```

---

## Future Language Rules & Datasets

Empty placeholder directories are ready for future official department content (no fake rules or datasets are bundled):

- `language_rules/telugu/`, `language_rules/bengali/`, `language_rules/hindi/`, `language_rules/assamese/`
  - Add verified JSON rule files (`source`, `replacement`, `issue_type`, `explanation`). They are automatically picked up by the backend rule loader.
- `datasets/telugu/`, `datasets/bengali/`, `datasets/hindi/`, `datasets/assamese/`
  - Add future anonymized evaluation corpora, OCR ground-truth PDFs, or Hunspell `.dic`/`.aff` dictionaries.

---

## Known Limitations

- No language-specific Telugu, Bengali, Hindi, or Assamese spelling or grammar model/dictionary is bundled or trained in the MVP.
- AI4Bharat IndicLID is wired as an optional adapter (`backend/app/services/language_id.py`) but is not installed by default due to large PyTorch/fasttext dependencies and Python version constraints.
- Google OAuth and Google Drive import are UI placeholders until credentials and OAuth callbacks are configured.
- PDF export renders clean rebuilt text pages with embedded Indic fonts (rather than in-place vector glyph replacement inside arbitrary scanned/complex original PDFs), preserving the original PDF untouched.
- Server-side background processing uses FastAPI `BackgroundTasks` (in-process) rather than a distributed job queue (matching the MVP database scope). Stale `processing` rows are reset on startup after `PROCESSING_STALE_MINUTES`.
- Retention default (`7 days`) is a demo placeholder; confirm official government retention and backup policies before production deployment.
