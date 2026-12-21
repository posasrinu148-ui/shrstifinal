export type LanguageCode = 'te' | 'bn' | 'hi' | 'as';
export type IssueType = 'spelling' | 'grammar' | 'punctuation' | 'terminology' | 'formatting';
export type DecisionType = 'pending' | 'accepted' | 'edited' | 'dismissed';
export type ActionType = 'accept' | 'edit' | 'dismiss';

export const LANGUAGE_LABELS: Record<LanguageCode, string> = {
  te: 'Telugu (తెలుగు)',
  bn: 'Bengali (বাংলা)',
  hi: 'Hindi (हिन्दी)',
  as: 'Assamese (অসমীয়া)',
};

export const LANGUAGE_SHORT: Record<LanguageCode, string> = {
  te: 'Telugu',
  bn: 'Bengali',
  hi: 'Hindi',
  as: 'Assamese',
};

export interface SessionInfo {
  authenticated: boolean;
  auth_mode: string;
  auth_configured: boolean;
  display_name: string;
  owner_hint: string;
}

export interface DocumentSummary {
  id: string;
  original_filename: string;
  file_size_bytes: number;
  page_count: number | null;
  processing_status: 'uploaded' | 'processing' | 'ready' | 'partial' | 'failed';
  error_code: string | null;
  language_code: LanguageCode | null;
  language: string | null;
  language_confidence: number | null;
  language_source: 'model' | 'manual' | null;
  language_needs_review: boolean;
  pending_issues_count: number;
  total_issues_count: number;
  needs_review_pages_count: number;
  created_at: string;
  updated_at: string;
}

export interface PageMeta {
  page_number: number;
  extraction_method: 'embedded_text' | 'ocr' | null;
  ocr_confidence: number | null;
  needs_review: boolean;
  width_pt: number | null;
  height_pt: number | null;
  rotation: number;
  processing_status: string;
  pending_issues_count: number;
  total_issues_count: number;
}

export interface DocumentDetail extends DocumentSummary {
  mime_type: string;
  sha256: string;
  delete_after: string;
  pending_by_type: Record<string, number>;
  pages: PageMeta[];
  check_notes: string[];
}

export interface BoundingBoxRect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface BoundingBoxes {
  v: number;
  page: number;
  unit: 'normalized';
  origin: 'top-left';
  rects: BoundingBoxRect[];
}

export interface Suggestion {
  id: string;
  document_id: string;
  page_id: string;
  page_number: number;
  issue_type: IssueType;
  original_text: string;
  proposed_correction: string;
  final_text: string | null;
  explanation: string | null;
  confidence: number | null;
  language_code: LanguageCode;
  start_offset: number;
  end_offset: number;
  bounding_boxes: BoundingBoxes | null;
  decision: DecisionType;
  reviewed_at: string | null;
}

export interface PageDetail {
  id: string;
  document_id: string;
  page_number: number;
  extracted_text: string;
  reviewed_text: string | null;
  extraction_method: 'embedded_text' | 'ocr' | null;
  ocr_confidence: number | null;
  needs_review: boolean;
  width_pt: number | null;
  height_pt: number | null;
  rotation: number;
  processing_status: string;
  suggestions: Suggestion[];
}

export interface ExportItem {
  id: string;
  document_id: string;
  format: 'pdf' | 'txt';
  status: 'queued' | 'processing' | 'ready' | 'failed';
  error_code: string | null;
  download_url: string | null;
  expires_at: number | null;
  created_at: string;
}

export interface FeatureStatus {
  status: string;
  provider?: string | null;
  reason?: string | null;
  note?: string | null;
  font_file?: string | null;
}

export interface LanguageCapability {
  code: LanguageCode;
  name: string;
  embedded_text_extraction: FeatureStatus;
  ocr: FeatureStatus;
  language_id: FeatureStatus;
  spelling: FeatureStatus;
  grammar: FeatureStatus;
  terminology: FeatureStatus;
  formatting_and_punctuation_hygiene: FeatureStatus;
  read_aloud_server: FeatureStatus;
  pdf_export_font: FeatureStatus;
}

export interface CapabilitiesResponse {
  database_engine: string;
  pymupdf_available: boolean;
  tesseract: {
    available: boolean;
    version: string | null;
    installed_langs: string[];
    reason: string | null;
  };
  language_id: {
    active_backend: string;
    indiclid_available: boolean;
    langdetect_available: boolean;
    confidence_threshold: number;
    note: string;
  };
  tts: {
    provider: string;
    configured: boolean;
    browser_fallback_note: string;
  };
  auth: {
    configured: boolean;
    mode: string;
    google_drive_configured: boolean;
    note: string;
  };
  privacy: {
    external_services_allowed: boolean;
    retention_days: number;
    note: string;
  };
  languages: Record<LanguageCode, LanguageCapability>;
}
