import React, { useEffect, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import pdfjsWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import { Suggestion } from '../lib/types';

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfjsWorkerUrl;

interface PdfPageViewerProps {
  pdfUrl: string;
  pageNumber: number;
  suggestions: Suggestion[];
  activeSuggestionId: string | null;
  onSelectSuggestion: (id: string) => void;
}

export const PdfPageViewer: React.FC<PdfPageViewerProps> = ({
  pdfUrl,
  pageNumber,
  suggestions,
  activeSuggestionId,
  onSelectSuggestion,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [viewerSize, setViewerSize] = useState({ width: 0, height: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let renderTask: pdfjsLib.RenderTask | null = null;
    let loadingTask: pdfjsLib.PDFDocumentLoadingTask | null = null;

    async function render() {
      setLoading(true);
      setError(null);
      try {
        loadingTask = pdfjsLib.getDocument({
          url: pdfUrl,
          withCredentials: true,
        });
        const pdf = await loadingTask.promise;
        if (cancelled) return;
        const page = await pdf.getPage(pageNumber);
        if (cancelled) return;

        // Calculate clean scale to fit editorial card width (~760px max)
        const baseViewport = page.getViewport({ scale: 1 });
        const targetWidth = Math.min(760, Math.max(320, baseViewport.width));
        const scale = targetWidth / baseViewport.width;
        const viewport = page.getViewport({ scale });

        const canvas = canvasRef.current;
        if (!canvas) return;
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;

        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

        setViewerSize({ width: viewport.width, height: viewport.height });
        renderTask = page.render({ canvasContext: ctx, viewport });
        await renderTask.promise;
        if (!cancelled) setLoading(false);
      } catch (err: unknown) {
        if (!cancelled) {
          const msg = err instanceof Error ? err.message : 'Unable to render PDF preview.';
          if (!msg.toLowerCase().includes('cancelled')) {
            setError(msg);
          }
          setLoading(false);
        }
      }
    }

    render();
    return () => {
      cancelled = true;
      if (renderTask) {
        try {
          renderTask.cancel();
        } catch {
          // ignore
        }
      }
      if (loadingTask) {
        try {
          loadingTask.destroy();
        } catch {
          // ignore
        }
      }
    };
  }, [pdfUrl, pageNumber]);

  return (
    <div className="w-full flex flex-col items-center gap-gutter-sm overflow-x-auto py-gutter-xs">
      {error && (
        <div className="w-full p-gutter-md rounded bg-light-error-container text-light-on-error-container font-body text-body-sm">
          PDF preview failed: {error}. Switch to Text View to continue reviewing.
        </div>
      )}

      <div
        className="relative rounded border border-light-outline-variant dark:border-dark-outline-variant bg-white shadow-sm"
        style={{
          width: viewerSize.width || 'auto',
          height: viewerSize.height || 'auto',
          minHeight: loading ? 260 : undefined,
        }}
      >
        <canvas ref={canvasRef} className="block rounded" />

        {loading && (
          <div className="absolute inset-0 flex items-center justify-center bg-white/80 text-light-on-surface-variant font-body text-body-sm">
            Rendering page {pageNumber}...
          </div>
        )}

        {/* Normalized 0-1 bounding-box highlights per DB design Section 6 */}
        {!loading &&
          viewerSize.width > 0 &&
          viewerSize.height > 0 &&
          suggestions.map((s) => {
            if (!s.bounding_boxes?.rects?.length) return null;
            const isActive = s.id === activeSuggestionId;
            const isResolved = s.decision === 'accepted' || s.decision === 'edited';
            const isDismissed = s.decision === 'dismissed';
            if (isDismissed && !isActive) return null;

            return s.bounding_boxes.rects.map((r, idx) => {
              const left = r.x0 * viewerSize.width;
              const top = r.y0 * viewerSize.height;
              const width = Math.max(4, (r.x1 - r.x0) * viewerSize.width);
              const height = Math.max(8, (r.y1 - r.y0) * viewerSize.height);
              return (
                <button
                  key={`${s.id}-${idx}`}
                  type="button"
                  onClick={() => onSelectSuggestion(s.id)}
                  title={`${s.issue_type}: "${s.original_text}" → "${s.proposed_correction}"`}
                  aria-label={`Highlight for ${s.issue_type} suggestion`}
                  style={{ left, top, width, height }}
                  className={[
                    'absolute rounded-sm transition-all cursor-pointer border',
                    isResolved
                      ? 'bg-light-primary-container/35 border-light-primary/60'
                      : isActive
                        ? 'bg-light-error-container/60 border-light-error ring-2 ring-light-error'
                        : 'bg-light-error-container/40 border-light-error/70 hover:bg-light-error-container/65',
                  ].join(' ')}
                />
              );
            });
          })}
      </div>
    </div>
  );
};
