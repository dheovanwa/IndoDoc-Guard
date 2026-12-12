from dataclasses import dataclass
from pathlib import Path
import time

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.llm_parser import parse_redacted_document
from app.core.ocr import run_ocr
from app.core.pii_guard import redact_ocr_lines
from app.core.preprocess import (
    CorruptedFileError,
    FileTooLargeError,
    UnsupportedMediaTypeError,
    preprocess_document,
)
from app.core.triage import evaluate_triage
from app.core.validators import validate_extraction
from app.db.models import AuditLog, DocType, DocumentJob, JobStatus
from app.db.session import get_db
from app.schemas.api import DocumentJobResponse, SampleItemResponse

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])

_SAMPLES_DIR = Path(__file__).resolve().parents[2] / "assets" / "samples"


@dataclass(frozen=True, slots=True)
class _SampleSpec:
    id: str
    filename: str
    label: str
    description: str
    expected_outcome: str


_SAMPLES: dict[str, _SampleSpec] = {
    "clean_faktur_pajak": _SampleSpec(
        id="clean_faktur_pajak",
        filename="clean_faktur_pajak.png",
        label="Clean Faktur Pajak (Coretax 11/12)",
        description="Faktur Pajak tajam dengan skema PPN 12% DPP Nilai Lain 11/12 yang valid.",
        expected_outcome="AUTO_APPROVED",
    ),
    "tilted_blurry_ktp": _SampleSpec(
        id="tilted_blurry_ktp",
        filename="tilted_blurry_ktp.png",
        label="Tilted & Blurry e-KTP (Synthetic)",
        description="Simulasi e-KTP fiktif miring >12° dan buram dengan redaksi PII aktif.",
        expected_outcome="NEEDS_REVIEW",
    ),
    "mismatched_vendor_invoice": _SampleSpec(
        id="mismatched_vendor_invoice",
        filename="mismatched_vendor_invoice.png",
        label="Mismatched Vendor Invoice",
        description="Vendor Invoice tajam dengan selisih aritmatika Grand Total.",
        expected_outcome="NEEDS_REVIEW",
    ),
}


def _run_extraction_pipeline(
    raw_bytes: bytes | None,
    content_type: str | None,
    source: str,
    db: Session,
) -> DocumentJob:
    start_ts = time.perf_counter()
    pre = None
    try:
        if raw_bytes is None:
            raise CorruptedFileError("Empty file payload.")
        pre = preprocess_document(raw_bytes, content_type=content_type)
        ocr_result = run_ocr(pre.image)
        pii_result = redact_ocr_lines(ocr_result)
        mime_type = pre.mime_type
        blur_score = pre.blur_score
        skew_angle = pre.skew_angle
        ocr_conf = ocr_result.ocr_mean_confidence
    except FileTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UnsupportedMediaTypeError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except CorruptedFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        raw_bytes = None
        pre = None

    parse_result = parse_redacted_document(pii_result.redacted_text)
    validations = validate_extraction(
        parse_result.output,
        local_validations=pii_result.local_validations,
    )
    triage = evaluate_triage(
        parse_result,
        ocr_mean_confidence=ocr_conf,
        blur_score=blur_score,
        skew_angle=skew_angle,
        validation_results=validations,
    )
    processing_ms = int((time.perf_counter() - start_ts) * 1000)

    job = DocumentJob(
        doc_type=DocType(parse_result.output.doc_type),
        status=JobStatus(triage.status),
        ocr_mean_confidence=ocr_conf,
        blur_score=blur_score,
        skew_angle=skew_angle,
        redacted_text=pii_result.redacted_text,
        redacted_ocr_lines=[line.model_dump() for line in pii_result.redacted_ocr_lines],
        pii_entities_detected=pii_result.pii_entities_detected,
        extracted_json=parse_result.output.model_dump(),
        validation_results=[v.model_dump() for v in validations],
        triage_reasons=triage.triage_reasons,
        langfuse_trace_id=parse_result.langfuse_trace_id,
        processing_ms=processing_ms,
    )
    job.audit_logs.extend(
        [
            AuditLog(event_type="UPLOAD_RECEIVED", event_metadata={"source": source, "mime_type": mime_type}),
            AuditLog(event_type="PII_REDACTED", event_metadata={"entities": pii_result.pii_entities_detected}),
            AuditLog(event_type="RAW_FILE_PURGED", event_metadata={"in_memory_only": True}),
            AuditLog(
                event_type="LLM_PARSED",
                event_metadata={
                    "success": parse_result.success,
                    "doc_type": parse_result.output.doc_type,
                    "input_tokens": parse_result.input_tokens,
                    "output_tokens": parse_result.output_tokens,
                },
            ),
            AuditLog(
                event_type="TRIAGED",
                event_metadata={"status": triage.status, "reasons_count": len(triage.triage_reasons)},
            ),
        ]
    )

    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@router.post("/extract", response_model=DocumentJobResponse)
async def extract_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> DocumentJob:
    raw_bytes: bytes | None = None
    try:
        raw_bytes = await file.read()
        return _run_extraction_pipeline(raw_bytes, file.content_type, "upload", db)
    finally:
        raw_bytes = None
        await file.close()


@router.get("/samples", response_model=list[SampleItemResponse])
def list_samples() -> list[SampleItemResponse]:
    return [
        SampleItemResponse(
            id=s.id,
            label=s.label,
            description=s.description,
            expected_outcome=s.expected_outcome,
        )
        for s in _SAMPLES.values()
    ]


@router.post("/samples/{sample_id}/extract", response_model=DocumentJobResponse)
def extract_sample(
    sample_id: str,
    db: Session = Depends(get_db),
) -> DocumentJob:
    spec = _SAMPLES.get(sample_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Sample '{sample_id}' not found.")

    sample_path = _SAMPLES_DIR / spec.filename
    if not sample_path.is_file():
        raise HTTPException(status_code=404, detail=f"Sample asset '{spec.filename}' missing.")

    raw_bytes: bytes | None = None
    try:
        raw_bytes = sample_path.read_bytes()
        return _run_extraction_pipeline(raw_bytes, "image/png", f"sample:{sample_id}", db)
    finally:
        raw_bytes = None
