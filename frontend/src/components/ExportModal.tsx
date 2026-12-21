import React, { useEffect, useState } from 'react';
import { api, getAbsoluteUrl } from '../lib/api';
import { DocumentDetail, ExportItem } from '../lib/types';

interface ExportModalProps {
  open: boolean;
  document: DocumentDetail;
  currentPagePreviewText: string;
  currentPageNumber: number;
  onClose: () => void;
}

export const ExportModal: React.FC<ExportModalProps> = ({
  open,
  document,
  currentPagePreviewText,
  currentPageNumber,
  onClose,
}) => {
  const [exportsList, setExportsList] = useState<ExportItem[]>([]);
  const [busyFormat, setBusyFormat] = useState<'pdf' | 'txt' | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    api
      .listExports(document.id)
      .then(setExportsList)
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load exports.'));
  }, [open, document.id]);

  if (!open) return null;

  async function handleExport(format: 'pdf' | 'txt') {
    setBusyFormat(format);
    setError(null);
    try {
      const created = await api.createExport(document.id, format);
      setExportsList((prev) => [created, ...prev.filter((e) => e.id !== created.id)]);
      if (created.status === 'ready' && created.download_url) {
        window.open(getAbsoluteUrl(created.download_url), '_blank', 'noopener,noreferrer');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export failed.');
    } finally {
      setBusyFormat(null);
    }
  }

  return (
    <div
      className="fixed inset-0 z-30 flex items-center justify-center bg-light-scrim/40 p-gutter-md"
      role="dialog"
      aria-modal="true"
      aria-label="Preview and export reviewed document"
    >
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low text-light-on-surface dark:text-dark-on-surface p-gutter-xl border border-light-outline-variant dark:border-dark-outline-variant shadow-lg flex flex-col gap-gutter-lg">
        <div className="flex items-start justify-between gap-gutter-md">
          <div>
            <h2 className="font-headline text-headline-md">Preview & Export</h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Only accepted and edited suggestions are applied. Original PDF remains untouched.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            className="inline-flex items-center justify-center w-9 h-9 rounded-full bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">close</span>
          </button>
        </div>

        <div className="flex flex-col gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Reviewed preview (Page {currentPageNumber})
          </span>
          <pre className="indic-text whitespace-pre-wrap max-h-56 overflow-y-auto rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md font-body text-body-md">
            {currentPagePreviewText || '(No text extracted for this page.)'}
          </pre>
        </div>

        {error && (
          <div className="p-gutter-sm rounded bg-light-error-container text-light-on-error-container font-body text-body-sm">
            {error}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-gutter-md">
          <button
            type="button"
            disabled={busyFormat !== null}
            onClick={() => handleExport('pdf')}
            className="inline-flex items-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-primary text-light-on-primary font-label text-label-lg hover:bg-light-secondary disabled:opacity-60 transition-colors"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">picture_as_pdf</span>
            <span>{busyFormat === 'pdf' ? 'Generating PDF...' : 'Export Reviewed PDF'}</span>
          </button>

          <button
            type="button"
            disabled={busyFormat !== null}
            onClick={() => handleExport('txt')}
            className="inline-flex items-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low disabled:opacity-60 transition-colors"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">description</span>
            <span>{busyFormat === 'txt' ? 'Generating TXT...' : 'Export UTF-8 TXT'}</span>
          </button>
        </div>

        <div className="border-t border-light-outline-variant dark:border-dark-outline-variant pt-gutter-md flex flex-col gap-gutter-sm">
          <h3 className="font-title text-title-md">Recent exports</h3>
          {exportsList.length === 0 ? (
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              No exports generated yet.
            </p>
          ) : (
            <ul className="flex flex-col gap-gutter-xs">
              {exportsList.map((exp) => (
                <li
                  key={exp.id}
                  className="flex flex-wrap items-center justify-between gap-gutter-sm px-gutter-md py-2 rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant"
                >
                  <div className="flex items-center gap-gutter-sm">
                    <span className="font-mono text-label-sm uppercase px-2 py-0.5 rounded bg-light-secondary-container text-light-on-surface">
                      {exp.format}
                    </span>
                    <span className="font-body text-body-sm">{exp.status}</span>
                    <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {new Date(exp.created_at).toLocaleString()}
                    </span>
                  </div>
                  {exp.status === 'ready' && exp.download_url ? (
                    <a
                      href={getAbsoluteUrl(exp.download_url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-label text-label-sm text-light-primary dark:text-dark-primary underline"
                    >
                      Download (short-lived link)
                    </a>
                  ) : (
                    <span className="font-body text-body-sm text-light-error">
                      {exp.error_code ?? exp.status}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
};
