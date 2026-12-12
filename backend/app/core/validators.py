from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.core.pii_guard import LocalValidationResult
from app.schemas.documents import ExtractionOutput, FakturPajakData, VendorInvoiceData


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    rule_name: str
    passed: bool
    detail: str
    metadata: dict[str, Any] = Field(default_factory=dict)


def merge_local_validations(
    local_validations: Sequence[LocalValidationResult],
) -> list[ValidationResult]:
    return [
        ValidationResult(
            rule_name=item.rule_name,
            passed=item.passed,
            detail=item.detail,
            metadata=dict(item.metadata),
        )
        for item in local_validations
    ]


def _faktur_base_amount(data: FakturPajakData) -> float | None:
    if data.harga_jual is not None:
        return data.harga_jual - data.potongan_harga - data.uang_muka
    return data.dpp


def _check_faktur_ppn(
    data: FakturPajakData,
    base_amount: float,
    tolerance_idr: float,
) -> ValidationResult:
    assert data.ppn is not None
    actual_ppn = data.ppn
    ref_dpp = data.dpp if data.dpp is not None else base_amount

    candidates: list[tuple[str, float]] = []
    # Check Coretax 11/12 DPP Nilai Lain first when DPP matches (11/12) * base_amount.
    if (
        data.harga_jual is not None
        and data.dpp is not None
        and abs(data.dpp - (11.0 / 12.0) * base_amount) <= tolerance_idr
    ):
        candidates.append(("PPN_12_DPP_NILAI_LAIN", 0.12 * data.dpp))
    candidates.append(("PPN_11", 0.11 * ref_dpp))
    candidates.append(("PPN_12_DIRECT", 0.12 * base_amount))
    if not any(name == "PPN_12_DPP_NILAI_LAIN" for name, _ in candidates):
        candidates.append(("PPN_12_DPP_NILAI_LAIN", 0.12 * (11.0 / 12.0) * base_amount))

    for scheme, expected_ppn in candidates:
        diff = abs(actual_ppn - expected_ppn)
        if diff <= tolerance_idr:
            return ValidationResult(
                rule_name="FAKTUR_PPN_ARITHMETIC",
                passed=True,
                detail=f"PPN matches {scheme} within ±Rp {tolerance_idr:g} tolerance.",
                metadata={
                    "tax_scheme": scheme,
                    "expected_ppn": round(expected_ppn, 2),
                    "actual_ppn": actual_ppn,
                    "diff": round(diff, 2),
                    "tolerance_idr": tolerance_idr,
                },
            )

    closest_scheme, closest_expected = min(candidates, key=lambda item: abs(actual_ppn - item[1]))
    diff = abs(actual_ppn - closest_expected)
    return ValidationResult(
        rule_name="FAKTUR_PPN_ARITHMETIC",
        passed=False,
        detail=(
            f"PPN mismatch: expected {closest_expected:,.0f} ({closest_scheme}), "
            f"got {actual_ppn:,.0f} (diff {diff:,.0f}, tolerance ±{tolerance_idr:g})"
        ),
        metadata={
            "tax_scheme": closest_scheme,
            "expected_ppn": round(closest_expected, 2),
            "actual_ppn": actual_ppn,
            "diff": round(diff, 2),
            "tolerance_idr": tolerance_idr,
        },
    )


def validate_faktur_pajak(
    data: FakturPajakData,
    tolerance_idr: float | None = None,
) -> list[ValidationResult]:
    tol = settings.ppn_tolerance_idr if tolerance_idr is None else tolerance_idr
    results: list[ValidationResult] = []
    base_amount = _faktur_base_amount(data)

    if base_amount is not None and data.ppn is not None:
        results.append(_check_faktur_ppn(data, base_amount, tol))

    if base_amount is not None and data.ppn is not None and data.grand_total is not None:
        expected_total = base_amount + data.ppn + data.ppnbm
        diff = abs(data.grand_total - expected_total)
        passed = diff <= tol
        results.append(
            ValidationResult(
                rule_name="FAKTUR_GRAND_TOTAL_ARITHMETIC",
                passed=passed,
                detail=(
                    f"Grand total matches within ±Rp {tol:g}."
                    if passed
                    else (
                        f"Grand total mismatch: expected {expected_total:,.0f}, "
                        f"got {data.grand_total:,.0f} (diff {diff:,.0f}, tolerance ±{tol:g})"
                    )
                ),
                metadata={
                    "expected_total": round(expected_total, 2),
                    "actual_total": data.grand_total,
                    "diff": round(diff, 2),
                    "tolerance_idr": tol,
                },
            )
        )

    return results


def validate_vendor_invoice(
    data: VendorInvoiceData,
    tolerance_idr: float | None = None,
) -> list[ValidationResult]:
    tol = settings.ppn_tolerance_idr if tolerance_idr is None else tolerance_idr
    results: list[ValidationResult] = []

    items_sum = sum(item.amount for item in data.line_items) if data.line_items else None
    if items_sum is not None and data.subtotal is not None:
        diff = abs(data.subtotal - items_sum)
        passed = diff <= tol
        results.append(
            ValidationResult(
                rule_name="INVOICE_LINE_ITEMS_SUM",
                passed=passed,
                detail=(
                    f"Line items sum matches subtotal within ±Rp {tol:g}."
                    if passed
                    else (
                        f"Subtotal mismatch: expected {items_sum:,.0f} from line items, "
                        f"got {data.subtotal:,.0f} (diff {diff:,.0f}, tolerance ±{tol:g})"
                    )
                ),
                metadata={
                    "expected_subtotal": round(items_sum, 2),
                    "actual_subtotal": data.subtotal,
                    "diff": round(diff, 2),
                    "tolerance_idr": tol,
                },
            )
        )

    effective_subtotal = data.subtotal if data.subtotal is not None else items_sum
    if effective_subtotal is not None and data.grand_total is not None:
        expected_total = effective_subtotal - data.discount + data.tax
        diff = abs(data.grand_total - expected_total)
        passed = diff <= tol
        results.append(
            ValidationResult(
                rule_name="INVOICE_GRAND_TOTAL_ARITHMETIC",
                passed=passed,
                detail=(
                    f"Invoice grand total matches within ±Rp {tol:g}."
                    if passed
                    else (
                        f"Grand total mismatch: expected {expected_total:,.0f}, "
                        f"got {data.grand_total:,.0f} (diff {diff:,.0f}, tolerance ±{tol:g})"
                    )
                ),
                metadata={
                    "expected_total": round(expected_total, 2),
                    "actual_total": data.grand_total,
                    "diff": round(diff, 2),
                    "tolerance_idr": tol,
                },
            )
        )

    return results


def validate_extraction(
    extraction: ExtractionOutput,
    local_validations: Sequence[LocalValidationResult] = (),
    tolerance_idr: float | None = None,
) -> list[ValidationResult]:
    results = merge_local_validations(local_validations)

    if extraction.doc_type == "FAKTUR_PAJAK" and extraction.faktur_pajak is not None:
        results.extend(validate_faktur_pajak(extraction.faktur_pajak, tolerance_idr=tolerance_idr))
    elif extraction.doc_type == "VENDOR_INVOICE" and extraction.vendor_invoice is not None:
        results.extend(validate_vendor_invoice(extraction.vendor_invoice, tolerance_idr=tolerance_idr))

    return results
