import threading

import numpy as np
from pydantic import BaseModel, ConfigDict
from rapidocr_onnxruntime import RapidOCR

_ocr_lock = threading.Lock()
_ocr_engine: RapidOCR | None = None


class OCRLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    line_no: int
    text: str
    confidence: float
    bbox: list[list[float]]


class OCRResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    lines: list[OCRLine]
    full_text: str
    ocr_mean_confidence: float


def get_ocr_engine() -> RapidOCR:
    global _ocr_engine
    if _ocr_engine is None:
        with _ocr_lock:
            if _ocr_engine is None:
                _ocr_engine = RapidOCR()
    return _ocr_engine


def is_ocr_ready() -> bool:
    return _ocr_engine is not None


def _sort_reading_order(raw_items: list[tuple[list[list[float]], str, float]]) -> list[tuple[list[list[float]], str, float]]:
    if not raw_items:
        return []

    def _metrics(bbox: list[list[float]]) -> tuple[float, float, float]:
        xs = [pt[0] for pt in bbox]
        ys = [pt[1] for pt in bbox]
        return (min(xs), (min(ys) + max(ys)) / 2.0, max(1.0, max(ys) - min(ys)))

    with_metrics = [(item, *_metrics(item[0])) for item in raw_items]
    with_metrics.sort(key=lambda x: x[2])  # initial sort by y_center

    rows: list[list[tuple[tuple[list[list[float]], str, float], float, float, float]]] = []
    for entry in with_metrics:
        _, _, y_center, height = entry
        if rows:
            prev_row = rows[-1]
            row_y = sum(r[2] for r in prev_row) / len(prev_row)
            min_h = min(height, min(r[3] for r in prev_row))
            if abs(y_center - row_y) <= 0.5 * min_h:
                prev_row.append(entry)
                continue
        rows.append([entry])

    ordered: list[tuple[list[list[float]], str, float]] = []
    for row in rows:
        row.sort(key=lambda x: x[1])  # sort left-to-right by x_min
        ordered.extend(entry[0] for entry in row)
    return ordered


def run_ocr(image: np.ndarray) -> OCRResult:
    engine = get_ocr_engine()
    raw_result, _ = engine(image)
    if not raw_result:
        return OCRResult(lines=[], full_text="", ocr_mean_confidence=0.0)

    normalized: list[tuple[list[list[float]], str, float]] = []
    for item in raw_result:
        bbox, text, conf = item[0], str(item[1]).strip(), float(item[2])
        if not text:
            continue
        bbox_floats = [[float(pt[0]), float(pt[1])] for pt in bbox]
        normalized.append((bbox_floats, text, conf))

    if not normalized:
        return OCRResult(lines=[], full_text="", ocr_mean_confidence=0.0)

    ordered = _sort_reading_order(normalized)
    lines = [
        OCRLine(line_no=idx, text=text, confidence=round(conf, 4), bbox=bbox)
        for idx, (bbox, text, conf) in enumerate(ordered, start=1)
    ]
    mean_conf = round(sum(line.confidence for line in lines) / len(lines), 4)
    full_text = "\n".join(line.text for line in lines)
    return OCRResult(lines=lines, full_text=full_text, ocr_mean_confidence=mean_conf)
