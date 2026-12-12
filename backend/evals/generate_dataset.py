import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

DEFAULT_DATASET_DIR = Path(__file__).resolve().parent / "dataset"


def _render_doc_image(
    lines: list[str],
    *,
    width: int = 1100,
    height: int = 850,
    font_size: int = 28,
    line_gap: int = 18,
    blur: bool = False,
    tilt_deg: float = 0.0,
) -> Image.Image:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=font_size)
    y = 45
    for line in lines:
        draw.text((55, y), line, fill=(15, 15, 15), font=font)
        y += font_size + line_gap

    if abs(tilt_deg) > 0.0:
        img = img.rotate(tilt_deg, expand=True, fillcolor=(248, 248, 248))

    if blur:
        arr = np.asarray(img)
        blurred = cv2.GaussianBlur(arr, (7, 7), sigmaX=1.6)
        img = Image.fromarray(blurred)

    return img


def _build_specs() -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []

    # 1. KTP (6 variants)
    ktp_cases = [
        ("ktp_01_clean_male", "clean", "3273011508950001", "BUDI SANTOSO", "BANDUNG, 15-08-1995", "JL MERDEKA NO 10", "003/005", "CITARUM", "BANDUNG WETAN", False, 0.0, "AUTO_APPROVED"),
        ("ktp_02_clean_female", "clean_female", "3273015508950002", "SITI RAHAYU", "BANDUNG, 15-08-1995", "JL ASIA AFRIKA NO 22", "001/002", "BRAGA", "SUMUR BANDUNG", False, 0.0, "AUTO_APPROVED"),
        ("ktp_03_blurry", "blurry", "3171011005900003", "AGUS PRATAMA", "JAKARTA, 10-05-1990", "JL SUDIRMAN NO 8", "004/001", "KARET", "SETIABUDI", True, 0.0, "NEEDS_REVIEW"),
        ("ktp_04_tilted", "tilted", "3578012004920004", "DEWI LESTARI", "SURABAYA, 20-04-1992", "JL DIPONEGORO NO 88", "002/006", "DARMO", "WONOKROMO", False, 14.0, "NEEDS_REVIEW"),
        ("ktp_05_tilted_blurry", "tilted_blurry", "3273011203880005", "HENDRA WIJAYA", "BANDUNG, 12-03-1988", "JL DAGO NO 45", "005/003", "LEBAKGEDE", "COBLONG", True, 14.0, "NEEDS_REVIEW"),
        ("ktp_06_invalid_nik", "invalid_nik", "3273013213950006", "RINA KUSUMA", "BANDUNG, 32-13-1995", "JL RIAU NO 15", "002/004", "CIHAPIT", "BANDUNG WETAN", False, 0.0, "NEEDS_REVIEW"),
    ]
    for sample_id, variant, nik, nama, ttl, alamat, rtrw, kel, kec, blur, tilt, exp_status in ktp_cases:
        lines = [
            "PROVINSI JAWA BARAT",
            "KOTA BANDUNG",
            f"NIK : {nik}",
            f"Nama : {nama}",
            f"Tempat/Tgl Lahir : {ttl}",
            f"Alamat : {alamat}",
            f"RT/RW : {rtrw}",
            f"Kel/Desa : {kel}",
            f"Kecamatan : {kec}",
            "Agama : ISLAM",
        ]
        specs.append(
            {
                "id": sample_id,
                "filename": f"{sample_id}.png",
                "doc_type": "KTP",
                "variant": variant,
                "expected_status": exp_status,
                "expected_fields": {"doc_type": "KTP", "agama": "ISLAM"},
                "forbidden_pii": [nik, nama, ttl, alamat, rtrw, kel, kec],
                "stub_extraction": {
                    "doc_type": "KTP",
                    "ktp": {
                        "nik": "<ID_NIK_1>",
                        "nama": "<ID_NAME_1>",
                        "tempat_tgl_lahir": "<ID_DOB_1>",
                        "alamat": "<ID_ADDRESS_1>",
                        "agama": "ISLAM",
                    },
                },
                "_render": {"lines": lines, "width": 1000, "height": 680, "font_size": 30, "blur": blur, "tilt_deg": tilt},
            }
        )

    # 2. NPWP (6 variants)
    npwp_cases = [
        ("npwp_01_clean_15", "clean_15", "01.234.567.8-901.000", "PT NUSANTARA MAJU", "JL GATOT SUBROTO NO 12", "KPP PRATAMA JAKARTA SETIABUDI", False, 0.0, "AUTO_APPROVED"),
        ("npwp_02_clean_16", "clean_16_coretax", "3273011508950001", "ANDI SAPUTRA", "JL PASTEUR NO 55", "KPP PRATAMA BANDUNG CICADAS", False, 0.0, "AUTO_APPROVED"),
        ("npwp_03_clean_15_b", "clean_15", "02.345.678.9-012.000", "CV BINTANG TIMUR", "JL AHMAD YANI NO 99", "KPP PRATAMA SURABAYA GUBENG", False, 0.0, "AUTO_APPROVED"),
        ("npwp_04_blurry", "blurry", "03.456.789.0-123.000", "PT SINAR ABADI", "JL THAMRIN NO 30", "KPP MADYA JAKARTA PUSAT", True, 0.0, "NEEDS_REVIEW"),
        ("npwp_05_tilted", "tilted", "04.567.890.1-234.000", "PT GARUDA KARYA", "JL PEMUDA NO 18", "KPP PRATAMA SEMARANG TIMUR", False, 14.0, "NEEDS_REVIEW"),
        ("npwp_06_tilted_blurry", "tilted_blurry", "05.678.901.2-345.000", "CV MANDIRI JAYA", "JL VETERAN NO 7", "KPP PRATAMA MEDAN BARAT", True, 14.0, "NEEDS_REVIEW"),
    ]
    for sample_id, variant, npwp, nama_wp, alamat, kpp, blur, tilt, exp_status in npwp_cases:
        lines = [
            "KEMENTERIAN KEUANGAN REPUBLIK INDONESIA",
            "DIREKTORAT JENDERAL PAJAK",
            f"NPWP : {npwp}",
            f"Nama : {nama_wp}",
            f"Alamat : {alamat}",
            f"KPP : {kpp}",
        ]
        specs.append(
            {
                "id": sample_id,
                "filename": f"{sample_id}.png",
                "doc_type": "NPWP",
                "variant": variant,
                "expected_status": exp_status,
                "expected_fields": {"doc_type": "NPWP", "kpp": kpp},
                "forbidden_pii": [npwp, nama_wp, alamat],
                "stub_extraction": {
                    "doc_type": "NPWP",
                    "npwp": {
                        "npwp": "<ID_NPWP_1>",
                        "nama_wajib_pajak": "<ID_NAME_1>",
                        "alamat": "<ID_ADDRESS_1>",
                        "kpp": kpp,
                    },
                },
                "_render": {"lines": lines, "width": 1050, "height": 620, "font_size": 28, "blur": blur, "tilt_deg": tilt},
            }
        )

    # 3. FAKTUR_PAJAK (6 variants: PPN 11%, PPN 12%, Coretax 11/12, mismatch, blurry, tilted)
    faktur_cases = [
        ("faktur_01_ppn11", "clean_ppn11", "010.000-26.00001001", "01.234.567.8-901.000", "PT ALPHA SOLUSI", 10_000_000, 10_000_000, 1_100_000, 11_100_000, False, 0.0, "AUTO_APPROVED"),
        ("faktur_02_ppn12", "clean_ppn12_direct", "010.000-26.00001002", "02.345.678.9-012.000", "PT BETA TEKNOLOGI", 10_000_000, 10_000_000, 1_200_000, 11_200_000, False, 0.0, "AUTO_APPROVED"),
        ("faktur_03_coretax", "clean_coretax_11_12", "010.000-26.00001003", "03.456.789.0-123.000", "PT GAMMA DIGITAL", 12_000_000, 11_000_000, 1_320_000, 13_320_000, False, 0.0, "AUTO_APPROVED"),
        ("faktur_04_mismatch", "arithmetic_mismatch", "010.000-26.00001004", "04.567.890.1-234.000", "PT DELTA SISTEM", 10_000_000, 10_000_000, 1_500_000, 11_500_000, False, 0.0, "NEEDS_REVIEW"),
        ("faktur_05_blurry", "blurry", "010.000-26.00001005", "05.678.901.2-345.000", "PT EPSILON DATA", 5_000_000, 5_000_000, 550_000, 5_550_000, True, 0.0, "NEEDS_REVIEW"),
        ("faktur_06_tilted", "tilted", "010.000-26.00001006", "06.789.012.3-456.000", "PT ZETA CLOUD", 8_000_000, 8_000_000, 880_000, 8_880_000, False, 14.0, "NEEDS_REVIEW"),
    ]
    for sample_id, variant, nsfp, npwp_pkp, nama_pkp, hj, dpp, ppn, total, blur, tilt, exp_status in faktur_cases:
        lines = [
            "FAKTUR PAJAK",
            f"Nomor Seri Faktur Pajak : {nsfp}",
            f"Nama : {nama_pkp}",
            f"NPWP : {npwp_pkp}",
            f"Harga Jual : Rp {hj:,.0f}".replace(",", "."),
            f"DPP        : Rp {dpp:,.0f}".replace(",", "."),
            f"PPN        : Rp {ppn:,.0f}".replace(",", "."),
            f"Grand Total: Rp {total:,.0f}".replace(",", "."),
        ]
        specs.append(
            {
                "id": sample_id,
                "filename": f"{sample_id}.png",
                "doc_type": "FAKTUR_PAJAK",
                "variant": variant,
                "expected_status": exp_status,
                "expected_fields": {
                    "doc_type": "FAKTUR_PAJAK",
                    "nomor_seri_faktur": nsfp,
                    "harga_jual": hj,
                    "dpp": dpp,
                    "ppn": ppn,
                    "grand_total": total,
                },
                "forbidden_pii": [npwp_pkp, nama_pkp],
                "stub_extraction": {
                    "doc_type": "FAKTUR_PAJAK",
                    "faktur_pajak": {
                        "nomor_seri_faktur": nsfp,
                        "nama_pkp": "<ID_NAME_1>",
                        "npwp_pkp": "<ID_NPWP_1>",
                        "harga_jual": hj,
                        "dpp": dpp,
                        "ppn": ppn,
                        "grand_total": total,
                    },
                },
                "_render": {"lines": lines, "width": 1100, "height": 700, "font_size": 28, "blur": blur, "tilt_deg": tilt},
            }
        )

    # 4. VENDOR_INVOICE (6 variants)
    invoice_cases = [
        ("inv_01_clean", "clean", "INV-2026-101", "01.234.567.8-901.000", 5_000_000, 0, 550_000, 5_550_000, 5_000_000, False, 0.0, "AUTO_APPROVED"),
        ("inv_02_clean_discount", "clean_with_discount", "INV-2026-102", "02.345.678.9-012.000", 10_000_000, 500_000, 1_045_000, 10_545_000, 10_000_000, False, 0.0, "AUTO_APPROVED"),
        ("inv_03_total_mismatch", "arithmetic_mismatch_total", "INV-2026-103", "03.456.789.0-123.000", 8_000_000, 0, 880_000, 9_250_000, 8_000_000, False, 0.0, "NEEDS_REVIEW"),
        ("inv_04_sub_mismatch", "arithmetic_mismatch_subtotal", "INV-2026-104", "04.567.890.1-234.000", 6_000_000, 0, 660_000, 6_660_000, 5_500_000, False, 0.0, "NEEDS_REVIEW"),
        ("inv_05_blurry", "blurry", "INV-2026-105", "05.678.901.2-345.000", 4_000_000, 0, 440_000, 4_440_000, 4_000_000, True, 0.0, "NEEDS_REVIEW"),
        ("inv_06_tilted", "tilted", "INV-2026-106", "06.789.012.3-456.000", 7_000_000, 0, 770_000, 7_770_000, 7_000_000, False, 14.0, "NEEDS_REVIEW"),
    ]
    for sample_id, variant, inv_no, v_npwp, sub, disc, tax, total, item_amt, blur, tilt, exp_status in invoice_cases:
        lines = [
            "VENDOR INVOICE",
            f"Invoice Number : {inv_no}",
            f"NPWP : {v_npwp}",
            f"1. Jasa Konsultasi IT : Rp {item_amt:,.0f}".replace(",", "."),
            f"Subtotal    : Rp {sub:,.0f}".replace(",", "."),
            f"Discount    : Rp {disc:,.0f}".replace(",", "."),
            f"Tax (PPN)   : Rp {tax:,.0f}".replace(",", "."),
            f"Grand Total : Rp {total:,.0f}".replace(",", "."),
        ]
        specs.append(
            {
                "id": sample_id,
                "filename": f"{sample_id}.png",
                "doc_type": "VENDOR_INVOICE",
                "variant": variant,
                "expected_status": exp_status,
                "expected_fields": {
                    "doc_type": "VENDOR_INVOICE",
                    "invoice_number": inv_no,
                    "subtotal": sub,
                    "discount": disc,
                    "tax": tax,
                    "grand_total": total,
                },
                "forbidden_pii": [v_npwp],
                "stub_extraction": {
                    "doc_type": "VENDOR_INVOICE",
                    "vendor_invoice": {
                        "invoice_number": inv_no,
                        "vendor_npwp": "<ID_NPWP_1>",
                        "line_items": [{"description": "Jasa Konsultasi IT", "amount": item_amt}],
                        "subtotal": sub,
                        "discount": disc,
                        "tax": tax,
                        "grand_total": total,
                    },
                },
                "_render": {"lines": lines, "width": 1100, "height": 700, "font_size": 28, "blur": blur, "tilt_deg": tilt},
            }
        )

    return specs


def generate_dataset(output_dir: Path = DEFAULT_DATASET_DIR) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    specs = _build_specs()
    ground_truth: list[dict[str, Any]] = []

    for spec in specs:
        render_cfg = spec.pop("_render")
        img = _render_doc_image(**render_cfg)
        img.save(output_dir / spec["filename"], format="PNG")
        ground_truth.append(spec)

    gt_path = output_dir / "ground_truth.json"
    gt_path.write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")
    return gt_path


if __name__ == "__main__":
    path = generate_dataset()
    print(f"Generated 24 synthetic eval documents at {path}")
