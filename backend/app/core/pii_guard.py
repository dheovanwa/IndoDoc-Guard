from datetime import date
import re
import threading
from typing import Any

from presidio_analyzer import AnalyzerEngine, RecognizerResult
from presidio_analyzer.nlp_engine import NlpEngineProvider
from pydantic import BaseModel, ConfigDict, Field

from app.core.ocr import OCRResult
from app.core.pii_recognizers import (
    DOCUMENT_LABEL_ALLOWLIST,
    build_indonesian_recognizers,
    has_ktp_label_prefix,
    match_ktp_label_only,
)

_analyzer_lock = threading.Lock()
_analyzer_engine: AnalyzerEngine | None = None

_TARGET_ENTITIES = [
    "ID_NIK",
    "ID_NPWP",
    "ID_PHONE",
    "ID_KTP_LABELLED_PII",
    "PERSON",
]

VALID_PROVINCE_CODES: frozenset[str] = frozenset(
    {
        "11", "12", "13", "14", "15", "16", "17", "18", "19", "21",
        "31", "32", "33", "34", "35", "36",
        "51", "52", "53",
        "61", "62", "63", "64", "65",
        "71", "72", "73", "74", "75", "76",
        "81", "82",
        "91", "92", "93", "94", "95", "96",
    }
)


class RedactedOCRLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    line_no: int
    text: str
    confidence: float


class LocalValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    rule_name: str
    passed: bool
    detail: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class PIIGuardResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    redacted_text: str
    redacted_ocr_lines: list[RedactedOCRLine]
    pii_entities_detected: dict[str, int]
    local_validations: list[LocalValidationResult]


def get_pii_analyzer() -> AnalyzerEngine:
    global _analyzer_engine
    if _analyzer_engine is None:
        with _analyzer_lock:
            if _analyzer_engine is None:
                nlp_cfg = {
                    "nlp_engine_name": "spacy",
                    "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
                }
                nlp_engine = NlpEngineProvider(nlp_configuration=nlp_cfg).create_engine()
                analyzer = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["en"])
                for recognizer in build_indonesian_recognizers():
                    analyzer.registry.add_recognizer(recognizer)
                _analyzer_engine = analyzer
    return _analyzer_engine


def validate_nik(raw_nik: str, placeholder: str | None = None) -> LocalValidationResult:
    cleaned = re.sub(r"[\s\-]", "", raw_nik)
    base_meta: dict[str, Any] = {"placeholder": placeholder} if placeholder else {}

    if not cleaned.isdigit() or len(cleaned) != 16:
        return LocalValidationResult(
            rule_name="NIK_STRUCTURE",
            passed=False,
            detail="NIK must consist of exactly 16 digits.",
            metadata=base_meta,
        )

    prov, kab, kec = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    if prov not in VALID_PROVINCE_CODES or kab == "00" or kec == "00":
        return LocalValidationResult(
            rule_name="NIK_STRUCTURE",
            passed=False,
            detail="NIK contains an invalid Indonesian region code.",
            metadata=base_meta,
        )

    raw_day = int(cleaned[6:8])
    month = int(cleaned[8:10])
    yy = int(cleaned[10:12])
    gender = "FEMALE" if raw_day > 40 else "MALE"
    day = raw_day - 40 if raw_day > 40 else raw_day

    try:
        date(2000 + yy, month, day)
    except ValueError:
        return LocalValidationResult(
            rule_name="NIK_STRUCTURE",
            passed=False,
            detail="NIK contains an invalid birth date.",
            metadata=base_meta,
        )

    if cleaned[12:16] == "0000":
        return LocalValidationResult(
            rule_name="NIK_STRUCTURE",
            passed=False,
            detail="NIK sequence number cannot be 0000.",
            metadata=base_meta,
        )

    return LocalValidationResult(
        rule_name="NIK_STRUCTURE",
        passed=True,
        detail="Valid 16-digit NIK structure.",
        metadata={**base_meta, "gender": gender},
    )


def validate_npwp(raw_npwp: str, placeholder: str | None = None) -> LocalValidationResult:
    cleaned = re.sub(r"[\s.\-]", "", raw_npwp)
    base_meta: dict[str, Any] = {"placeholder": placeholder} if placeholder else {}

    if not cleaned.isdigit() or len(cleaned) not in (15, 16) or set(cleaned) == {"0"}:
        return LocalValidationResult(
            rule_name="NPWP_FORMAT",
            passed=False,
            detail="NPWP must be 15 or 16 non-zero digits.",
            metadata=base_meta,
        )

    fmt = f"NPWP_{len(cleaned)}"
    return LocalValidationResult(
        rule_name="NPWP_FORMAT",
        passed=True,
        detail=f"Valid {len(cleaned)}-digit NPWP format.",
        metadata={**base_meta, "format": fmt},
    )


def _canonical_type(result: RecognizerResult) -> str:
    if result.entity_type == "ID_KTP_LABELLED_PII":
        meta = result.recognition_metadata or {}
        return str(meta.get("subtype", "ID_ADDRESS"))
    return result.entity_type


def _overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _subtract_occupied(
    start: int,
    end: int,
    occupied: list[tuple[int, int]],
    text: str,
) -> list[tuple[int, int]]:
    segments = [(start, end)]
    for occ_start, occ_end in occupied:
        next_segments: list[tuple[int, int]] = []
        for seg_start, seg_end in segments:
            if not _overlaps((seg_start, seg_end), (occ_start, occ_end)):
                next_segments.append((seg_start, seg_end))
                continue
            if seg_start < occ_start:
                next_segments.append((seg_start, occ_start))
            if occ_end < seg_end:
                next_segments.append((occ_end, seg_end))
        segments = next_segments

    trimmed: list[tuple[int, int]] = []
    for seg_start, seg_end in segments:
        while seg_start < seg_end and not text[seg_start].isalnum():
            seg_start += 1
        while seg_end > seg_start and not text[seg_end - 1].isalnum():
            seg_end -= 1
        if seg_end > seg_start:
            trimmed.append((seg_start, seg_end))
    return trimmed


