import ast
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from app.core.llm_parser import ParseResult, parse_redacted_document
from app.core.pii_guard import validate_nik, validate_npwp
from app.core.validators import (
    ValidationResult,
    validate_extraction,
    validate_faktur_pajak,
    validate_vendor_invoice,
)
from app.schemas.documents import (
    ExtractionOutput,
    FakturPajakData,
    InvoiceLineItem,
    VendorInvoiceData,
)


def test_milestone4_modules_have_no_fastapi_or_sqlalchemy_imports() -> None:
    app_dir = Path(__file__).resolve().parents[1] / "app"
    targets = [
        app_dir / "schemas" / "documents.py",
        app_dir / "core" / "llm_parser.py",
        app_dir / "core" / "validators.py",
    ]
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in {"fastapi", "sqlalchemy"}
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in {"fastapi", "sqlalchemy"}


def test_faktur_pajak_ppn_11_and_12_and_coretax_dpp_11_12() -> None:
    ppn11 = FakturPajakData(
        harga_jual=10_000_000,
        dpp=10_000_000,
        ppn=1_100_000,
        grand_total=11_100_000,
    )
    res11 = {r.rule_name: r for r in validate_faktur_pajak(ppn11)}
    assert res11["FAKTUR_PPN_ARITHMETIC"].passed is True
    assert res11["FAKTUR_PPN_ARITHMETIC"].metadata["tax_scheme"] == "PPN_11"
    assert res11["FAKTUR_GRAND_TOTAL_ARITHMETIC"].passed is True

    ppn12_direct = FakturPajakData(
        harga_jual=10_000_000,
        dpp=10_000_000,
        ppn=1_200_000,
        grand_total=11_200_000,
    )
    res12 = {r.rule_name: r for r in validate_faktur_pajak(ppn12_direct)}
    assert res12["FAKTUR_PPN_ARITHMETIC"].passed is True
    assert res12["FAKTUR_PPN_ARITHMETIC"].metadata["tax_scheme"] == "PPN_12_DIRECT"
    assert res12["FAKTUR_GRAND_TOTAL_ARITHMETIC"].passed is True

    coretax = FakturPajakData(
        harga_jual=12_000_000,
        dpp=11_000_000,
        ppn=1_320_000,
        grand_total=13_320_000,
    )
    res_coretax = {r.rule_name: r for r in validate_faktur_pajak(coretax)}
    assert res_coretax["FAKTUR_PPN_ARITHMETIC"].passed is True
    assert res_coretax["FAKTUR_PPN_ARITHMETIC"].metadata["tax_scheme"] == "PPN_12_DPP_NILAI_LAIN"
    assert res_coretax["FAKTUR_GRAND_TOTAL_ARITHMETIC"].passed is True


def test_faktur_pajak_tolerance_boundary_and_deductions() -> None:
    # +10 and -10 IDR pass
    for ppn in (1_100_010, 1_099_990):
        data = FakturPajakData(harga_jual=10_000_000, dpp=10_000_000, ppn=ppn, grand_total=10_000_000 + ppn)
        res = {r.rule_name: r for r in validate_faktur_pajak(data, tolerance_idr=10.0)}
        assert res["FAKTUR_PPN_ARITHMETIC"].passed is True

    # +11 and -11 IDR fail with expected/got/diff detail
    for ppn in (1_100_011, 1_099_989):
        data = FakturPajakData(harga_jual=10_000_000, dpp=10_000_000, ppn=ppn, grand_total=11_100_000)
        res = {r.rule_name: r for r in validate_faktur_pajak(data, tolerance_idr=10.0)}
        assert res["FAKTUR_PPN_ARITHMETIC"].passed is False
        assert "expected" in res["FAKTUR_PPN_ARITHMETIC"].detail.lower()
        assert "got" in res["FAKTUR_PPN_ARITHMETIC"].detail.lower()

    # Grand total mismatch
    bad_total = FakturPajakData(harga_jual=10_000_000, dpp=10_000_000, ppn=1_100_000, grand_total=11_500_000)
    res_total = {r.rule_name: r for r in validate_faktur_pajak(bad_total)}
    assert res_total["FAKTUR_PPN_ARITHMETIC"].passed is True
    assert res_total["FAKTUR_GRAND_TOTAL_ARITHMETIC"].passed is False

    # Deductions & PPnBM
    with_deductions = FakturPajakData(
        harga_jual=10_500_000,
        potongan_harga=500_000,
        dpp=10_000_000,
        ppn=1_100_000,
        ppnbm=200_000,
        grand_total=11_300_000,
    )
    res_ded = {r.rule_name: r for r in validate_faktur_pajak(with_deductions)}
    assert res_ded["FAKTUR_PPN_ARITHMETIC"].passed is True
    assert res_ded["FAKTUR_GRAND_TOTAL_ARITHMETIC"].passed is True


