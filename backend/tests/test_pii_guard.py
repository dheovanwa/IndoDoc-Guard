import ast
import json
from pathlib import Path

from app.core.ocr import OCRLine, OCRResult
from app.core.pii_guard import (
    PIIGuardResult,
    get_pii_analyzer,
    redact_ocr_lines,
    validate_nik,
    validate_npwp,
)


def _make_ocr_result(lines: list[str]) -> OCRResult:
    ocr_lines = [
        OCRLine(
            line_no=idx,
            text=text,
            confidence=0.92,
            bbox=[[10.0, float(idx * 20)], [200.0, float(idx * 20)], [200.0, float(idx * 20 + 15)], [10.0, float(idx * 20 + 15)]],
        )
        for idx, text in enumerate(lines, start=1)
    ]
    return OCRResult(
        lines=ocr_lines,
        full_text="\n".join(lines),
        ocr_mean_confidence=0.92,
    )


def _assert_zero_leakage(result: PIIGuardResult, forbidden_substrings: list[str]) -> None:
    haystacks = [
        result.redacted_text,
        *(line.text for line in result.redacted_ocr_lines),
        json.dumps(result.pii_entities_detected),
        json.dumps([v.model_dump() for v in result.local_validations]),
    ]
    for raw_pii in forbidden_substrings:
        for haystack in haystacks:
            assert raw_pii not in haystack, f"PII leaked: {raw_pii!r} found in {haystack!r}"


def test_analyzer_singleton_reuses_instance() -> None:
    assert get_pii_analyzer() is get_pii_analyzer()


