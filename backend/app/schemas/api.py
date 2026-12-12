from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class SampleItemResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    label: str
    description: str
    expected_outcome: str


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    job_id: uuid.UUID
    event_type: str
    metadata: dict[str, Any] = Field(validation_alias="event_metadata")
    created_at: datetime


class DocumentJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    doc_type: str
    status: str
    ocr_mean_confidence: float
    blur_score: float
    skew_angle: float
    redacted_text: str
    redacted_ocr_lines: list[dict[str, Any]]
    pii_entities_detected: dict[str, Any]
    extracted_json: dict[str, Any]
    validation_results: list[dict[str, Any]]
    triage_reasons: list[str]
    reviewed_json: dict[str, Any] | None = None
    reviewer_notes: str | None = None
    langfuse_trace_id: str | None = None
    processing_ms: int
    created_at: datetime
    reviewed_at: datetime | None = None
    audit_logs: list[AuditLogResponse] = Field(default_factory=list)


class ReviewActionRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    action: Literal["APPROVE", "REJECT"]
    reviewed_json: dict[str, Any] | None = None
    reviewer_notes: str | None = None
