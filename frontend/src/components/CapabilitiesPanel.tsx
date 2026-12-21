import React, { useState } from 'react';
import { CapabilitiesResponse, LanguageCode } from '../lib/types';

interface CapabilitiesPanelProps {
  capabilities: CapabilitiesResponse | null;
}

const LANG_ORDER: LanguageCode[] = ['te', 'bn', 'hi', 'as'];

function StatusPill({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  if (normalized === 'available') {
    return (
      <span className="px-2 py-0.5 rounded bg-light-secondary-container text-light-on-secondary-container dark:bg-dark-secondary-container dark:text-dark-primary font-label text-label-sm">
        Ready
      </span>
    );
  }
  if (normalized === 'fallback' || normalized === 'unverified') {
    return (
      <span className="px-2 py-0.5 rounded bg-light-tertiary-container text-light-on-tertiary-container font-label text-label-sm">
        {normalized === 'fallback' ? 'Fallback' : 'Unverified'}
      </span>
    );
  }
  return (
    <span className="px-2 py-0.5 rounded bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm">
      Unavailable
    </span>
  );
}

export const CapabilitiesPanel: React.FC<CapabilitiesPanelProps> = ({ capabilities }) => {
  const [expanded, setExpanded] = useState(false);

  if (!capabilities) return null;

  return (
    <section className="w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm text-left">
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-sm">
          <span className="material-symbols-outlined text-title-md text-light-primary dark:text-dark-primary" aria-hidden="true">
            fact_check
          </span>
          <span className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
            Live Language & Engine Status
          </span>
          <span className="font-mono text-label-sm px-2 py-0.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant">
            DB: {capabilities.database_engine}
          </span>
        </div>
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="font-label text-label-sm text-light-primary dark:text-dark-primary underline"
        >
          {expanded ? 'Hide matrix' : 'View matrix'}
        </button>
      </div>

      {expanded && (
        <div className="overflow-x-auto pt-gutter-xs">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm">
                <th className="py-2 pr-3">Language</th>
                <th className="py-2 pr-3">Text Extract</th>
                <th className="py-2 pr-3">OCR</th>
                <th className="py-2 pr-3">Lang ID</th>
                <th className="py-2 pr-3">Hygiene</th>
                <th className="py-2 pr-3">Spelling</th>
                <th className="py-2 pr-3">Grammar</th>
                <th className="py-2 pr-3">Server TTS</th>
                <th className="py-2">PDF Font</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-light-outline-variant/60 dark:divide-dark-outline-variant/60 font-body text-body-sm">
              {LANG_ORDER.map((code) => {
                const lc = capabilities.languages[code];
                if (!lc) return null;
                return (
                  <tr key={code}>
                    <td className="py-2 pr-3 font-medium text-light-on-surface dark:text-dark-on-surface">
                      {lc.name} ({code})
                    </td>
                    <td className="py-2 pr-3"><StatusPill status={lc.embedded_text_extraction.status} /></td>
                    <td className="py-2 pr-3" title={lc.ocr.reason ?? ''}><StatusPill status={lc.ocr.status} /></td>
                    <td className="py-2 pr-3" title={lc.language_id.note ?? ''}><StatusPill status={lc.language_id.status} /></td>
                    <td className="py-2 pr-3"><StatusPill status={lc.formatting_and_punctuation_hygiene.status} /></td>
                    <td className="py-2 pr-3" title={lc.spelling.reason ?? ''}><StatusPill status={lc.spelling.status} /></td>
                    <td className="py-2 pr-3" title={lc.grammar.reason ?? ''}><StatusPill status={lc.grammar.status} /></td>
                    <td className="py-2 pr-3" title={lc.read_aloud_server.reason ?? ''}><StatusPill status={lc.read_aloud_server.status} /></td>
                    <td className="py-2" title={lc.pdf_export_font.font_file ?? 'No Indic TTF found on host'}>
                      <StatusPill status={lc.pdf_export_font.status} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-gutter-sm font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {capabilities.language_id.note} {capabilities.tts.browser_fallback_note}
          </p>
        </div>
      )}
    </section>
  );
};
