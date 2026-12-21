import { Suggestion } from './types';

/**
 * Slice a string by 0-based Unicode code points [start, end), matching Python
 * slicing per ClearDoc Database Design Section 6.
 */
export function codePointSlice(text: string, start: number, end: number): string {
  return Array.from(text).slice(start, end).join('');
}

/**
 * Rebuild reviewed text on the client for instant preview by applying ONLY
 * accepted and edited suggestions from the end backwards.
 */
export function buildReviewedPreviewText(
  extractedText: string,
  suggestions: Suggestion[],
): string {
  const chars = Array.from(extractedText || '');
  const approved = suggestions
    .filter((s) => (s.decision === 'accepted' || s.decision === 'edited') && s.final_text !== null)
    .sort((a, b) => b.start_offset - a.start_offset || b.end_offset - a.end_offset);

  for (const s of approved) {
    if (s.start_offset < 0 || s.end_offset < s.start_offset || s.end_offset > chars.length) {
      continue;
    }
    const replacement = Array.from(s.final_text ?? '');
    chars.splice(s.start_offset, s.end_offset - s.start_offset, ...replacement);
  }
  return chars.join('');
}

export interface TextSegment {
  kind: 'text' | 'suggestion';
  text: string;
  suggestion?: Suggestion;
}

/**
 * Split page extracted_text into plain and highlighted segments using
 * 0-based Unicode code-point offsets.
 */
export function segmentTextWithSuggestions(
  extractedText: string,
  suggestions: Suggestion[],
): TextSegment[] {
  const chars = Array.from(extractedText || '');
  const ordered = [...suggestions].sort(
    (a, b) => a.start_offset - b.start_offset || a.end_offset - b.end_offset,
  );
  const segments: TextSegment[] = [];
  let cursor = 0;

  for (const s of ordered) {
    if (s.start_offset < cursor || s.start_offset > chars.length) {
      continue;
    }
    const safeEnd = Math.min(Math.max(s.end_offset, s.start_offset), chars.length);
    if (s.start_offset > cursor) {
      segments.push({
        kind: 'text',
        text: chars.slice(cursor, s.start_offset).join(''),
      });
    }
    const displayText =
      (s.decision === 'accepted' || s.decision === 'edited') && s.final_text !== null
        ? s.final_text
        : chars.slice(s.start_offset, safeEnd).join('');
    segments.push({
      kind: 'suggestion',
      text: displayText || '␣',
      suggestion: s,
    });
    cursor = safeEnd;
  }

  if (cursor < chars.length) {
    segments.push({
      kind: 'text',
      text: chars.slice(cursor).join(''),
    });
  }
  return segments;
}

export function newUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatRelativeTime(iso: string): string {
  const date = new Date(iso);
  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
  if (Number.isNaN(diffSec) || diffSec < 60) return 'Just now';
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

export function countWords(text: string): number {
  const trimmed = (text || '').trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}
