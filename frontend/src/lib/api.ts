import {
  ActionType,
  CapabilitiesResponse,
  DocumentDetail,
  DocumentSummary,
  ExportItem,
  LanguageCode,
  PageDetail,
  SessionInfo,
  Suggestion,
} from './types';
import { newUuid } from './unicode';

export const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  (import.meta.env.PROD
    ? '/api'
    : typeof window !== 'undefined'
      ? `${window.location.protocol}//${window.location.hostname}:8000`
      : 'http://127.0.0.1:8000');

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: 'include',
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch {
      // ignore parse errors
    }
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}

export function getAbsoluteUrl(pathOrUrl: string): string {
  if (pathOrUrl.startsWith('http://') || pathOrUrl.startsWith('https://')) {
    return pathOrUrl;
  }
  return `${API_BASE}${pathOrUrl.startsWith('/') ? '' : '/'}${pathOrUrl}`;
}

export const api = {
  getSession: () => request<SessionInfo>('/session'),
  startGuestSession: (displayName: string) =>
    request<SessionInfo>('/session/guest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ display_name: displayName }),
    }),
  logout: () => request<{ status: string }>('/session/logout', { method: 'POST' }),

  getCapabilities: () => request<CapabilitiesResponse>('/capabilities'),

  listDocuments: () => request<DocumentSummary[]>('/documents'),
  getDocument: (id: string) => request<DocumentDetail>(`/documents/${id}`),
  getDocumentFileUrl: (id: string) => `${API_BASE}/documents/${id}/file`,

  uploadDocument: (file: File, idempotencyKey: string = newUuid()) => {
    const form = new FormData();
    form.append('file', file);
    return request<DocumentDetail>('/documents', {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: form,
    });
  },

  deleteDocument: (id: string) =>
    request<{ status: string }>(`/documents/${id}`, { method: 'DELETE' }),

  reprocessDocument: (id: string) =>
    request<DocumentDetail>(`/documents/${id}/process`, { method: 'POST' }),

  updateLanguage: (id: string, languageCode: LanguageCode, rerunChecks = true) =>
    request<DocumentDetail>(`/documents/${id}/language`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ language_code: languageCode, rerun_checks: rerunChecks }),
    }),

  getPage: (documentId: string, pageNumber: number) =>
    request<PageDetail>(`/documents/${documentId}/pages/${pageNumber}`),

  decideSuggestion: (
    suggestionId: string,
    action: ActionType,
    newText: string | null,
    requestId: string = newUuid(),
  ) =>
    request<{ suggestion: Suggestion; idempotent_replay: boolean; event_id: string | null }>(
      `/suggestions/${suggestionId}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action,
          new_text: action === 'edit' ? newText : null,
          request_id: requestId,
        }),
      },
    ),

  createExport: (
    documentId: string,
    format: 'pdf' | 'txt',
    idempotencyKey: string = newUuid(),
  ) =>
    request<ExportItem>(`/documents/${documentId}/exports`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify({ format }),
    }),

  listExports: (documentId: string) => request<ExportItem[]>(`/documents/${documentId}/exports`),

  speakPage: async (
    documentId: string,
    pageNumber: number,
    text: string,
    languageCode: LanguageCode,
  ): Promise<Blob> => {
    const res = await fetch(`${API_BASE}/documents/${documentId}/pages/${pageNumber}/speak`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, language_code: languageCode }),
    });
    if (!res.ok) {
      let detail = `Speech unavailable (${res.status})`;
      try {
        const data = await res.json();
        if (data?.detail) detail = data.detail;
      } catch {
        // ignore
      }
      throw new ApiError(detail, res.status);
    }
    return res.blob();
  },
};
