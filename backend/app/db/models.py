from datetime import datetime
from enum import Enum
import uuid

from sqlalchemy import DateTime, Enum as SAEnum, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class DocType(str, Enum):
    KTP = "KTP"
    NPWP = "NPWP"
    FAKTUR_PAJAK = "FAKTUR_PAJAK"
    VENDOR_INVOICE = "VENDOR_INVOICE"
    UNKNOWN = "UNKNOWN"


class JobStatus(str, Enum):
    AUTO_APPROVED = "AUTO_APPROVED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    HUMAN_APPROVED = "HUMAN_APPROVED"
    HUMAN_REJECTED = "HUMAN_REJECTED"


class DocumentJob(Base):
    __tablename__ = "document_jobs"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doc_type: Mapped[DocType] = mapped_column(
        SAEnum(DocType, name="doc_type_enum"),
        nullable=False,
        default=DocType.UNKNOWN,
    )
    status: Mapped[JobStatus] = mapped_column(
        SAEnum(JobStatus, name="job_status_enum"),
        nullable=False,
        default=JobStatus.NEEDS_REVIEW,
        index=True,
    )
    ocr_mean_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    blur_score: Mapped[float] = mapped_column(Float, nullable=False)
    skew_angle: Mapped[float] = mapped_column(Float, nullable=False)
    redacted_text: Mapped[str] = mapped_column(Text, nullable=False)
    redacted_ocr_lines: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list)
    pii_entities_detected: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    extracted_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    validation_results: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list)
    triage_reasons: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    reviewed_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    langfuse_trace_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    processing_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("document_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    event_metadata: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    job: Mapped["DocumentJob"] = relationship(back_populates="audit_logs")
