from collections import Counter
import json
from pathlib import Path

from evals.generate_dataset import generate_dataset
from evals.metrics import (
    EvalSampleResult,
    compute_field_f1,
    compute_p95_latency_ms,
    compute_pii_leakage_rate,
    estimate_cost_idr_per_1k,
    find_leaked_pii,
    format_markdown_report,
)
from evals.run_eval import run_evaluation


def test_field_f1_exact_and_partial_match() -> None:
    perfect = compute_field_f1(
        [
            ({"doc_type": "FAKTUR_PAJAK", "ppn": 1100000}, {"doc_type": "FAKTUR_PAJAK", "ppn": 1100000.0}),
            ({"grand_total": 1110000}, {"grand_total": 1110000}),
        ]
    )
    assert perfect.precision == 1.0
    assert perfect.recall == 1.0
    assert perfect.f1 == 1.0

    partial = compute_field_f1(
        [
            ({"a": "X", "b": 100}, {"a": "X", "b": 200, "c": 300}),
        ]
    )
    # 1 TP (a), 2 FP (b=200, c=300), 1 FN (b=100) -> P=1/3, R=1/2, F1=0.4
    assert partial.tp == 1
    assert partial.fp == 2
    assert partial.fn == 1
    assert abs(partial.f1 - 0.4) < 1e-6


def test_pii_leakage_detection_zero_and_nonzero() -> None:
    forbidden = ["3273011508950001", "BUDI SANTOSO"]
    assert find_leaked_pii(forbidden, "NIK : <ID_NIK_1>\nNama : <ID_NAME_1>") == []
    assert find_leaked_pii(forbidden, "NIK : <ID_NIK_1>", ["Nama : BUDI SANTOSO"]) == ["BUDI SANTOSO"]

    clean_res = EvalSampleResult(
        sample_id="s1",
        doc_type="KTP",
        variant="clean",
        expected_status="AUTO_APPROVED",
        predicted_status="AUTO_APPROVED",
        expected_fields={"doc_type": "KTP"},
        predicted_fields={"doc_type": "KTP"},
        leaked_pii=[],
        latency_ms=10.0,
        input_tokens=100,
        output_tokens=50,
    )
    leaked_res = clean_res.model_copy(update={"sample_id": "s2", "leaked_pii": ["BUDI SANTOSO"]})

    rate_zero, count_zero = compute_pii_leakage_rate([clean_res])
    assert rate_zero == 0.0
    assert count_zero == 0

    rate_half, count_half = compute_pii_leakage_rate([clean_res, leaked_res])
    assert rate_half == 0.5
    assert count_half == 1


def test_p95_latency_and_cost_estimation() -> None:
    latencies = [float(i * 10) for i in range(1, 21)]  # 10..200
    assert compute_p95_latency_ms(latencies) == 190.0

    # 1M input ($0.10) + 1M output ($0.40) across 1000 docs => $0.50 * 16000 = Rp 8000 / 1k docs
    cost = estimate_cost_idr_per_1k(
        total_input_tokens=1_000_000,
        total_output_tokens=1_000_000,
        doc_count=1000,
    )
    assert abs(cost - 8000.0) < 1e-6


def test_generate_dataset_creates_24_docs_with_valid_ground_truth(tmp_path: Path) -> None:
    gt_path = generate_dataset(tmp_path)
    assert gt_path.is_file()

    entries = json.loads(gt_path.read_text(encoding="utf-8"))
    assert len(entries) == 24
    counts = Counter(entry["doc_type"] for entry in entries)
    assert counts == {"KTP": 6, "NPWP": 6, "FAKTUR_PAJAK": 6, "VENDOR_INVOICE": 6}

    for entry in entries:
        assert {"id", "filename", "doc_type", "variant", "expected_status", "expected_fields", "forbidden_pii"}.issubset(
            entry.keys()
        )
        assert (tmp_path / entry["filename"]).is_file()


def test_run_eval_offline_zero_pii_leakage(tmp_path: Path) -> None:
    summary, results = run_evaluation(dataset_dir=tmp_path, mode="offline", limit=8)
    assert summary.total_docs == 8
    assert len(results) == 8
    assert summary.pii_leakage_rate == 0.0
    assert summary.leaked_docs == 0
    assert summary.field_f1.f1 > 0.9
    assert summary.triage_accuracy == 1.0

    report = format_markdown_report(summary)
    assert "| Metric |" in report
    assert "0.0%" in report
