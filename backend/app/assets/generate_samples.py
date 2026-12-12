from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SAMPLES_DIR = Path(__file__).resolve().parent / "samples"


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def _render_lines(
    lines: list[str],
    *,
    width: int = 1100,
    height: int = 850,
    font_size: int = 28,
    line_gap: int = 20,
    margin_x: int = 60,
    margin_y: int = 50,
) -> Image.Image:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = _load_font(font_size)
    y = margin_y
    for line in lines:
        draw.text((margin_x, y), line, fill=(15, 15, 15), font=font)
        y += font_size + line_gap
    return img


def generate_clean_faktur_pajak(output_path: Path) -> None:
    lines = [
        "FAKTUR PAJAK",
        "Kode dan Nomor Seri Faktur Pajak : 010.000-26.00001234",
        "Pengusaha Kena Pajak",
        "Nama : PT NUSANTARA TEKNOLOGI MAJU",
        "NPWP : 01.234.567.8-901.000",
        "Pembeli Barang Kena Pajak / Penerima Jasa",
        "Nama : PT HARAPAN BANGSA SEJAHTERA",
        "NPWP : 02.345.678.9-012.000",
        "------------------------------------------------------------",
        "1. Jasa Integrasi Sistem Cloud        Rp 12.000.000",
        "------------------------------------------------------------",
        "Harga Jual / Penggantian              : Rp 12.000.000",
        "Dikurangi Potongan Harga              : Rp 0",
        "Dasar Pengenaan Pajak (DPP 11/12)     : Rp 11.000.000",
        "PPN = 12% x DPP Nilai Lain            : Rp 1.320.000",
        "Total Pembayaran                      : Rp 13.320.000",
    ]
    img = _render_lines(lines, width=1100, height=850, font_size=26, line_gap=18)
    img.save(output_path, format="PNG")


def generate_tilted_blurry_ktp(output_path: Path) -> None:
    lines = [
        "PROVINSI JAWA BARAT",
        "KOTA BANDUNG",
        "NIK : 3273011508950001",
        "Nama : BUDI SANTOSO",
        "Tempat/Tgl Lahir : BANDUNG, 15-08-1995",
        "Jenis Kelamin : LAKI-LAKI",
        "Alamat : JL MERDEKA NO 10",
        "RT/RW : 003/005",
        "Kel/Desa : CITARUM",
        "Kecamatan : BANDUNG WETAN",
        "Agama : ISLAM",
        "Kewarganegaraan : WNI",
    ]
    base = _render_lines(lines, width=1000, height=700, font_size=30, line_gap=18, margin_x=50, margin_y=40)
    tilted = base.rotate(14, expand=True, fillcolor=(248, 248, 248))
    arr = np.asarray(tilted)
    blurred = cv2.GaussianBlur(arr, (7, 7), sigmaX=1.6)
    Image.fromarray(blurred).save(output_path, format="PNG")


def generate_mismatched_vendor_invoice(output_path: Path) -> None:
    lines = [
        "VENDOR INVOICE",
        "Invoice Number : INV-2026-088",
        "Invoice Date   : 12-12-2026",
        "Vendor         : PT SINAR KARYA MANDIRI",
        "NPWP           : 03.456.789.0-123.000",
        "------------------------------------------------------------",
        "1. Lisensi Software Enterprise   Qty 1   Rp 5.000.000",
        "2. Layanan Pemeliharaan Tahunan  Qty 1   Rp 3.000.000",
        "------------------------------------------------------------",
        "Subtotal       : Rp 8.000.000",
        "Discount       : Rp 0",
        "PPN 11%        : Rp 880.000",
        "Grand Total    : Rp 9.250.000",
    ]
    img = _render_lines(lines, width=1100, height=850, font_size=26, line_gap=20)
    img.save(output_path, format="PNG")


def generate_all(output_dir: Path = SAMPLES_DIR) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    targets = [
        (output_dir / "clean_faktur_pajak.png", generate_clean_faktur_pajak),
        (output_dir / "tilted_blurry_ktp.png", generate_tilted_blurry_ktp),
        (output_dir / "mismatched_vendor_invoice.png", generate_mismatched_vendor_invoice),
    ]
    for path, fn in targets:
        fn(path)
    return [path for path, _ in targets]


if __name__ == "__main__":
    generated = generate_all()
    for p in generated:
        print(f"Generated: {p}")
