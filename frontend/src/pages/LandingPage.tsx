import React, { useRef } from 'react';
import { Footer } from '../components/Footer';
import { Navbar } from '../components/Navbar';
import { CapabilitiesResponse, SessionInfo } from '../lib/types';
import { CapabilitiesPanel } from '../components/CapabilitiesPanel';

interface LandingPageProps {
  session: SessionInfo | null;
  darkMode: boolean;
  capabilities: CapabilitiesResponse | null;
  onToggleDarkMode: () => void;
  onOpenLoginModal: () => void;
  onContinueGuest: () => void;
  onUploadFile: (file: File) => void;
  onGoogleDriveNotice: () => void;
}

export const LandingPage: React.FC<LandingPageProps> = ({
  session,
  darkMode,
  capabilities,
  onToggleDarkMode,
  onOpenLoginModal,
  onContinueGuest,
  onUploadFile,
  onGoogleDriveNotice,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  return (
    <div className="min-h-screen flex flex-col justify-between bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest">
      <Navbar
        session={session}
        darkMode={darkMode}
        onToggleDarkMode={onToggleDarkMode}
        onBrandClick={() => {}}
        onLoginClick={onOpenLoginModal}
        showProfile={false}
      />

      <main className="flex-1 w-full max-w-7xl mx-auto px-page-margin py-section flex flex-col gap-section">
        <section className="w-full max-w-2xl mx-auto flex flex-col items-center text-center gap-gutter-lg py-gutter-lg">
          <div className="inline-flex items-center gap-gutter-xs px-gutter-md py-1.5 rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant">
            <span className="material-symbols-outlined text-label-md text-light-primary dark:text-dark-primary" aria-hidden="true">
              verified
            </span>
            <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
              Multilingual government PDF proofreading
            </span>
          </div>

          <div className="flex flex-col items-center gap-gutter-sm">
            <h1 className="font-headline text-display-lg text-light-on-surface dark:text-dark-on-surface">
              ClearDoc
            </h1>
            <p className="font-body text-body-lg text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-prose">
              Proofread official PDFs in Telugu, Bengali, Hindi, and Assamese — extract text or run OCR, review flagged issues, and export only approved changes.
            </p>
          </div>

          <div className="flex flex-col items-center gap-gutter-md">
            <div className="flex flex-wrap items-center justify-center gap-gutter-md">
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

            <div className="flex flex-wrap items-center justify-center gap-gutter-sm">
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
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">upload_file</span>
                <span>Upload PDF</span>
              </button>

              <button
                type="button"
                onClick={onContinueGuest}
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:opacity-90 transition-opacity"
              >
                <span>Open Workspace</span>
              </button>
            </div>

            <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              PDF only in MVP · Private server-side storage · Continues as guest if auth is unconfigured
            </span>
          </div>
        </section>

        <section className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
          <article className="h-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
            <div className="w-10 h-10 rounded bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-surface dark:text-dark-on-surface flex items-center justify-center">
              <span className="material-symbols-outlined text-title-lg" aria-hidden="true">spellcheck</span>
            </div>
            <h2 className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
              Extraction, OCR & Review
            </h2>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Extracts selectable text with PyMuPDF, runs Tesseract OCR when installed, flags low-confidence pages, and lets reviewers accept, edit, or dismiss every suggestion.
            </p>
          </article>

          <article className="h-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
            <div className="w-10 h-10 rounded bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-surface dark:text-dark-on-surface flex items-center justify-center">
              <span className="material-symbols-outlined text-title-lg" aria-hidden="true">translate</span>
            </div>
            <h2 className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
              Honest Multilingual Support
            </h2>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Designed for Telugu, Bengali, Hindi, and Assamese. Clearly reports which checkers, OCR packs, and speech voices are available or missing.
            </p>
          </article>

          <article className="h-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-sm">
            <div className="w-10 h-10 rounded bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-surface dark:text-dark-on-surface flex items-center justify-center">
              <span className="material-symbols-outlined text-title-lg" aria-hidden="true">download</span>
            </div>
            <h2 className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
              Audited Clean Export
            </h2>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Preserves original PDFs untouched, keeps an append-only review history, and exports approved changes as PDF or UTF-8 TXT.
            </p>
          </article>
        </section>

        <CapabilitiesPanel capabilities={capabilities} />
      </main>

      <Footer />
    </div>
  );
};
