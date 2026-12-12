from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.config import settings
from app.core.llm_parser import ParseResult
from app.core.validators import ValidationResult

TriageStatusLiteral = Literal["AUTO_APPROVED", "NEEDS_REVIEW"]

_FINANCIAL_ARITHMETIC_RULES = frozenset(
    {
        "FAKTUR_PPN_ARITHMETIC",
        "FAKTUR_GRAND_TOTAL_ARITHMETIC",
        "INVOICE_LINE_ITEMS_SUM",
        "INVOICE_GRAND_TOTAL_ARITHMETIC",
    }
)


class TriageDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: TriageStatusLiteral
    triage_reasons: list[str]


def evaluate_triage(
    parse_result: ParseResult,
    ocr_mean_confidence: float,
    blur_score: float,
    skew_angle: float,
    validation_results: Sequence[ValidationResult],
    *,
    ocr_confidence_threshold: float | None = None,
    blur_threshold: float | None = None,
    skew_threshold: float | None = None,
) -> TriageDecision:
    ocr_thr = settings.ocr_confidence_threshold if ocr_confidence_threshold is None else ocr_confidence_threshold
    blur_thr = settings.blur_threshold if blur_threshold is None else blur_threshold
    skew_thr = settings.skew_threshold if skew_threshold is None else skew_threshold

    reasons: list[str] = []

    if not parse_result.success:
        reasons.append("LLM_PARSING_FAILED")

    if parse_result.output.doc_type == "UNKNOWN":
        reasons.append("UNKNOWN_DOCUMENT_TYPE")

    if ocr_mean_confidence < ocr_thr:
        reasons.append(f"LOW_OCR_CONFIDENCE ({ocr_mean_confidence:.2f} < {ocr_thr:.2f})")

    if blur_score < blur_thr:
        reasons.append(f"BLURRY_IMAGE (blur_score={blur_score:.1f} < {blur_thr:.1f})")

    if abs(skew_angle) > skew_thr:
        reasons.append(f"EXCESSIVE_SKEW (skew_angle={skew_angle:.1f} deg > {skew_thr:.1f} deg)")

    for item in validation_results:
        if not item.passed:
            reasons.append(f"VALIDATION_FAILED:{item.rule_name}: {item.detail}")

    if parse_result.output.doc_type in ("FAKTUR_PAJAK", "VENDOR_INVOICE"):
        has_financial_check = any(
            item.rule_name in _FINANCIAL_ARITHMETIC_RULES for item in validation_results
        )
        if not has_financial_check:
            reasons.append("MISSING_FINANCIAL_FIELDS")

    status: TriageStatusLiteral = "AUTO_APPROVED" if not reasons else "NEEDS_REVIEW"
    return TriageDecision(status=status, triage_reasons=reasons)
