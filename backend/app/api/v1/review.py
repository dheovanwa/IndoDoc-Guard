from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import AuditLog, DocumentJob, JobStatus
from app.db.session import get_db
from app.schemas.api import DocumentJobResponse, ReviewActionRequest

router = APIRouter(prefix="/api/v1/review", tags=["review"])


@router.get("/queue", response_model=list[DocumentJobResponse])
def get_review_queue(
    status: str = Query(default="NEEDS_REVIEW"),
    db: Session = Depends(get_db),
) -> list[DocumentJob]:
    stmt = select(DocumentJob).options(selectinload(DocumentJob.audit_logs))
    if status.upper() != "ALL":
        try:
            job_status = JobStatus(status.upper())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid job status: {status}") from exc
        stmt = stmt.where(DocumentJob.status == job_status)

    stmt = stmt.order_by(DocumentJob.created_at.desc())
    return list(db.execute(stmt).scalars().all())


@router.get("/{job_id}", response_model=DocumentJobResponse)
def get_review_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> DocumentJob:
    stmt = (
        select(DocumentJob)
        .options(selectinload(DocumentJob.audit_logs))
        .where(DocumentJob.id == job_id)
    )
    job = db.execute(stmt).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.patch("/{job_id}", response_model=DocumentJobResponse)
def review_job(
    job_id: uuid.UUID,
    payload: ReviewActionRequest,
    db: Session = Depends(get_db),
) -> DocumentJob:
    stmt = (
        select(DocumentJob)
        .options(selectinload(DocumentJob.audit_logs))
        .where(DocumentJob.id == job_id)
    )
    job = db.execute(stmt).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    job.status = JobStatus.HUMAN_APPROVED if payload.action == "APPROVE" else JobStatus.HUMAN_REJECTED
    if payload.reviewed_json is not None:
        job.reviewed_json = payload.reviewed_json
    if payload.reviewer_notes is not None:
        job.reviewer_notes = payload.reviewer_notes
    job.reviewed_at = datetime.now(timezone.utc)

    job.audit_logs.append(
        AuditLog(
            event_type="HUMAN_REVIEWED",
            event_metadata={
                "action": payload.action,
                "new_status": job.status.value,
                "has_reviewed_json": payload.reviewed_json is not None,
            },
        )
    )

    db.commit()
    db.refresh(job)
    return job
