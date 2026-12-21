"""Pydantic v2 request and response schemas for ClearDoc API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

LanguageCode = Literal["te", "bn", "hi", "as"]
IssueType = Literal["spelling", "grammar", "punctuation", "terminology", "formatting"]
DecisionType = Literal["pending", "accepted", "edited", "dismissed"]
ActionType = Literal["accept", "edit", "dismiss"]
ExportFormat = Literal["pdf", "txt"]


class SessionResponse(BaseModel):
    authenticated: bool
    auth_mode: str  # "guest" | "google_unconfigured" | etc.
    auth_configured: bool
    display_name: str
    owner_hint: str  # Non-sensitive truncated identifier for UI display only


class GuestSessionRequest(BaseModel):
    display_name: Optional[str] = Field(default="Guest Reviewer", max_length=60)


class DocumentSummary(BaseModel):
    id: str
    original_filename: str
    file_size_bytes: int
    page_count: Optional[int] = None
    processing_status: str
    error_code: Optional[str] = None
    language_code: Optional[str] = None
    language: Optional[str] = None
    language_confidence: Optional[float] = None
    language_source: Optional[str] = None
    language_needs_review: bool
    pending_issues_count: int = 0
    total_issues_count: int = 0
    needs_review_pages_count: int = 0
    created_at: str
    updated_at: str


class DocumentDetail(DocumentSummary):
    mime_type: str
    sha256: str
    delete_after: str
    pending_by_type: Dict[str, int] = Field(default_factory=dict)
    pages: List[Dict[str, Any]] = Field(default_factory=list)
    check_notes: List[str] = Field(default_factory=list)


class LanguageUpdateRequest(BaseModel):
    language_code: LanguageCode
    rerun_checks: bool = True


class BoundingBoxRect(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float


class BoundingBoxes(BaseModel):
    v: int = 1
    page: int
    unit: Literal["normalized"] = "normalized"
    origin: Literal["top-left"] = "top-left"
    rects: List[BoundingBoxRect]


class SuggestionOut(BaseModel):
    id: str
    document_id: str
    page_id: str
    page_number: int
    issue_type: IssueType
    original_text: str
    proposed_correction: str
    final_text: Optional[str] = None
    explanation: Optional[str] = None
    confidence: Optional[float] = None
    language_code: LanguageCode
    start_offset: int
    end_offset: int
    bounding_boxes: Optional[Dict[str, Any]] = None
    decision: DecisionType
    reviewed_at: Optional[str] = None


class PageDetailResponse(BaseModel):
    id: str
    document_id: str
    page_number: int
    extracted_text: str
    reviewed_text: Optional[str] = None
    extraction_method: Optional[str] = None
    ocr_confidence: Optional[float] = None
    needs_review: bool
    width_pt: Optional[float] = None
    height_pt: Optional[float] = None
    rotation: int = 0
    processing_status: str
    suggestions: List[SuggestionOut] = Field(default_factory=list)


class SuggestionDecisionRequest(BaseModel):
    action: ActionType
    new_text: Optional[str] = None
    request_id: UUID

    @model_validator(mode="after")
    def validate_action_payload(self) -> "SuggestionDecisionRequest":
        if self.action == "edit":
            if self.new_text is None:
                raise ValueError("new_text is required when action is 'edit'")
        else:
            if self.new_text is not None:
                raise ValueError("new_text must be null unless action is 'edit'")
        return self


class SuggestionDecisionResponse(BaseModel):
    suggestion: SuggestionOut
    idempotent_replay: bool = False
    event_id: Optional[str] = None


class ExportCreateRequest(BaseModel):
    format: ExportFormat = "pdf"


class ExportItem(BaseModel):
    id: str
    document_id: str
    format: ExportFormat
    status: str
    error_code: Optional[str] = None
    download_url: Optional[str] = None
    expires_at: Optional[int] = None
    created_at: str


class SpeakRequest(BaseModel):
    text: Optional[str] = None
    language_code: Optional[LanguageCode] = None
