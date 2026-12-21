import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ExportModal } from '../components/ExportModal';
import { Navbar } from '../components/Navbar';
import { PdfPageViewer } from '../components/PdfPageViewer';
import { api } from '../lib/api';
import {
  ActionType,
  CapabilitiesResponse,
  DocumentDetail,
  LANGUAGE_LABELS,
  LanguageCode,
  PageDetail,
  SessionInfo,
  Suggestion,
} from '../lib/types';
import {
  buildReviewedPreviewText,
  countWords,
  segmentTextWithSuggestions,
} from '../lib/unicode';

interface EditorPageProps {
  session: SessionInfo | null;
  document: DocumentDetail;
  capabilities: CapabilitiesResponse | null;
  darkMode: boolean;
  onToggleDarkMode: () => void;
  onGoHome: () => void;
  onLogout: () => void;
  onDocumentUpdated: (doc: DocumentDetail) => void;
  onNotify: (msg: string, tone?: 'info' | 'error') => void;
}

const ALL_LANGS: LanguageCode[] = ['te', 'bn', 'hi', 'as'];

export const EditorPage: React.FC<EditorPageProps> = ({
  session,
  document: doc,
  capabilities,
  darkMode,
  onToggleDarkMode,
  onGoHome,
  onLogout,
  onDocumentUpdated,
  onNotify,
}) => {
  const [pageNumber, setPageNumber] = useState(1);
  const [page, setPage] = useState<PageDetail | null>(null);
  const [loadingPage, setLoadingPage] = useState(true);
  const [viewMode, setViewMode] = useState<'text' | 'pdf'>('text');
  const [activeId, setActiveId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [langBusy, setLangBusy] = useState(false);
  const [selectedLang, setSelectedLang] = useState<LanguageCode | ''>(
    doc.language_code ?? '',
  );
  const [speaking, setSpeaking] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    setSelectedLang(doc.language_code ?? '');
  }, [doc.language_code]);

  const loadPage = useCallback(
    async (num: number) => {
      setLoadingPage(true);
      try {
        const p = await api.getPage(doc.id, num);
        setPage(p);
        const firstPending = p.suggestions.find((s) => s.decision === 'pending');
        setActiveId(firstPending?.id ?? p.suggestions[0]?.id ?? null);
        setEditingText(null);
      } catch (err) {
        onNotify(err instanceof Error ? err.message : 'Could not load page.', 'error');
      } finally {
        setLoadingPage(false);
      }
    },
    [doc.id, onNotify],
  );

  useEffect(() => {
    loadPage(pageNumber);
  }, [loadPage, pageNumber]);

  useEffect(() => {
    return () => {
      if (audioRef.current) {
        audioRef.current.pause();
      }
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const suggestions = page?.suggestions ?? [];
  const activeSuggestion: Suggestion | undefined = useMemo(
    () => suggestions.find((s) => s.id === activeId),
    [suggestions, activeId],
  );
  const pendingCount = useMemo(
    () => suggestions.filter((s) => s.decision === 'pending').length,
    [suggestions],
  );
  const segments = useMemo(
    () => segmentTextWithSuggestions(page?.extracted_text ?? '', suggestions),
    [page?.extracted_text, suggestions],
  );
  const previewText = useMemo(
    () => buildReviewedPreviewText(page?.extracted_text ?? '', suggestions),
    [page?.extracted_text, suggestions],
  );
  const wordsCount = useMemo(
    () => countWords(page?.extracted_text ?? ''),
    [page?.extracted_text],
  );

  async function handleConfirmLanguage(code: LanguageCode) {
    setLangBusy(true);
    try {
      const updated = await api.updateLanguage(doc.id, code, true);
      onDocumentUpdated(updated);
      await loadPage(pageNumber);
      onNotify(`Language confirmed as ${LANGUAGE_LABELS[code]}. Checks updated.`);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Failed to update language.', 'error');
    } finally {
      setLangBusy(false);
    }
  }

  async function handleDecision(s: Suggestion, action: ActionType, newText: string | null = null) {
    setBusyId(s.id);
    try {
      const res = await api.decideSuggestion(s.id, action, newText);
      setPage((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          reviewed_text: null,
          suggestions: prev.suggestions.map((item) =>
            item.id === s.id ? res.suggestion : item,
          ),
        };
      });
      setEditingText(null);
      // Refresh doc summary counts
      api.getDocument(doc.id).then(onDocumentUpdated).catch(() => {});
      // Advance to next pending suggestion automatically
      const nextPending = suggestions.find(
        (item) => item.id !== s.id && item.decision === 'pending',
      );
      if (nextPending) setActiveId(nextPending.id);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Could not save decision.', 'error');
    } finally {
      setBusyId(null);
    }
  }

  async function handleReadAloud() {
    if (speaking) {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }

    const lang = doc.language_code;
    if (!lang) {
      onNotify('Please confirm the document language before using read-aloud.', 'error');
      return;
    }
    const textToRead = (previewText || page?.extracted_text || '').trim();
    if (!textToRead) {
      onNotify('No text available on this page to read aloud.', 'error');
      return;
    }

    setSpeaking(true);
    try {
      // Try configured server-side TTS provider first
      const blob = await api.speakPage(doc.id, pageNumber, textToRead, lang);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        setSpeaking(false);
        URL.revokeObjectURL(url);
      };
      audio.onerror = () => {
        setSpeaking(false);
        URL.revokeObjectURL(url);
      };
      await audio.play();
      return;
    } catch {
      // Fallback honestly: check local browser Web Speech voices matching the language
      if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
        setSpeaking(false);
        onNotify(`No speech provider available for ${LANGUAGE_LABELS[lang]}.`, 'error');
        return;
      }
      const voices = window.speechSynthesis.getVoices();
      const matching = voices.find((v) =>
        v.lang.toLowerCase().startsWith(lang.toLowerCase()),
      );
      if (!matching) {
        setSpeaking(false);
        onNotify(
          `No server TTS or browser voice is installed for ${LANGUAGE_LABELS[lang]}.`,
          'info',
        );
        return;
      }
      const utter = new SpeechSynthesisUtterance(textToRead.slice(0, 2000));
      utter.voice = matching;
      utter.lang = matching.lang;
      utter.onend = () => setSpeaking(false);
      utter.onerror = () => setSpeaking(false);
      window.speechSynthesis.speak(utter);
    }
  }

  const totalPages = Math.max(doc.page_count ?? 1, doc.pages.length || 1);
  const langCaps = doc.language_code ? capabilities?.languages[doc.language_code] : undefined;

  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface">
      <Navbar
        session={session}
        darkMode={darkMode}
        onToggleDarkMode={onToggleDarkMode}
        onBrandClick={onGoHome}
        onLogoutClick={onLogout}
        showProfile={true}
      />

      <main className="flex-1 flex flex-col items-center px-page-margin py-gutter-xl gap-gutter-lg max-w-6xl w-full mx-auto">
        {/* Status Summary + Read-Aloud + Export Bar matching Stitch editing_page */}
        <div className="w-full flex flex-wrap items-center justify-between gap-gutter-md">
          <div className="flex flex-wrap items-center gap-gutter-sm">
            <button
              type="button"
              onClick={onGoHome}
              className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm hover:bg-light-surface-container"
            >
              <span className="material-symbols-outlined text-[16px]" aria-hidden="true">arrow_back</span>
              <span>Recents</span>
            </button>
            <span className="px-gutter-sm py-1 rounded bg-light-error-container text-light-on-error-container font-label text-label-sm tabular-nums">
              {pendingCount} pending {pendingCount === 1 ? 'issue' : 'issues'}
            </span>
            <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              {wordsCount} words
            </span>
            {page?.extraction_method && (
              <span className="px-2 py-0.5 rounded bg-light-surface-container-high dark:bg-dark-surface-container-high font-mono text-label-sm">
                {page.extraction_method === 'ocr'
                  ? `OCR${page.ocr_confidence !== null ? ` (${Math.round(page.ocr_confidence * 100)}%)` : ''}`
                  : 'Embedded text'}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-gutter-sm">
            <button
              type="button"
              onClick={handleReadAloud}
              className="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md hover:bg-light-surface-container-low"
            >
              <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                {speaking ? 'stop_circle' : 'volume_up'}
              </span>
              <span>{speaking ? 'Stop' : 'Read aloud'}</span>
            </button>

            <button
              type="button"
              onClick={() => setExportOpen(true)}
              className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-2 rounded bg-light-primary text-light-on-primary font-label text-label-lg hover:bg-light-secondary transition-colors duration-state-change"
            >
              <span className="material-symbols-outlined text-title-md" aria-hidden="true">download</span>
              <span>Export</span>
            </button>
          </div>
        </div>

        {/* Language Detection Confirmation Banner */}
        <div
          className={[
            'w-full rounded-md border p-gutter-md flex flex-wrap items-center justify-between gap-gutter-md',
            doc.language_needs_review
              ? 'bg-light-tertiary-container/60 dark:bg-dark-surface-container-high border-light-tertiary/40'
              : 'bg-light-surface-container-low dark:bg-dark-surface-container-low border-light-outline-variant dark:border-dark-outline-variant',
          ].join(' ')}
        >
          <div className="flex items-start gap-gutter-sm min-w-0">
            <span className="material-symbols-outlined text-title-md mt-0.5 text-light-primary dark:text-dark-primary" aria-hidden="true">
              {doc.language_needs_review ? 'warning' : 'translate'}
            </span>
            <div className="flex flex-col">
              <span className="font-label text-label-md">
                {doc.language_needs_review
                  ? 'Please confirm document language'
                  : `Language: ${doc.language_code ? LANGUAGE_LABELS[doc.language_code] : 'Unknown'}`}
                {doc.language_confidence !== null && (
                  <span className="ml-2 font-mono text-label-sm opacity-80">
                    ({Math.round(doc.language_confidence * 100)}% · {doc.language_source ?? 'auto'})
                  </span>
                )}
              </span>
              {doc.language_needs_review && (
                <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Low confidence or shared script detected. No language-specific checks run until confirmed.
                </span>
              )}
              {page?.needs_review && (
                <span className="font-body text-body-sm text-light-error mt-1">
                  This page is flagged for human review (low-confidence OCR or missing Tesseract language pack).
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-gutter-sm">
            <select
              aria-label="Document language"
              value={selectedLang}
              onChange={(e) => setSelectedLang(e.target.value as LanguageCode)}
              className="rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container px-3 py-1.5 font-body text-body-sm"
            >
              <option value="">Select language…</option>
              {ALL_LANGS.map((code) => (
                <option key={code} value={code}>
                  {LANGUAGE_LABELS[code]}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!selectedLang || langBusy}
              onClick={() => selectedLang && handleConfirmLanguage(selectedLang)}
              className="px-gutter-md py-1.5 rounded bg-light-primary text-light-on-primary font-label text-label-sm hover:bg-light-secondary disabled:opacity-50"
            >
              {langBusy ? 'Saving…' : 'Confirm'}
            </button>
          </div>
        </div>

        {/* Workspace Grid: Document Card + Suggestions Panel */}
        <div className="w-full grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          {/* Large Document Box matching Stitch editing_page */}
          <article className="lg:col-span-8 w-full rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low p-gutter-xl border border-light-outline-variant dark:border-dark-outline-variant shadow-sm flex flex-col gap-gutter-lg">
            <header className="border-b border-light-outline-variant dark:border-dark-outline-variant pb-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
              <div className="min-w-0">
                <h1 className="font-headline text-headline-md truncate">
                  {doc.original_filename}
                </h1>
                {page && page.rotation !== 0 && (
                  <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Rotated {page.rotation}°
                  </span>
                )}
              </div>

              <div className="inline-flex rounded border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
                <button
                  type="button"
                  onClick={() => setViewMode('text')}
                  className={`px-3 py-1 font-label text-label-sm ${
                    viewMode === 'text'
                      ? 'bg-light-primary text-light-on-primary'
                      : 'bg-light-surface-container-lowest dark:bg-dark-surface-container'
                  }`}
                >
                  Text View
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode('pdf')}
                  className={`px-3 py-1 font-label text-label-sm ${
                    viewMode === 'pdf'
                      ? 'bg-light-primary text-light-on-primary'
                      : 'bg-light-surface-container-lowest dark:bg-dark-surface-container'
                  }`}
                >
                  PDF Overlay
                </button>
              </div>
            </header>

            {loadingPage ? (
              <div className="py-12 text-center font-body text-body-md text-light-on-surface-variant">
                Loading page {pageNumber}...
              </div>
            ) : viewMode === 'pdf' ? (
              <PdfPageViewer
                pdfUrl={api.getDocumentFileUrl(doc.id)}
                pageNumber={pageNumber}
                suggestions={suggestions}
                activeSuggestionId={activeId}
                onSelectSuggestion={(id) => {
                  setActiveId(id);
                  setEditingText(null);
                }}
              />
            ) : (
              <div className="indic-text whitespace-pre-wrap font-body text-body-lg max-w-prose">
                {page?.extracted_text ? (
                  segments.map((seg, i) => {
                    if (seg.kind === 'text' || !seg.suggestion) {
                      return <React.Fragment key={i}>{seg.text}</React.Fragment>;
                    }
                    const s = seg.suggestion;
                    const isActive = s.id === activeId;
                    const cls =
                      s.decision === 'accepted' || s.decision === 'edited'
                        ? 'bg-light-secondary-container/70 text-light-on-surface px-1 rounded-sm border-b-2 border-light-primary'
                        : s.decision === 'dismissed'
                          ? 'opacity-70 px-0.5'
                          : isActive
                            ? 'bg-light-error-container text-light-on-error-container px-1 rounded-sm underline decoration-2 decoration-light-error ring-2 ring-light-error/60'
                            : 'bg-light-error-container/75 text-light-on-error-container px-1 rounded-sm underline decoration-light-error';
                    return (
                      <mark
                        key={s.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => {
                          setActiveId(s.id);
                          setEditingText(null);
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            setActiveId(s.id);
                            setEditingText(null);
                          }
                        }}
                        className={`cursor-pointer ${cls}`}
                      >
                        {seg.text}
                      </mark>
                    );
                  })
                ) : (
                  <p className="text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    No selectable text was found on this page, and OCR could not extract text (check Tesseract availability).
                  </p>
                )}
              </div>
            )}

            {/* Active Suggestion Bar matching Stitch editing_page */}
            {activeSuggestion && (
              <footer className="border-t border-light-outline-variant dark:border-dark-outline-variant pt-gutter-md flex flex-col gap-gutter-sm">
                <div className="flex flex-wrap items-center justify-between gap-gutter-md">
                  <div className="flex flex-col gap-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-gutter-xs">
                      <span className="px-2 py-0.5 rounded bg-light-surface-container-high dark:bg-dark-surface-container-high font-mono text-label-sm uppercase">
                        {activeSuggestion.issue_type}
                      </span>
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Page {activeSuggestion.page_number} · Offset {activeSuggestion.start_offset}–{activeSuggestion.end_offset}
                        {activeSuggestion.confidence !== null && ` · ${Math.round(activeSuggestion.confidence * 100)}% conf.`}
                      </span>
                    </div>
                    <span className="font-body text-body-md indic-text">
                      Replace <code className="px-1 rounded bg-light-error-container text-light-on-error-container">"{activeSuggestion.original_text}"</code> with{' '}
                      <code className="px-1 rounded bg-light-secondary-container text-light-on-surface">"{activeSuggestion.proposed_correction}"</code>
                    </span>
                    {activeSuggestion.explanation && (
                      <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {activeSuggestion.explanation}
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-gutter-sm">
                    <button
                      type="button"
                      disabled={busyId === activeSuggestion.id}
                      onClick={() => handleDecision(activeSuggestion, 'accept')}
                      className="px-gutter-md py-1.5 rounded bg-light-primary text-light-on-primary font-label text-label-md hover:bg-light-secondary disabled:opacity-60"
                    >
                      Accept
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setEditingText(
                          activeSuggestion.final_text ?? activeSuggestion.proposed_correction,
                        )
                      }
                      className="px-gutter-md py-1.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md hover:bg-light-surface-container-low"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      disabled={busyId === activeSuggestion.id}
                      onClick={() => handleDecision(activeSuggestion, 'dismiss')}
                      className="px-gutter-md py-1.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md hover:bg-light-surface-container-low disabled:opacity-60"
                    >
                      Dismiss
                    </button>
                  </div>
                </div>

                {editingText !== null && (
                  <div className="flex flex-wrap items-center gap-gutter-sm pt-gutter-xs">
                    <input
                      type="text"
                      value={editingText}
                      onChange={(e) => setEditingText(e.target.value)}
                      className="indic-text flex-1 min-w-[200px] px-3 py-1.5 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container font-body text-body-md"
                    />
                    <button
                      type="button"
                      disabled={busyId === activeSuggestion.id}
                      onClick={() => handleDecision(activeSuggestion, 'edit', editingText)}
                      className="px-gutter-md py-1.5 rounded bg-light-primary text-light-on-primary font-label text-label-sm"
                    >
                      Save edit
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingText(null)}
                      className="px-gutter-sm py-1.5 rounded border border-light-outline-variant font-label text-label-sm"
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </footer>
            )}
          </article>

          {/* Right Panel: Suggestions List & Honest Checker Status */}
          <aside className="lg:col-span-4 w-full rounded-lg bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
            <div className="flex items-center justify-between">
              <h2 className="font-title text-title-md">Suggestions</h2>
              <span className="font-label text-label-sm tabular-nums text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {suggestions.length} total
              </span>
            </div>

            {suggestions.length === 0 ? (
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                No issues flagged on this page by the currently available checkers.
              </p>
            ) : (
              <ul className="flex flex-col gap-gutter-sm max-h-[420px] overflow-y-auto pr-1">
                {suggestions.map((s) => {
                  const selected = s.id === activeId;
                  return (
                    <li key={s.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setActiveId(s.id);
                          setEditingText(null);
                        }}
                        className={[
                          'w-full text-left p-gutter-sm rounded border transition-colors flex flex-col gap-1',
                          selected
                            ? 'bg-light-surface-container-lowest dark:bg-dark-surface-container border-light-primary ring-1 ring-light-primary'
                            : 'bg-light-surface-container-lowest/80 dark:bg-dark-surface-container/80 border-light-outline-variant dark:border-dark-outline-variant',
                        ].join(' ')}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-label-sm uppercase text-light-primary dark:text-dark-primary">
                            {s.issue_type}
                          </span>
                          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {s.decision}
                          </span>
                        </div>
                        <span className="indic-text font-body text-body-sm">
                          <span className="line-through opacity-75">"{s.original_text}"</span>
                          {' → '}
                          <span className="font-medium">"{s.final_text ?? s.proposed_correction}"</span>
                        </span>
                        <span className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          {s.language_code} · p.{s.page_number} · [{s.start_offset},{s.end_offset})
                          {s.bounding_boxes ? ' · bbox ✓' : ' · text-only'}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}

            {/* Honest Checker Notes */}
            <div className="border-t border-light-outline-variant dark:border-dark-outline-variant pt-gutter-sm flex flex-col gap-1">
              <span className="font-label text-label-sm">Active checks & limits</span>
              {doc.check_notes.map((n, idx) => (
                <p key={idx} className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  • {n}
                </p>
              ))}
              {langCaps && (
                <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  • Terminology rules: {langCaps.terminology.reason}
                </p>
              )}
            </div>
          </aside>
        </div>

        {/* Centered Page Controls: Previous | Page Rectangle | Next matching Stitch editing_page */}
        <div className="flex items-center justify-center gap-gutter-md">
          <button
            type="button"
            disabled={pageNumber <= 1}
            onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
            className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low disabled:opacity-50"
          >
            <span>Previous</span>
          </button>

          <div className="px-gutter-lg py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-center">
            <span className="font-label text-label-sm tabular-nums">
              Page {pageNumber} of {totalPages}
            </span>
          </div>

          <button
            type="button"
            disabled={pageNumber >= totalPages}
            onClick={() => setPageNumber((p) => Math.min(totalPages, p + 1))}
            className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-2.5 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low disabled:opacity-50"
          >
            <span>Next</span>
          </button>
        </div>
      </main>

      <ExportModal
        open={exportOpen}
        document={doc}
        currentPagePreviewText={previewText}
        currentPageNumber={pageNumber}
        onClose={() => setExportOpen(false)}
      />
    </div>
  );
};
