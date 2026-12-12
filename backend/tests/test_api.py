import ast
import io
import json
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import documents as documents_api
from app.core.llm_parser import ParseResult
from app.core.triage import TriageDecision, evaluate_triage
from app.core.validators import ValidationResult
from app.db.models import Base
from app.db.session import get_db
from app.main import app
from app.schemas.documents import (
    ExtractionOutput,
    FakturPajakData,
    InvoiceLineItem,
    KTPData,
    VendorInvoiceData,
)


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw) -> str:  # type: ignore[no-untyped-def]
    return "JSON"


@pytest.fixture()
def api_client(monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    def _fake_parse(redacted_text: str, **kwargs) -> ParseResult:
        upper = redacted_text.upper()
        if "FAKTUR" in upper:
            return ParseResult(
                success=True,
                output=ExtractionOutput(
                    doc_type="FAKTUR_PAJAK",
                    faktur_pajak=FakturPajakData(
                        nomor_seri_faktur="010.000-26.00001234",
                        nama_pkp="<ID_NAME_1>",
                        npwp_pkp="<ID_NPWP_1>",
                        nama_pembeli="<ID_NAME_2>",
                        npwp_pembeli="<ID_NPWP_2>",
                        harga_jual=12_000_000,
                        dpp=11_000_000,
                        ppn=1_320_000,
                        grand_total=13_320_000,
                    ),
                ),
                langfuse_trace_id="mock-trace-faktur",
                input_tokens=150,
                output_tokens=60,
                latency_ms=12,
            )
        if "NIK" in upper or "KOTA" in upper:
            return ParseResult(
                success=True,
                output=ExtractionOutput(
                    doc_type="KTP",
                    ktp=KTPData(
                        nik="<ID_NIK_1>",
                        nama="<ID_NAME_1>",
                        tempat_tgl_lahir="<ID_DOB_1>",
                        alamat="<ID_ADDRESS_1>",
                    ),
                ),
                langfuse_trace_id="mock-trace-ktp",
                input_tokens=120,
                output_tokens=45,
                latency_ms=10,
            )
        return ParseResult(
            success=True,
            output=ExtractionOutput(
                doc_type="VENDOR_INVOICE",
                vendor_invoice=VendorInvoiceData(
                    invoice_number="INV-2026-088",
                    vendor_npwp="<ID_NPWP_1>",
                    line_items=[
                        InvoiceLineItem(description="Lisensi Software Enterprise", quantity=1, amount=5_000_000),
                        InvoiceLineItem(description="Layanan Pemeliharaan Tahunan", quantity=1, amount=3_000_000),
                    ],
                    subtotal=8_000_000,
                    discount=0.0,
                    tax=880_000,
                    grand_total=9_250_000,
                ),
            ),
            langfuse_trace_id="mock-trace-invoice",
            input_tokens=140,
            output_tokens=55,
            latency_ms=11,
        )

    app.dependency_overrides[get_db] = _override_get_db
    monkeypatch.setattr(documents_api, "parse_redacted_document", _fake_parse)

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)