def test_vendor_invoice_valid_and_mismatched() -> None:
    valid = VendorInvoiceData(
        invoice_number="INV-2026-001",
        line_items=[
            InvoiceLineItem(description="Cloud Hosting", quantity=1, unit_price=600_000, amount=600_000),
            InvoiceLineItem(description="Support", quantity=2, unit_price=200_000, amount=400_000),
        ],
        subtotal=1_000_000,
        discount=50_000,
        tax=104_500,
        grand_total=1_054_505,  # within ±10 tolerance
    )
    res_valid = {r.rule_name: r for r in validate_vendor_invoice(valid, tolerance_idr=10.0)}
    assert res_valid["INVOICE_LINE_ITEMS_SUM"].passed is True
    assert res_valid["INVOICE_GRAND_TOTAL_ARITHMETIC"].passed is True

    mismatched = VendorInvoiceData(
        invoice_number="INV-2026-002",
        line_items=[InvoiceLineItem(description="Item A", amount=1_000_000)],
        subtotal=1_050_000,
        discount=50_000,
        tax=104_500,
        grand_total=1_200_000,
    )
    res_bad = {r.rule_name: r for r in validate_vendor_invoice(mismatched, tolerance_idr=10.0)}
    assert res_bad["INVOICE_LINE_ITEMS_SUM"].passed is False
    assert res_bad["INVOICE_GRAND_TOTAL_ARITHMETIC"].passed is False


def test_validate_extraction_merges_local_nik_npwp_validations() -> None:
    local_vals = [
        validate_nik("3273011508950001", placeholder="<ID_NIK_1>"),
        validate_npwp("01.234.567.8-901.000", placeholder="<ID_NPWP_1>"),
    ]
    extraction = ExtractionOutput(
        doc_type="FAKTUR_PAJAK",
        faktur_pajak=FakturPajakData(
            harga_jual=1_000_000,
            dpp=1_000_000,
            ppn=110_000,
            grand_total=1_110_000,
        ),
    )

    merged = validate_extraction(extraction, local_validations=local_vals)
    rules = {r.rule_name for r in merged}
    assert all(isinstance(r, ValidationResult) for r in merged)
    assert {"NIK_STRUCTURE", "NPWP_FORMAT", "FAKTUR_PPN_ARITHMETIC", "FAKTUR_GRAND_TOTAL_ARITHMETIC"}.issubset(rules)


class _FakeObservation:
    def __init__(self, trace_id: str) -> None:
        self.trace_id = trace_id
        self.updates: list[dict] = []

    def update(self, **kwargs) -> None:
        self.updates.append(kwargs)


class _FakeLangfuseClient:
    def __init__(self, trace_id: str = "trace-abc-123") -> None:
        self.trace_id = trace_id
        self.observations: list[tuple[dict, _FakeObservation]] = []

    @contextmanager
    def start_as_current_observation(self, **kwargs):
        obs = _FakeObservation(self.trace_id)
        self.observations.append((kwargs, obs))
        yield obs

    def get_current_trace_id(self) -> str:
        return self.trace_id


class _FakeGenAIClient:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def test_llm_parser_success_with_langfuse_and_redacted_prompt() -> None:
    expected = ExtractionOutput(
        doc_type="FAKTUR_PAJAK",
        faktur_pajak=FakturPajakData(
            nomor_seri_faktur="010.000-24.12345678",
            nama_pkp="<ID_NAME_1>",
            npwp_pkp="<ID_NPWP_1>",
            harga_jual=1_000_000,
            dpp=1_000_000,
            ppn=110_000,
            grand_total=1_110_000,
        ),
    )
    fake_resp = SimpleNamespace(
        text=expected.model_dump_json(),
        parsed=expected,
        usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=45),
    )
    genai_client = _FakeGenAIClient([fake_resp])
    lf_client = _FakeLangfuseClient(trace_id="lf-trace-001")
    redacted_input = "FAKTUR PAJAK\nNama PKP: <ID_NAME_1>\nNPWP: <ID_NPWP_1>\nHarga Jual: 1000000"

    res = parse_redacted_document(
        redacted_input,
        genai_client=genai_client,
        langfuse_client=lf_client,
        retry_backoff_seconds=0.0,
    )

    assert isinstance(res, ParseResult)
    assert res.success is True
    assert res.error is None
    assert res.output.doc_type == "FAKTUR_PAJAK"
    assert res.output.faktur_pajak is not None
    assert res.output.faktur_pajak.npwp_pkp == "<ID_NPWP_1>"
    assert res.langfuse_trace_id == "lf-trace-001"
    assert res.input_tokens == 120
    assert res.output_tokens == 45
    assert res.latency_ms >= 0
    assert redacted_input in genai_client.calls[0]["contents"]
    assert len(lf_client.observations) == 1
    assert lf_client.observations[0][0]["input"] == {"redacted_text": redacted_input}


def test_llm_parser_retries_once_then_succeeds() -> None:
    expected = ExtractionOutput(doc_type="NPWP")
    good_resp = SimpleNamespace(
        text=expected.model_dump_json(),
        parsed=expected,
        usage_metadata=SimpleNamespace(prompt_token_count=50, candidates_token_count=20),
    )
    genai_client = _FakeGenAIClient([RuntimeError("transient timeout"), good_resp])

    res = parse_redacted_document(
        "NPWP: <ID_NPWP_1>",
        genai_client=genai_client,
        retry_backoff_seconds=0.0,
    )

    assert len(genai_client.calls) == 2
    assert res.success is True
    assert res.output.doc_type == "NPWP"


def test_llm_parser_safe_fallback_after_retries_exhausted() -> None:
    bad_resp = SimpleNamespace(text="not valid json", parsed=None, usage_metadata=None)
    genai_client = _FakeGenAIClient([RuntimeError("api error"), bad_resp])

    res = parse_redacted_document(
        "KTP: <ID_NIK_1>",
        genai_client=genai_client,
        max_retries=1,
        retry_backoff_seconds=0.0,
    )

    assert len(genai_client.calls) == 2
    assert res.success is False
    assert res.error == "LLM_PARSING_FAILED"
    assert res.output.doc_type == "UNKNOWN"
