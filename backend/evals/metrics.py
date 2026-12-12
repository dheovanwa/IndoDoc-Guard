from collections.abc import Sequence
import math
from typing import Any

from pydantic import BaseModel, ConfigDict

# Gemini 2.5 Flash-Lite public pricing (USD per 1M tokens) & reference IDR rate.
GEMINI_25_FLASH_LITE_INPUT_USD_PER_1M = 0.10
GEMINI_25_FLASH_LITE_OUTPUT_USD_PER_1M = 0.40
USD_TO_IDR_RATE = 16_000.0


class FieldF1Metrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    precision: float
    recall: float
    f1: float
    tp: int
    fp: int
    fn: int


class EvalSampleResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    sample_id: str
    doc_type: str
    variant: str
    expected_status: str
    predicted_status: str
    expected_fields: dict[str, Any]
    predicted_fields: dict[str, Any]
    leaked_pii: list[str]
    latency_ms: float
    input_tokens: int
    output_tokens: int


class EvalSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_docs: int
    field_f1: FieldF1Metrics
    pii_leakage_rate: float
    leaked_docs: int
    triage_accuracy: float
    p95_latency_ms: float
    avg_latency_ms: float
    estimated_cost_idr_per_1k: float
    total_input_tokens: int
    total_output_tokens: int
    mode: str
    per_doc_type: dict[str, dict[str, Any]]


def _normalize_value(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    if isinstance(value, str):
        return " ".join(value.strip().upper().split())
    return value


def compute_field_f1(
    pairs: Sequence[tuple[dict[str, Any], dict[str, Any]]],
) -> FieldF1Metrics:
    tp = 0
    fp = 0
    fn = 0

    for expected, predicted in pairs:
        exp_keys = {k for k, v in expected.items() if v is not None}
        pred_keys = {k for k, v in predicted.items() if v is not None}

        for key in exp_keys & pred_keys:
            if _normalize_value(expected[key]) == _normalize_value(predicted[key]):
                tp += 1
            else:
                fp += 1
                fn += 1

        fn += len(exp_keys - pred_keys)
        fp += len(pred_keys - exp_keys)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return FieldF1Metrics(
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        tp=tp,
        fp=fp,
        fn=fn,
    )


def find_leaked_pii(
    forbidden_pii: Sequence[str],
    redacted_text: str,
    redacted_ocr_lines: Sequence[str] = (),
) -> list[str]:
    haystack = "\n".join([redacted_text, *redacted_ocr_lines])
    return [token for token in forbidden_pii if token and token in haystack]


def compute_pii_leakage_rate(results: Sequence[EvalSampleResult]) -> tuple[float, int]:
    if not results:
        return 0.0, 0
    leaked_docs = sum(1 for r in results if r.leaked_pii)
    return round(leaked_docs / len(results), 4), leaked_docs


def compute_p95_latency_ms(latencies_ms: Sequence[float]) -> float:
    if not latencies_ms:
        return 0.0
    ordered = sorted(latencies_ms)
    idx = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return round(float(ordered[idx]), 2)


def estimate_cost_idr_per_1k(
    total_input_tokens: int,
    total_output_tokens: int,
    doc_count: int,
    *,
    input_usd_per_1m: float = GEMINI_25_FLASH_LITE_INPUT_USD_PER_1M,
    output_usd_per_1m: float = GEMINI_25_FLASH_LITE_OUTPUT_USD_PER_1M,
    usd_to_idr: float = USD_TO_IDR_RATE,
) -> float:
    if doc_count <= 0:
        return 0.0
    usd_cost = (
        (total_input_tokens / 1_000_000.0) * input_usd_per_1m
        + (total_output_tokens / 1_000_000.0) * output_usd_per_1m
    )
    idr_per_doc = (usd_cost / doc_count) * usd_to_idr
    return round(idr_per_doc * 1000.0, 2)


def summarize_eval(results: Sequence[EvalSampleResult], *, mode: str) -> EvalSummary:
    total = len(results)
    field_f1 = compute_field_f1([(r.expected_fields, r.predicted_fields) for r in results])
    leakage_rate, leaked_docs = compute_pii_leakage_rate(results)
    triage_acc = (
        round(sum(1 for r in results if r.expected_status == r.predicted_status) / total, 4)
        if total
        else 0.0
    )
    latencies = [r.latency_ms for r in results]
    p95_ms = compute_p95_latency_ms(latencies)
    avg_ms = round(sum(latencies) / total, 2) if total else 0.0
    in_tok = sum(r.input_tokens for r in results)
    out_tok = sum(r.output_tokens for r in results)
    cost_1k = estimate_cost_idr_per_1k(in_tok, out_tok, total)

    grouped: dict[str, list[EvalSampleResult]] = {}
    for r in results:
        grouped.setdefault(r.doc_type, []).append(r)

    per_doc_type: dict[str, dict[str, Any]] = {}
    for doc_type, items in sorted(grouped.items()):
        sub_f1 = compute_field_f1([(i.expected_fields, i.predicted_fields) for i in items])
        sub_leak, _ = compute_pii_leakage_rate(items)
        sub_triage = round(
            sum(1 for i in items if i.expected_status == i.predicted_status) / len(items),
            4,
        )
        per_doc_type[doc_type] = {
            "count": len(items),
            "field_f1": sub_f1.f1,
            "pii_leakage_rate": sub_leak,
            "triage_accuracy": sub_triage,
            "p95_latency_ms": compute_p95_latency_ms([i.latency_ms for i in items]),
        }

    return EvalSummary(
        total_docs=total,
        field_f1=field_f1,
        pii_leakage_rate=leakage_rate,
        leaked_docs=leaked_docs,
        triage_accuracy=triage_acc,
        p95_latency_ms=p95_ms,
        avg_latency_ms=avg_ms,
        estimated_cost_idr_per_1k=cost_1k,
        total_input_tokens=in_tok,
        total_output_tokens=out_tok,
        mode=mode,
        per_doc_type=per_doc_type,
    )


def format_markdown_report(summary: EvalSummary) -> str:
    lines = [
        f"### IndoDoc-Guard Eval Summary (`mode={summary.mode}`, `n={summary.total_docs}`)",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| **Field F1** | `{summary.field_f1.f1:.4f}` (P={summary.field_f1.precision:.4f}, R={summary.field_f1.recall:.4f}) |",
        f"| **PII Leakage Rate** | `{summary.pii_leakage_rate * 100:.1f}%` ({summary.leaked_docs}/{summary.total_docs} docs) |",
        f"| **Triage Accuracy** | `{summary.triage_accuracy * 100:.1f}%` |",
        f"| **p95 Latency** | `{summary.p95_latency_ms:.1f} ms` (avg `{summary.avg_latency_ms:.1f} ms`) |",
        f"| **Estimated Cost** | `Rp {summary.estimated_cost_idr_per_1k:,.0f} / 1.000 docs` |",
        "",
        "#### Per Document Type",
        "",
        "| Doc Type | Count | Field F1 | PII Leakage | Triage Acc | p95 Latency |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for doc_type, stats in summary.per_doc_type.items():
        lines.append(
            f"| `{doc_type}` | {stats['count']} | {stats['field_f1']:.4f} | "
            f"{stats['pii_leakage_rate'] * 100:.1f}% | {stats['triage_accuracy'] * 100:.1f}% | "
            f"{stats['p95_latency_ms']:.1f} ms |"
        )
    return "\n".join(lines)