def test_pii_core_modules_have_no_fastapi_or_sqlalchemy_imports() -> None:
    core_dir = Path(__file__).resolve().parents[1] / "app" / "core"
    for filename in ("pii_recognizers.py", "pii_guard.py"):
        tree = ast.parse((core_dir / filename).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in {"fastapi", "sqlalchemy"}
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in {"fastapi", "sqlalchemy"}


def test_validate_nik_male_and_female_and_invalid_cases() -> None:
    male = validate_nik("3273011508950001", placeholder="<ID_NIK_1>")
    assert male.passed is True
    assert male.metadata["gender"] == "MALE"
    assert "3273011508950001" not in male.detail
    assert "3273011508950001" not in json.dumps(male.metadata)

    female = validate_nik("3273015508950001", placeholder="<ID_NIK_2>")
    assert female.passed is True
    assert female.metadata["gender"] == "FEMALE"
    assert "3273015508950001" not in female.detail

    bad_prov = validate_nik("9973011508950001")
    assert bad_prov.passed is False
    assert "9973011508950001" not in bad_prov.detail

    bad_date = validate_nik("3273013213950001")
    assert bad_date.passed is False

    bad_feb29 = validate_nik("3273012902950001")
    assert bad_feb29.passed is False

    bad_seq = validate_nik("3273011508950000")
    assert bad_seq.passed is False

    bad_len = validate_nik("32730115089500")
    assert bad_len.passed is False


def test_validate_npwp_15_16_and_invalid_cases() -> None:
    npwp15_punct = validate_npwp("01.234.567.8-901.000", placeholder="<ID_NPWP_1>")
    assert npwp15_punct.passed is True
    assert npwp15_punct.metadata["format"] == "NPWP_15"
    assert "01.234.567.8-901.000" not in npwp15_punct.detail
    assert "012345678901000" not in json.dumps(npwp15_punct.metadata)

    npwp15_plain = validate_npwp("012345678901234")
    assert npwp15_plain.passed is True
    assert npwp15_plain.metadata["format"] == "NPWP_15"

    npwp16 = validate_npwp("3273011508950001")
    assert npwp16.passed is True
    assert npwp16.metadata["format"] == "NPWP_16"

    assert validate_npwp("1234567890").passed is False
    assert validate_npwp("00.000.000.0-000.000").passed is False


def test_ktp_redaction_with_ocr_typos_has_zero_leakage() -> None:
    ocr = _make_ocr_result(
        [
            "NIK : 3273011508950001",
            "Narna : BUDI SANTOSO",
            "Ternpat/Tgl Lahir : BANDUNG, 15-08-1995",
            "Alarnat : JL MERDEKA NO 10",
            "RT/RW : 003/005",
            "Kel/Desa : CITARUM",
            "Kecarnatan : BANDUNG WETAN",
            "Hubungi Andi Wijaya di +62 812-3456-7890",
        ]
    )

    result = redact_ocr_lines(ocr)

    _assert_zero_leakage(
        result,
        [
            "3273011508950001",
            "BUDI",
            "SANTOSO",
            "BANDUNG, 15-08-1995",
            "15-08-1995",
            "JL MERDEKA",
            "003/005",
            "CITARUM",
            "BANDUNG WETAN",
            "Andi",
            "Wijaya",
            "0812-3456-7890",
            "812-3456-7890",
        ],
    )

    assert "<ID_NIK_1>" in result.redacted_text
    assert "<ID_NAME_1>" in result.redacted_text
    assert "<ID_DOB_1>" in result.redacted_text
    assert "<ID_ADDRESS_1>" in result.redacted_text
    assert "<ID_PHONE_1>" in result.redacted_text
    assert "<PERSON_1>" in result.redacted_text

    # Structural labels remain intact for LLM context.
    assert "NIK :" in result.redacted_text
    assert "Narna :" in result.redacted_text
    assert "Alarnat :" in result.redacted_text
    assert "RT/RW :" in result.redacted_text

    assert [line.line_no for line in result.redacted_ocr_lines] == list(range(1, 9))
    assert all(line.confidence == 0.92 for line in result.redacted_ocr_lines)
    assert any(
        v.rule_name == "NIK_STRUCTURE" and v.passed and v.metadata.get("placeholder") == "<ID_NIK_1>"
        for v in result.local_validations
    )


def test_next_line_fallback_across_ocr_lines() -> None:
    ocr = _make_ocr_result(
        [
            "Narna :",
            "SITI RAHAYU",
            "Tempat/Tgl Lahir",
            ":",
            "SURABAYA, 20-04-1992",
            "Alarnat :",
            "JL DIPONEGORO NO 88",
        ]
    )

    result = redact_ocr_lines(ocr)

    _assert_zero_leakage(
        result,
        ["SITI", "RAHAYU", "SURABAYA", "20-04-1992", "DIPONEGORO"],
    )
    assert "<ID_NAME_1>" in result.redacted_text
    assert "<ID_DOB_1>" in result.redacted_text
    assert "<ID_ADDRESS_1>" in result.redacted_text


def test_npwp_disambiguation_phone_formats_and_nsfp_not_masked() -> None:
    ocr = _make_ocr_result(
        [
            "NPWP : 01.234.567.8-901.000",
            "NPWP : 3273015508950001",
            "Telp: 0813-9876-5432",
            "WA: 6281234567890",
            "Nomor Seri Faktur Pajak : 010.000-24.12345678",
        ]
    )

    result = redact_ocr_lines(ocr)

    _assert_zero_leakage(
        result,
        [
            "01.234.567.8-901.000",
            "3273015508950001",
            "0813-9876-5432",
            "6281234567890",
        ],
    )
    assert "<ID_NPWP_1>" in result.redacted_text
    assert "<ID_NPWP_2>" in result.redacted_text
    assert "<ID_NIK_" not in result.redacted_text
    assert "<ID_PHONE_1>" in result.redacted_text
    assert "<ID_PHONE_2>" in result.redacted_text
    assert "010.000-24.12345678" in result.redacted_text

    npwp_vals = [v for v in result.local_validations if v.rule_name == "NPWP_FORMAT"]
    assert len(npwp_vals) == 2
    assert all(v.passed for v in npwp_vals)


def test_presidio_person_defense_in_depth() -> None:
    ocr = _make_ocr_result(["Pemohon atas nama John Smith mengajukan faktur"])
    result = redact_ocr_lines(ocr)

    _assert_zero_leakage(result, ["John Smith", "John", "Smith"])
    assert "<PERSON_1>" in result.redacted_text