def test_triage_module_has_no_fastapi_or_sqlalchemy_imports() -> None:
    triage_path = Path(__file__).resolve().parents[1] / "app" / "core" / "triage.py"
    tree = ast.parse(triage_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in {"fastapi", "sqlalchemy"}
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in {"fastapi", "sqlalchemy"}


def test_triage_auto_approved_when_all_checks_pass() -> None:
    parse_res = ParseResult(
        success=True,
        output=ExtractionOutput(
            doc_type="FAKTUR_PAJAK",
            faktur_pajak=FakturPajakData(harga_jual=1_000_000, dpp=1_000_000, ppn=110_000, grand_total=1_110_000),
        ),
    )
    vals = [
        ValidationResult(rule_name="FAKTUR_PPN_ARITHMETIC", passed=True, detail="ok"),
        ValidationResult(rule_name="FAKTUR_GRAND_TOTAL_ARITHMETIC", passed=True, detail="ok"),
    ]
    decision = evaluate_triage(
        parse_res,
        ocr_mean_confidence=0.92,
        blur_score=250.0,
        skew_angle=1.2,
        validation_results=vals,
    )
    assert isinstance(decision, TriageDecision)
    assert decision.status == "AUTO_APPROVED"
    assert decision.triage_reasons == []


def test_triage_escalates_all_failure_conditions() -> None:
    failed_parse = ParseResult(
        success=False,
        output=ExtractionOutput(doc_type="UNKNOWN"),
        error="LLM_PARSING_FAILED",
    )
    vals = [ValidationResult(rule_name="FAKTUR_PPN_ARITHMETIC", passed=False, detail="PPN mismatch")]
    decision = evaluate_triage(
        failed_parse,
        ocr_mean_confidence=0.50,
        blur_score=40.0,
        skew_angle=15.0,
        validation_results=vals,
    )
    assert decision.status == "NEEDS_REVIEW"
    joined = " | ".join(decision.triage_reasons)
    assert "LLM_PARSING_FAILED" in joined
    assert "UNKNOWN_DOCUMENT_TYPE" in joined
    assert "LOW_OCR_CONFIDENCE" in joined
    assert "BLURRY_IMAGE" in joined
    assert "EXCESSIVE_SKEW" in joined
    assert "VALIDATION_FAILED:FAKTUR_PPN_ARITHMETIC" in joined

    missing_fin = ParseResult(
        success=True,
        output=ExtractionOutput(doc_type="FAKTUR_PAJAK", faktur_pajak=FakturPajakData()),
    )
    decision_missing = evaluate_triage(
        missing_fin,
        ocr_mean_confidence=0.95,
        blur_score=300.0,
        skew_angle=0.0,
        validation_results=[],
    )
    assert decision_missing.status == "NEEDS_REVIEW"
    assert "MISSING_FINANCIAL_FIELDS" in decision_missing.triage_reasons


def test_list_samples_returns_three_synthetic_samples(api_client: TestClient) -> None:
    resp = api_client.get("/api/v1/documents/samples")
    assert resp.status_code == 200
    items = resp.json()
    assert [item["id"] for item in items] == [
        "clean_faktur_pajak",
        "tilted_blurry_ktp",
        "mismatched_vendor_invoice",
    ]


def test_extract_three_synthetic_samples_end_to_end(api_client: TestClient) -> None:
    # 1. Clean Faktur Pajak -> AUTO_APPROVED
    r1 = api_client.post("/api/v1/documents/samples/clean_faktur_pajak/extract")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["doc_type"] == "FAKTUR_PAJAK"
    assert d1["status"] == "AUTO_APPROVED"
    assert d1["triage_reasons"] == []
    events1 = [log["event_type"] for log in d1["audit_logs"]]
    assert events1 == ["UPLOAD_RECEIVED", "PII_REDACTED", "RAW_FILE_PURGED", "LLM_PARSED", "TRIAGED"]

    # 2. Tilted & Blurry KTP -> NEEDS_REVIEW with 0% PII leakage
    r2 = api_client.post("/api/v1/documents/samples/tilted_blurry_ktp/extract")
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["doc_type"] == "KTP"
    assert d2["status"] == "NEEDS_REVIEW"
    reasons2 = " | ".join(d2["triage_reasons"])
    assert "BLURRY_IMAGE" in reasons2
    assert "EXCESSIVE_SKEW" in reasons2

    d2_serialized = json.dumps(d2)
    for raw_pii in ("3273011508950001", "BUDI", "SANTOSO", "15-08-1995", "MERDEKA", "003/005", "CITARUM", "BANDUNG WETAN"):
        assert raw_pii not in d2_serialized

    # 3. Mismatched Vendor Invoice -> NEEDS_REVIEW with arithmetic failure
    r3 = api_client.post("/api/v1/documents/samples/mismatched_vendor_invoice/extract")
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["doc_type"] == "VENDOR_INVOICE"
    assert d3["status"] == "NEEDS_REVIEW"
    assert any(not v["passed"] and v["rule_name"] == "INVOICE_GRAND_TOTAL_ARITHMETIC" for v in d3["validation_results"])
    assert any("INVOICE_GRAND_TOTAL_ARITHMETIC" in reason for reason in d3["triage_reasons"])

    # 4. Unknown sample -> 404
    r404 = api_client.post("/api/v1/documents/samples/nonexistent/extract")
    assert r404.status_code == 404


def test_extract_upload_error_handling_and_jpg_alias(api_client: TestClient) -> None:
    corrupt = api_client.post(
        "/api/v1/documents/extract",
        files={"file": ("bad.png", b"\x89PNG\r\n\x1a\nbad", "image/png")},
    )
    assert corrupt.status_code == 400

    unsupported = api_client.post(
        "/api/v1/documents/extract",
        files={"file": ("note.txt", b"hello world", "text/plain")},
    )
    assert unsupported.status_code == 415

    oversized = api_client.post(
        "/api/v1/documents/extract",
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 1), "image/png")},
    )
    assert oversized.status_code == 413

    buf = io.BytesIO()
    Image.new("RGB", (300, 150), color=(255, 255, 255)).save(buf, format="JPEG")
    jpg_ok = api_client.post(
        "/api/v1/documents/extract",
        files={"file": ("doc.jpg", buf.getvalue(), "image/jpg")},
    )
    assert jpg_ok.status_code == 200


def test_review_queue_detail_and_approve_reject_actions(api_client: TestClient) -> None:
    ktp_job = api_client.post("/api/v1/documents/samples/tilted_blurry_ktp/extract").json()
    inv_job = api_client.post("/api/v1/documents/samples/mismatched_vendor_invoice/extract").json()
    faktur_job = api_client.post("/api/v1/documents/samples/clean_faktur_pajak/extract").json()

    queue_resp = api_client.get("/api/v1/review/queue")
    assert queue_resp.status_code == 200
    queue_ids = {item["id"] for item in queue_resp.json()}
    assert {ktp_job["id"], inv_job["id"]}.issubset(queue_ids)
    assert faktur_job["id"] not in queue_ids

    all_resp = api_client.get("/api/v1/review/queue?status=ALL")
    assert all_resp.status_code == 200
    assert len(all_resp.json()) == 3

    detail_resp = api_client.get(f"/api/v1/review/{inv_job['id']}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["audit_logs"]) == 5

    not_found = api_client.get(f"/api/v1/review/{uuid.uuid4()}")
    assert not_found.status_code == 404

    approve_resp = api_client.patch(
        f"/api/v1/review/{inv_job['id']}",
        json={
            "action": "APPROVE",
            "reviewed_json": {"grand_total": 8_880_000},
            "reviewer_notes": "Corrected total per invoice PDF.",
        },
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["status"] == "HUMAN_APPROVED"
    assert approved["reviewed_json"] == {"grand_total": 8_880_000}
    assert approved["reviewer_notes"] == "Corrected total per invoice PDF."
    assert approved["reviewed_at"] is not None
    assert approved["audit_logs"][-1]["event_type"] == "HUMAN_REVIEWED"

    reject_resp = api_client.patch(
        f"/api/v1/review/{ktp_job['id']}",
        json={"action": "REJECT", "reviewer_notes": "Too blurry to verify."},
    )
    assert reject_resp.status_code == 200
    rejected = reject_resp.json()
    assert rejected["status"] == "HUMAN_REJECTED"
    assert rejected["audit_logs"][-1]["event_type"] == "HUMAN_REVIEWED"
