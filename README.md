# IndoDoc-Guard

REST API dan Review Queue UI untuk ekstraksi dokumen back-office Indonesia (*e-KTP, NPWP, Faktur Pajak, Vendor Invoice*) dengan prinsip *data minimization* **UU PDP**: OCR dan redaksi PII dijalankan **100% secara lokal** sebelum teks ter-redaksi dikirim ke LLM eksternal (`gemini-2.5-flash-lite`), dilengkapi validasi deterministik (struktur NIK/NPWP dan aritmatika PPN 11% / 12% / Coretax DPP Nilai Lain `11/12`), *confidence-based triage*, dan *Human-in-the-Loop (HITL) Review Queue*.

## Arsitektur Pipeline

```text
Upload (JPEG/PNG/WEBP/PDF <= 5 MB, in-memory)
  │
  ▼
[1. Preprocess (Pillow + OpenCV Headless + pypdfium2)]
  ├─ PDF page-1 render, EXIF auto-orient, downscale max 1600px
  └─ Hitung blur_score (Laplacian variance) & skew_angle
  │
  ▼
[2. Local OCR (rapidocr-onnxruntime PP-OCRv4)]
  └─ Baris terurut + confidence per baris
  │
  ▼
[3. UU PDP PII Guardrail (Presidio + en_core_web_sm + Custom ID Recognizers)]
  ├─ Validasi lokal NIK (kode wilayah + DD+40) & NPWP (15/16 digit)
  ├─ Redaksi ke placeholder bertipe (<ID_NIK_1>, <ID_NPWP_1>, <ID_NAME_1>, ...)
  └─ Purge raw bytes di blok `finally` (Zero-Retention, catat RAW_FILE_PURGED)
  │
  ▼
[4. Structured Parsing (Gemini 2.5 Flash-Lite + Langfuse)]
  └─ Hanya menerima `redacted_text` (0% raw PII & 0% raw image ke API eksternal)
  │
  ▼
[5. Deterministic Validators & Triage]
  ├─ Cek PPN 11% / 12% / Coretax 11/12 & Grand Total (± Rp 10)
  └─ AUTO_APPROVED vs NEEDS_REVIEW -> Human Review Queue UI
```

## 2-Minute Recruiter Verification

1. Jalankan backend + PostgreSQL:
   ```bash
   docker compose up -d --build
   ```
   Pastikan `http://localhost:8000/health` mengembalikan `{"status":"ok","database":"ok","ocr_ready":true}`.
2. Jalankan frontend Next.js:
   ```bash
   cd frontend
   cp .env.example .env.local
   npm install && npm run dev
   ```
3. Buka `http://localhost:3000` lalu uji **3 Synthetic Demo Samples** (100% data fiktif):
   - **`clean_faktur_pajak`** → Coretax DPP `11/12` valid, lolos semua aturan → **`AUTO_APPROVED`**.
   - **`tilted_blurry_ktp`** → Blur & miring `>12°`, PII ter-masking (`0.0%` leakage) → **`NEEDS_REVIEW`**.
   - **`mismatched_vendor_invoice`** → Selisih aritmatika Grand Total terdeteksi → **`NEEDS_REVIEW`**.
4. Pindah ke tab **Human Review Queue**, pilih job `NEEDS_REVIEW`, periksa `redacted_ocr_lines` + confidence per baris tanpa foto asli, koreksi JSON, dan klik **Approve** / **Reject**.

## Menjalankan Eval Harness (`evals/`)

```bash
# Offline deterministic benchmark (24 dokumen sintetis)
uv --directory backend run --no-sync python -m evals.run_eval --mode offline

# Live Gemini benchmark (memerlukan GEMINI_API_KEY)
GEMINI_API_KEY=... uv --directory backend run --no-sync python -m evals.run_eval --mode live
```

### Benchmark Results (`mode=offline`, `n=24`)

> Catatan: Angka di bawah dijalankan pada `--mode offline` (real OpenCV/RapidOCR/Presidio/Validators/Triage dengan deterministic stub LLM). Jalankan `--mode live` dengan `GEMINI_API_KEY` aktif untuk benchmark end-to-end LLM.

| Metric | Value |
| :--- | :--- |
| **Field F1** | `1.0000` (P=1.0000, R=1.0000) |
| **PII Leakage Rate** | `0.0%` (0/24 docs) |
| **Triage Accuracy** | `100.0%` |
| **p95 Latency** | `1660.3 ms` (avg `1137.9 ms`) |
| **Estimated Cost** | `Rp 612 / 1.000 docs` |

## Testing & Deployment

- **Backend tests:** `uv --directory backend run --no-sync pytest -v`
- **Backend deploy (Fly.io / Render):** Gunakan [backend/Dockerfile](backend/Dockerfile) (multi-stage build, `rapidocr-onnxruntime` + `opencv-python-headless` + `en_core_web_sm`, target RAM $\le 2$ GB).
- **Frontend deploy (Vercel):** Root directory `frontend/`, set `NEXT_PUBLIC_API_BASE_URL` ke URL backend publik.