def _select_line_spans(
    text: str,
    raw_results: list[RecognizerResult],
) -> list[tuple[int, int, str]]:
    custom = [r for r in raw_results if r.entity_type != "PERSON"]
    custom.sort(key=lambda r: (-r.score, -(r.end - r.start), r.start))

    selected: list[tuple[int, int, str]] = []
    occupied: list[tuple[int, int]] = []
    for r in custom:
        span = (r.start, r.end)
        if any(_overlaps(span, occ) for occ in occupied):
            continue
        selected.append((r.start, r.end, _canonical_type(r)))
        occupied.append(span)

    colon_pos = text.find(":")
    has_value_after_colon = colon_pos != -1 and any(occ[0] > colon_pos for occ in occupied)

    person_results = [r for r in raw_results if r.entity_type == "PERSON"]
    person_results.sort(key=lambda r: (-r.score, -(r.end - r.start), r.start))
    for r in person_results:
        if has_value_after_colon and r.end <= colon_pos + 1:
            continue
        for seg_start, seg_end in _subtract_occupied(r.start, r.end, occupied, text):
            candidate = text[seg_start:seg_end].strip().lower()
            if not candidate or candidate in DOCUMENT_LABEL_ALLOWLIST:
                continue
            selected.append((seg_start, seg_end, "PERSON"))
            occupied.append((seg_start, seg_end))

    selected.sort(key=lambda item: item[0])
    return selected


def redact_ocr_lines(ocr_result: OCRResult) -> PIIGuardResult:
    analyzer = get_pii_analyzer()
    counters: dict[str, int] = {}
    placeholder_cache: dict[tuple[str, str], str] = {}
    entity_counts: dict[str, int] = {}
    local_validations: list[LocalValidationResult] = []
    validated_placeholders: set[str] = set()

    def _allocate_placeholder(entity_type: str, raw_value: str) -> str:
        norm = " ".join(raw_value.strip().lower().split())
        cache_key = (entity_type, norm)
        if cache_key not in placeholder_cache:
            next_idx = counters.get(entity_type, 0) + 1
            counters[entity_type] = next_idx
            placeholder_cache[cache_key] = f"<{entity_type}_{next_idx}>"
        placeholder = placeholder_cache[cache_key]
        entity_counts[entity_type] = entity_counts.get(entity_type, 0) + 1

        if placeholder not in validated_placeholders:
            if entity_type == "ID_NIK":
                local_validations.append(validate_nik(raw_value, placeholder=placeholder))
                validated_placeholders.add(placeholder)
            elif entity_type == "ID_NPWP":
                local_validations.append(validate_npwp(raw_value, placeholder=placeholder))
                validated_placeholders.add(placeholder)
        return placeholder

    redacted_lines: list[RedactedOCRLine] = []
    pending_fallback_type: str | None = None

    for line in ocr_result.lines:
        text = line.text
        stripped = text.strip()

        if not stripped or all(ch in ":;=-|/\\." for ch in stripped):
            redacted_lines.append(
                RedactedOCRLine(line_no=line.line_no, text=text, confidence=line.confidence)
            )
            continue

        if pending_fallback_type is not None and not has_ktp_label_prefix(text):
            leading_ws_len = len(text) - len(text.lstrip())
            value_part = text[leading_ws_len:].lstrip(":;=- ")
            prefix_end = len(text) - len(value_part) if value_part else leading_ws_len
            raw_val = text[prefix_end:].strip()
            if raw_val:
                placeholder = _allocate_placeholder(pending_fallback_type, raw_val)
                redacted_text_line = f"{text[:prefix_end]}{placeholder}"
            else:
                redacted_text_line = text
            pending_fallback_type = None
            redacted_lines.append(
                RedactedOCRLine(
                    line_no=line.line_no,
                    text=redacted_text_line,
                    confidence=line.confidence,
                )
            )
            continue

        label_only_type = match_ktp_label_only(text)
        if label_only_type is not None:
            pending_fallback_type = label_only_type
            redacted_lines.append(
                RedactedOCRLine(line_no=line.line_no, text=text, confidence=line.confidence)
            )
            continue

        pending_fallback_type = None
        raw_results = analyzer.analyze(text=text, language="en", entities=_TARGET_ENTITIES)
        spans = _select_line_spans(text, raw_results)

        if not spans:
            redacted_lines.append(
                RedactedOCRLine(line_no=line.line_no, text=text, confidence=line.confidence)
            )
            continue

        parts: list[str] = []
        cursor = 0
        for start, end, entity_type in spans:
            if start < cursor:
                continue
            parts.append(text[cursor:start])
            parts.append(_allocate_placeholder(entity_type, text[start:end]))
            cursor = end
        parts.append(text[cursor:])

        redacted_lines.append(
            RedactedOCRLine(
                line_no=line.line_no,
                text="".join(parts),
                confidence=line.confidence,
            )
        )

    return PIIGuardResult(
        redacted_text="\n".join(item.text for item in redacted_lines),
        redacted_ocr_lines=redacted_lines,
        pii_entities_detected=entity_counts,
        local_validations=local_validations,
    )
