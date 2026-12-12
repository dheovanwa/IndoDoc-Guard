from dataclasses import dataclass
import io
import math

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
import pypdfium2 as pdfium

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024
MAX_LONGEST_EDGE = 1600
ALLOWED_MIME_TYPES = frozenset(
    {"image/jpeg", "image/png", "image/webp", "application/pdf"}
)


class PreprocessError(ValueError):
    """Base error for document preprocessing failures."""


class FileTooLargeError(PreprocessError):
    """Raised when input exceeds MAX_FILE_SIZE_BYTES."""


class UnsupportedMediaTypeError(PreprocessError):
    """Raised when input MIME type is not supported."""


class CorruptedFileError(PreprocessError):
    """Raised when image or PDF bytes cannot be decoded."""


@dataclass(frozen=True, slots=True)
class PreprocessedImage:
    image: np.ndarray
    width: int
    height: int
    original_width: int
    original_height: int
    mime_type: str
    blur_score: float
    skew_angle: float


def _detect_mime_type(raw_bytes: bytes, content_type: str | None) -> str:
    if raw_bytes.startswith(b"%PDF-"):
        detected = "application/pdf"
    elif raw_bytes.startswith(b"\xff\xd8\xff"):
        detected = "image/jpeg"
    elif raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "image/png"
    elif len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        detected = "image/webp"
    else:
        raise UnsupportedMediaTypeError("Unsupported or unrecognized file format.")

    if content_type:
        normalized = content_type.split(";", 1)[0].strip().lower()
        if normalized == "image/jpg":
            normalized = "image/jpeg"
        if normalized not in ALLOWED_MIME_TYPES:
            raise UnsupportedMediaTypeError(f"Unsupported content type: {normalized}")

    return detected


def _render_pdf_first_page(raw_bytes: bytes) -> Image.Image:
    pdf = None
    page = None
    bitmap = None
    try:
        pdf = pdfium.PdfDocument(raw_bytes)
        if len(pdf) == 0:
            raise CorruptedFileError("PDF has no pages.")
        page = pdf[0]
        w_pt, h_pt = page.get_size()
        scale = max(0.5, min(200.0 / 72.0, MAX_LONGEST_EDGE / max(w_pt, h_pt, 1.0)))
        bitmap = page.render(scale=scale)
        return bitmap.to_pil().copy()
    except PreprocessError:
        raise
    except Exception as exc:
        raise CorruptedFileError("Failed to render PDF first page.") from exc
    finally:
        if bitmap is not None:
            bitmap.close()
        if page is not None:
            page.close()
        if pdf is not None:
            pdf.close()


def _decode_image(raw_bytes: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            oriented = ImageOps.exif_transpose(img)
            return oriented.copy()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise CorruptedFileError("Failed to decode image bytes.") from exc


def _to_rgb_and_downscale(img: Image.Image) -> tuple[Image.Image, int, int]:
    original_width, original_height = img.size

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        rgb = background
    elif img.mode != "RGB":
        rgb = img.convert("RGB")
    else:
        rgb = img

    longest = max(original_width, original_height)
    if longest > MAX_LONGEST_EDGE:
        ratio = MAX_LONGEST_EDGE / longest
        target_size = (
            max(1, round(original_width * ratio)),
            max(1, round(original_height * ratio)),
        )
        rgb = rgb.resize(target_size, Image.Resampling.LANCZOS)

    return rgb, original_width, original_height


def compute_blur_score(image_bgr: np.ndarray) -> float:
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def compute_skew_angle(image_bgr: np.ndarray) -> float:
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Isotropic dilation connects adjacent characters into line blobs without directional bias.
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    dilated = cv2.dilate(thresh, kernel, iterations=1)

    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    angles: list[float] = []
    for contour in contours:
        rect = cv2.minAreaRect(contour)
        w, h = rect[1]
        max_side = max(w, h)
        min_side = min(w, h)
        if max_side < 20 or min_side <= 0 or (max_side / min_side) < 2.0:
            continue

        pts = cv2.boxPoints(rect)
        # Edge 0->1 vs 1->2; pick the longer edge to get text line orientation.
        edge_a = pts[1] - pts[0]
        edge_b = pts[2] - pts[1]
        dx, dy = edge_a if np.hypot(*edge_a) >= np.hypot(*edge_b) else edge_b
        if dx < 0:
            dx, dy = -dx, -dy

        angle = math.degrees(math.atan2(dy, dx))
        if abs(angle) <= 45.0:
            angles.append(angle)

    if not angles:
        return 0.0
    return float(np.median(angles))


def preprocess_document(raw_bytes: bytes, content_type: str | None = None) -> PreprocessedImage:
    if not raw_bytes:
        raise CorruptedFileError("Empty file payload.")
    if len(raw_bytes) > MAX_FILE_SIZE_BYTES:
        raise FileTooLargeError(f"File exceeds {MAX_FILE_SIZE_BYTES} bytes limit.")

    mime_type = _detect_mime_type(raw_bytes, content_type)
    pil_img = _render_pdf_first_page(raw_bytes) if mime_type == "application/pdf" else _decode_image(raw_bytes)

    rgb_img, original_width, original_height = _to_rgb_and_downscale(pil_img)
    image_bgr = cv2.cvtColor(np.asarray(rgb_img), cv2.COLOR_RGB2BGR)
    height, width = image_bgr.shape[:2]

    return PreprocessedImage(
        image=image_bgr,
        width=width,
        height=height,
        original_width=original_width,
        original_height=original_height,
        mime_type=mime_type,
        blur_score=compute_blur_score(image_bgr),
        skew_angle=compute_skew_angle(image_bgr),
    )
