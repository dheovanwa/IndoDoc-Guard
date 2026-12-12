import ast
import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import pytest

from app.core.ocr import OCRResult, get_ocr_engine, run_ocr
from app.core.preprocess import (
    CorruptedFileError,
    FileTooLargeError,
    UnsupportedMediaTypeError,
    preprocess_document,
)


def _encode_image(img: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _make_text_image(
    width: int = 800,
    height: int = 300,
    lines: tuple[str, ...] = (
        "FAKTUR PAJAK INDONESIA",
        "HARGA JUAL RP 1000000",
        "TOTAL RP 1110000",
    ),
    font_size: int = 36,
) -> Image.Image:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=font_size)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill=(0, 0, 0), font=font)
        y += font_size + 30
    return img


def test_downscale_landscape_over_1600() -> None:
    raw = _encode_image(Image.new("RGB", (2400, 1200), color=(255, 255, 255)))
    result = preprocess_document(raw, content_type="image/png")

    assert result.original_width == 2400
    assert result.original_height == 1200
    assert result.width == 1600
    assert result.height == 800
    assert result.image.shape == (800, 1600, 3)


def test_downscale_portrait_over_1600() -> None:
    raw = _encode_image(Image.new("RGB", (1200, 2400), color=(255, 255, 255)))
    result = preprocess_document(raw, content_type="image/png")

    assert result.width == 800
    assert result.height == 1600
    assert result.image.shape == (1600, 800, 3)


def test_no_upscale_small_image() -> None:
    raw = _encode_image(Image.new("RGB", (600, 400), color=(255, 255, 255)))
    result = preprocess_document(raw, content_type="image/png")

    assert result.width == 600
    assert result.height == 400


def test_exif_auto_orient() -> None:
    img = Image.new("RGB", (400, 200), color=(240, 240, 240))
    exif = Image.Exif()
    exif[274] = 6  # Orientation: Rotate 90 CW
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)

    result = preprocess_document(buf.getvalue(), content_type="image/jpeg")

    assert result.width == 200
    assert result.height == 400


def test_rejects_oversized_file() -> None:
    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 1)
    with pytest.raises(FileTooLargeError):
        preprocess_document(oversized, content_type="image/png")


def test_rejects_unsupported_mime() -> None:
    with pytest.raises(UnsupportedMediaTypeError):
        preprocess_document(b"plain text payload", content_type="text/plain")


def test_rejects_corrupted_image() -> None:
    with pytest.raises(CorruptedFileError):
        preprocess_document(b"\x89PNG\r\n\x1a\ncorrupted-bytes", content_type="image/png")


def test_pdf_renders_first_page_only() -> None:
    page1 = Image.new("RGB", (1000, 500), color=(255, 255, 255))
    page2 = Image.new("RGB", (500, 1000), color=(255, 255, 255))
    buf = io.BytesIO()
    page1.save(buf, format="PDF", save_all=True, append_images=[page2])

    result = preprocess_document(buf.getvalue(), content_type="application/pdf")

    assert result.mime_type == "application/pdf"
    assert result.width > result.height
    assert max(result.width, result.height) <= 1600


def test_blur_score_distinguishes_sharp_and_blurry() -> None:
    sharp_img = _make_text_image()
    sharp_res = preprocess_document(_encode_image(sharp_img), content_type="image/png")

    arr = np.array(sharp_img)
    blurred_arr = cv2.GaussianBlur(arr, (21, 21), 0)
    blurry_res = preprocess_document(
        _encode_image(Image.fromarray(blurred_arr)),
        content_type="image/png",
    )

    assert sharp_res.blur_score > blurry_res.blur_score
    assert sharp_res.blur_score > 100.0
    assert blurry_res.blur_score < 100.0


def test_skew_angle_distinguishes_straight_and_tilted() -> None:
    straight_img = _make_text_image(width=900, height=400)
    straight_res = preprocess_document(_encode_image(straight_img), content_type="image/png")

    tilted_img = straight_img.rotate(15, expand=True, fillcolor=(255, 255, 255))
    tilted_res = preprocess_document(_encode_image(tilted_img), content_type="image/png")

    assert abs(straight_res.skew_angle) < 3.0
    assert abs(tilted_res.skew_angle) > 10.0
    assert abs(abs(tilted_res.skew_angle) - 15.0) < 5.0


def test_ocr_singleton_reuses_instance() -> None:
    assert get_ocr_engine() is get_ocr_engine()


def test_ocr_extracts_ordered_lines_from_synthetic_image() -> None:
    img = _make_text_image(
        width=800,
        height=300,
        lines=("FAKTUR PAJAK", "TOTAL RP 1100000"),
        font_size=44,
    )
    pre = preprocess_document(_encode_image(img), content_type="image/png")
    ocr_res = run_ocr(pre.image)

    assert isinstance(ocr_res, OCRResult)
    assert len(ocr_res.lines) >= 2
    assert [line.line_no for line in ocr_res.lines] == list(range(1, len(ocr_res.lines) + 1))
    assert 0.0 < ocr_res.ocr_mean_confidence <= 1.0
    for line in ocr_res.lines:
        assert len(line.bbox) == 4

    upper_text = ocr_res.full_text.upper()
    assert "FAKTUR" in upper_text
    assert "TOTAL" in upper_text
    assert upper_text.index("FAKTUR") < upper_text.index("TOTAL")


def test_ocr_empty_blank_image() -> None:
    blank = np.full((200, 400, 3), 255, dtype=np.uint8)
    ocr_res = run_ocr(blank)

    assert ocr_res.lines == []
    assert ocr_res.full_text == ""
    assert ocr_res.ocr_mean_confidence == 0.0


def test_core_modules_have_no_fastapi_or_sqlalchemy_imports() -> None:
    core_dir = Path(__file__).resolve().parents[1] / "app" / "core"
    for filename in ("preprocess.py", "ocr.py"):
        tree = ast.parse((core_dir / filename).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in {"fastapi", "sqlalchemy"}
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in {"fastapi", "sqlalchemy"}
