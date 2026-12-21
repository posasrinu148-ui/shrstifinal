import React, { useEffect, useState } from 'react';
import { Navbar } from '../components/Navbar';
import { api } from '../lib/api';
import { DocumentDetail, SessionInfo } from '../lib/types';

interface LoadingPageProps {
  session: SessionInfo | null;
  documentId: string;
  filename: string;
  darkMode: boolean;
  onToggleDarkMode: () => void;
  onGoHome: () => void;
  onReady: (doc: DocumentDetail) => void;
  onFailed: (doc: DocumentDetail) => void;
}

export const LoadingPage: React.FC<LoadingPageProps> = ({
  session,
  documentId,
  filename,
  darkMode,
  onToggleDarkMode,
  onGoHome,
  onReady,
  onFailed,
}) => {
  const [status, setStatus] = useState<string>('uploaded');
  const [progress, setProgress] = useState(24);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    async function poll() {
      try {
        const doc = await api.getDocument(documentId);
        if (cancelled) return;
        setStatus(doc.processing_status);

        if (doc.processing_status === 'ready' || doc.processing_status === 'partial') {
          setProgress(100);
          window.setTimeout(() => {
            if (!cancelled) onReady(doc);
          }, 250);
          return;
        }
        if (doc.processing_status === 'failed') {
          setProgress(100);
          setErrorMsg(doc.error_code ?? 'Document processing failed.');
          onFailed(doc);
          return;
        }
        setProgress((p) => (p < 88 ? p + 12 : p));
        timer = window.setTimeout(poll, 900);
      } catch (err) {
        if (!cancelled) {
          setErrorMsg(err instanceof Error ? err.message : 'Unable to check status.');
        }
      }
    }

    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [documentId, onReady, onFailed]);

  const readingDone = status === 'processing' || status === 'ready' || status === 'partial';
  const checkingDone = status === 'ready' || status === 'partial';

  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface">
      <Navbar
        session={session}
        darkMode={darkMode}
        onToggleDarkMode={onToggleDarkMode}
        onBrandClick={onGoHome}
        showProfile={true}
      />

      <main className="flex-1 flex items-center justify-center px-page-margin py-section">
        <section
          aria-live="polite"
          className="w-full max-w-md rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low text-light-on-surface dark:text-dark-on-surface p-gutter-xl border border-light-outline-variant dark:border-dark-outline-variant shadow-sm flex flex-col gap-gutter-lg"
        >
          <div className="flex items-center gap-gutter-md">
            <img
              src="/assets/cleardoc-logo.png"
              alt="ClearDoc logo"
              className="w-12 h-12 rounded-md object-cover"
            />
            <div className="flex flex-col gap-gutter-xs min-w-0">
              <h1 className="font-title text-title-lg">
                {errorMsg ? 'Processing stopped' : 'Analyzing your document...'}
              </h1>
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                {filename}
              </p>
            </div>
          </div>

          <div className="flex flex-col gap-gutter-xs">
            <div className="flex items-center justify-between">
              <span className="font-label text-label-md">Proofreading progress</span>
              <span className="font-label text-label-sm text-light-primary dark:text-dark-primary tabular-nums">
                {progress}%
              </span>
            </div>
            <div className="w-full h-2.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden">
              <div
                className="h-full rounded-full bg-light-primary transition-all duration-300"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>

          <ul className="flex flex-col gap-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant pt-gutter-md">
            <li className="flex items-center gap-gutter-sm">
              <span className="material-symbols-outlined text-title-md text-light-primary dark:text-dark-primary" aria-hidden="true">
                {readingDone ? 'check_circle' : 'pending'}
              </span>
              <span className="font-body text-body-md">Extracting text & running OCR if scanned</span>
            </li>
            <li className="flex items-center gap-gutter-sm">
              <span className="material-symbols-outlined text-title-md text-light-primary dark:text-dark-primary" aria-hidden="true">
                {checkingDone ? 'check_circle' : readingDone ? 'pending' : 'radio_button_unchecked'}
              </span>
              <span className="font-body text-body-md">Detecting language & running available checks</span>
            </li>
            <li className="flex items-center gap-gutter-sm">
              <span className="material-symbols-outlined text-title-md text-light-on-surface-variant dark:text-dark-on-surface-variant" aria-hidden="true">
                {checkingDone ? 'check_circle' : 'radio_button_unchecked'}
              </span>
              <span className="font-body text-body-md">Preparing editor highlights</span>
            </li>
          </ul>

          {errorMsg && (
            <div className="flex flex-col gap-gutter-sm p-gutter-md rounded bg-light-error-container text-light-on-error-container">
              <span className="font-body text-body-sm">{errorMsg}</span>
              <button
                type="button"
                onClick={onGoHome}
                className="self-start px-gutter-md py-1.5 rounded bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant font-label text-label-sm"
              >
                Back to Workspace
              </button>
            </div>
          )}
        </section>
      </main>
    </div>
  );
};
