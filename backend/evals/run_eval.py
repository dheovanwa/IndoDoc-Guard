import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any, Literal

from app.config import settings
from app.core.llm_parser import ParseResult, parse_redacted_document
from app.core.ocr import run_ocr
from app.core.pii_guard import redact_ocr_lines
from app.core.preprocess import preprocess_document
from app.core.triage import evaluate_triage
from app.core.validators import validate_extraction
from app.schemas.documents import ExtractionOutput
from evals.generate_dataset import DEFAULT_DATASET_DIR, generate_dataset
from evals.metrics import (
    EvalSampleResult,
    EvalSummary,
    find_leaked_pii,
    format_markdown_report,
    summarize_eval,
)


def _extract_predicted_fields(output: ExtractionOutput, expected_keys: set[str]) -> dict[str, Any]:
    predicted: dict[str, Any] = {}
    if "doc_type" in expected_keys:
        predicted["doc_type"] = output.doc_type

    section_map = {
        "KTP": output.ktp,
        "NPWP": output.npwp,
        "FAKTUR_PAJAK": output.faktur_pajak,
        "VENDOR_INVOICE": output.vendor_invoice,
    }
    section = section_map.get(output.doc_type)
    if section is not None:
        dumped = section.model_dump()
        for key in expected_keys:
            if key in dumped and dumped[key] is not None:
                predicted[key] = dumped[key]
    return predicted


def run_evaluation(
    dataset_dir: Path = DEFAULT_DATASET_DIR,
    *,
    mode: Literal["offline", "live"] = "offline",
    limit: int | None = None,
) -> tuple[EvalSummary, list[EvalSampleResult]]:
    gt_path = dataset_dir / "ground_truth.json"
    if not gt_path.is_file():
        gt_path = generate_dataset(dataset_dir)

    if mode == "live" and not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY must be set when running evals in --mode live.")

    entries: list[dict[str, Any]] = json.loads(gt_path.read_text(encoding="utf-8"))
    if limit is not None:
        entries = entries[:limit]

    results: list[EvalSampleResult] = []
    for entry in entries:
        raw_bytes: bytes | None = None
        pre = None
        t0 = time.perf_counter()
        try:
            raw_bytes = (dataset_dir / entry["filename"]).read_bytes()
            pre = preprocess_document(raw_bytes, content_type="image/png")
            ocr_result = run_ocr(pre.image)
            pii_result = redact_ocr_lines(ocr_result)
            blur_score = pre.blur_score
            skew_angle = pre.skew_angle
            ocr_conf = ocr_result.ocr_mean_confidence
        finally:
            raw_bytes = None
            pre = None

        leaked = find_leaked_pii(
            entry["forbidden_pii"],
            pii_result.redacted_text,
            [line.text for line in pii_result.redacted_ocr_lines],
        )

        if mode == "offline":
            stub_output = ExtractionOutput.model_validate(entry["stub_extraction"])
            parse_result = ParseResult(
                success=True,
                output=stub_output,
                input_tokens=max(1, len(pii_result.redacted_text) // 4),
                output_tokens=85,
                latency_ms=0,
            )
        else:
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
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        expected_fields: dict[str, Any] = entry["expected_fields"]
        predicted_fields = _extract_predicted_fields(parse_result.output, set(expected_fields.keys()))

        results.append(
            EvalSampleResult(
                sample_id=entry["id"],
                doc_type=entry["doc_type"],
                variant=entry["variant"],
                expected_status=entry["expected_status"],
                predicted_status=triage.status,
                expected_fields=expected_fields,
                predicted_fields=predicted_fields,
                leaked_pii=leaked,
                latency_ms=round(elapsed_ms, 2),
                input_tokens=parse_result.input_tokens,
                output_tokens=parse_result.output_tokens,
            )
        )

    summary = summarize_eval(results, mode=mode)
    return summary, results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run IndoDoc-Guard evaluation harness.")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)

    summary, _ = run_evaluation(args.dataset_dir, mode=args.mode, limit=args.limit)
    print(format_markdown_report(summary))
    return 1 if summary.pii_leakage_rate > 0.0 else 0


if __name__ == "__main__":
    sys.exit(main())
