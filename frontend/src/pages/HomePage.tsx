import React, { useRef, useState } from 'react';
import { CapabilitiesPanel } from '../components/CapabilitiesPanel';
import { Footer } from '../components/Footer';
import { Navbar } from '../components/Navbar';
import { CapabilitiesResponse, DocumentSummary, SessionInfo } from '../lib/types';
import { formatBytes, formatRelativeTime } from '../lib/unicode';

interface HomePageProps {
  session: SessionInfo | null;
  documents: DocumentSummary[];
  capabilities: CapabilitiesResponse | null;
  darkMode: boolean;
  uploading: boolean;
  onToggleDarkMode: () => void;
  onLogout: () => void;
  onUploadFile: (file: File) => void;
  onOpenDocument: (doc: DocumentSummary) => void;
  onDeleteDocument: (docId: string) => void;
  onGoogleDriveNotice: () => void;
}

export const HomePage: React.FC<HomePageProps> = ({
  session,
  documents,
  capabilities,
  darkMode,
  uploading,
  onToggleDarkMode,
  onLogout,
  onUploadFile,
  onOpenDocument,
  onDeleteDocument,
  onGoogleDriveNotice,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);

  return (
    <div className="min-h-screen flex flex-col justify-between bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest">
      <Navbar
        session={session}
        darkMode={darkMode}
        onToggleDarkMode={onToggleDarkMode}
        onBrandClick={() => {}}
        onLogoutClick={onLogout}
        showProfile={true}
      />

      <div className="flex-1 w-full max-w-7xl mx-auto px-page-margin py-gutter-xl flex flex-col lg:flex-row lg:items-stretch gap-gutter-xl">
        {/* Recents Sidebar matching Stitch home_page */}
        <aside className="w-full lg:w-80 lg:shrink-0 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex items-center justify-between gap-gutter-sm">
            <h2 className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
              Recents
            </h2>
            <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              {documents.length} {documents.length === 1 ? 'file' : 'files'}
            </span>
          </div>

          {documents.length === 0 ? (
            <div className="rounded bg-light-surface-container-lowest dark:bg-dark-surface-container border border-dashed border-light-outline-variant dark:border-dark-outline-variant p-gutter-md text-center">
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                No PDFs uploaded in this session yet. Upload a government PDF to begin.
              </p>
            </div>
          ) : (
            <ul className="flex flex-col gap-gutter-sm max-h-[540px] overflow-y-auto pr-1">
              {documents.map((doc) => {
                const badge =
                  doc.processing_status === 'failed'
                    ? { cls: 'bg-light-error-container text-light-on-error-container', text: 'Failed' }
                    : doc.processing_status === 'partial'
                      ? { cls: 'bg-light-tertiary-container text-light-on-tertiary-container', text: 'Partial' }
                      : doc.processing_status === 'processing' || doc.processing_status === 'uploaded'
                        ? { cls: 'bg-light-surface-container-high text-light-on-surface', text: 'Processing' }
                        : doc.pending_issues_count > 0
                          ? { cls: 'bg-light-error-container text-light-on-error-container', text: `${doc.pending_issues_count} issues` }
                          : { cls: 'bg-light-secondary-container text-light-on-surface', text: 'Clean' };

                return (
                  <li key={doc.id} className="group relative">
                    <button
                      type="button"
                      onClick={() => onOpenDocument(doc)}
                      className="w-full text-left flex items-center justify-between gap-gutter-sm px-gutter-md py-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
                    >
                      <div className="flex flex-col min-w-0">
                        <span className="font-body text-body-md truncate">
                          {doc.original_filename}
                        </span>
                        <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                          {doc.language ?? 'Unconfirmed'} · {formatBytes(doc.file_size_bytes)} · {formatRelativeTime(doc.updated_at)}
                        </span>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <span className={`px-gutter-sm py-0.5 rounded font-label text-label-sm tabular-nums ${badge.cls}`}>
                          {badge.text}
                        </span>
                      </div>
                    </button>
                    <button
                      type="button"
                      title="Delete document and private files"
                      aria-label={`Delete ${doc.original_filename}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteDocument(doc.id);
                      }}
                      className="absolute -top-2 -right-2 hidden group-hover:flex w-6 h-6 rounded-full items-center justify-center bg-light-error text-light-on-error shadow-sm"
                    >
                      <span className="material-symbols-outlined text-[14px]" aria-hidden="true">close</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        {/* Centered Hero Workspace matching Stitch home_page */}
        <main className="flex-1 flex flex-col gap-gutter-xl justify-between">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const f = e.dataTransfer.files?.[0];
              if (f) onUploadFile(f);
            }}
            className={[
              'flex-1 rounded-lg border-2 border-dashed p-gutter-xl flex flex-col items-center justify-center text-center gap-gutter-lg transition-colors',
              dragActive
                ? 'border-light-primary bg-light-secondary-container/30 dark:bg-dark-secondary-container/30'
                : 'border-light-outline-variant/60 dark:border-dark-outline-variant/60 bg-light-surface-container-low/40 dark:bg-dark-surface-container-low/40',
            ].join(' ')}
          >
            <div className="flex flex-col items-center gap-gutter-sm">
              <h1 className="font-headline text-display-lg text-light-on-surface dark:text-dark-on-surface">
                ClearDoc
              </h1>
              <p className="font-body text-body-lg text-light-on-surface-variant dark:text-dark-on-surface-variant">
                best tool for multilingual government PDF proofreading
              </p>
            </div>

            <div className="flex flex-col items-center gap-gutter-md">
              <div className="flex items-center gap-gutter-md">
                <button
                  type="button"
                  onClick={onGoogleDriveNotice}
                  className="inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-4 rounded bg-light-primary text-light-on-primary font-label text-title-md hover:bg-light-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-light-primary transition-colors duration-state-change"
                >
                  <span>Open from Google Drive</span>
                </button>

                <span
                  className="inline-flex items-center justify-center w-10 h-10 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                  aria-label="Google Drive"
                >
                  <svg className="w-5 h-5" viewBox="0 0 87.3 78" aria-hidden="true">
                    <path d="M6.6 66.85l3.85 6.65c.8 1.4 1.95 2.5 3.3 3.3l13.75-23.8H0c0 1.55.4 3.1 1.2 4.5l5.4 9.35z" fill="#0066DA" />
                    <path d="M43.65 25L29.9 1.2c-1.35.8-2.5 1.9-3.3 3.3L1.2 48.5A9.06 9.06 0 0 0 0 53h27.5l16.15-28z" fill="#00AC47" />
                    <path d="M73.55 76.8c1.35-.8 2.5-1.9 3.3-3.3l1.6-2.75 7.65-13.25c.8-1.4 1.2-2.95 1.2-4.5H59.8l5.85 11.4 7.9 12.4z" fill="#EA4335" />
                    <path d="M43.65 25L57.4 1.2C56.05.4 54.5 0 52.9 0H34.4c-1.6 0-3.15.45-4.5 1.2L43.65 25z" fill="#00832D" />
                    <path d="M59.8 53H27.5L13.75 76.8c1.35.8 2.9 1.2 4.5 1.2h50.8c1.6 0 3.15-.45 4.5-1.2L59.8 53z" fill="#2684FC" />
                    <path d="M73.4 26.5l-12.7-22c-.8-1.4-1.95-2.5-3.3-3.3L43.65 25 59.8 53h27.45c0-1.55-.4-3.1-1.2-4.5l-12.65-22z" fill="#FFBA00" />
                  </svg>
                </span>
              </div>

              <div className="flex flex-col items-center gap-gutter-xs">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) onUploadFile(file);
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  disabled={uploading}
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-high disabled:opacity-60 transition-colors duration-state-change"
                >
                  <span className="material-symbols-outlined text-title-md" aria-hidden="true">upload_file</span>
                  <span>{uploading ? 'Uploading...' : 'Upload PDF'}</span>
                </button>
                <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Supports PDF (Telugu, Bengali, Hindi, Assamese) · Drag & drop here
                </span>
              </div>
            </div>
          </div>

          <CapabilitiesPanel capabilities={capabilities} />
        </main>
      </div>

      <Footer />
    </div>
  );
};
