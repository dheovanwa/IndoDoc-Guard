# PLAN.md — IndoDoc-Guard Execution Checklist

Eksekusi setiap task secara berurutan. Selesaikan dan verifikasi tiap task sebelum lanjut ke task berikutnya.

## Milestone 1: Project Scaffolding, Database & Container Base
- [x] **1.1** Inisialisasi struktur direktori `backend/` dan `frontend/` sesuai `SPEC.md`.
- [x] **1.2** Buat `backend/pyproject.toml` berisi dependency terpin (`fastapi`, `uvicorn`, `pydantic-settings`, `rapidocr-onnxruntime`, `opencv-python-headless`, `pillow`, `pypdfium2`, `presidio-analyzer`, `presidio-anonymizer`, `spacy`, `google-genai`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `langfuse`, `pytest`, `httpx`).
- [x] **1.3** Buat `backend/app/config.py` menggunakan Pydantic Settings untuk env vars (`DATABASE_URL`, `GEMINI_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`, `OCR_CONFIDENCE_THRESHOLD`, `BLUR_THRESHOLD`, `SKEW_THRESHOLD`, `PPN_TOLERANCE_IDR`).
- [x] **1.4** Buat model ORM `DocumentJob` dan `AuditLog` di `backend/app/db/models.py` serta setup koneksi di `backend/app/db/session.py`.
- [x] **1.5** Inisialisasi Alembic dan buat migrasi awal untuk tabel `document_jobs` dan `audit_logs`.
- [x] **1.6** Buat `backend/app/main.py` dengan endpoint `GET /health`, konfigurasi CORS, dan `docker-compose.yml` untuk Postgres lokal.
- [x] **1.7** Verifikasi: jalankan `alembic upgrade head` dan pastikan `GET /health` mengembalikan HTTP `200`.

## Milestone 2: Image Preprocessing & Local OCR (`rapidocr-onnxruntime`)
- [x] **2.1** Buat `backend/app/core/preprocess.py`: validasi MIME/ukuran ($\le 5$ MB), konversi halaman pertama PDF via `pypdfium2`, EXIF auto-orient via Pillow, dan downscale sisi terpanjang maks. `1600px`.
- [x] **2.2** Tambahkan kalkulasi `blur_score` (Laplacian variance) dan estimasi `skew_angle` di `preprocess.py`.
- [x] **2.3** Buat `backend/app/core/ocr.py`: singleton wrapper `RapidOCR` yang mengembalikan list baris terurut `{line_no, text, confidence, bbox}` dan `ocr_mean_confidence`.
- [x] **2.4** Tulis unit test di `backend/tests/test_preprocess_ocr.py` untuk menguji downscale gambar >1600px, deteksi gambar blur vs. tajam, dan ekstraksi teks dari gambar sintetis sederhana.

## Milestone 3: UU PDP PII Guardrail (Presidio & Local Validators)
- [x] **3.1** Buat `backend/app/core/pii_recognizers.py` berisi custom Presidio `PatternRecognizer` untuk:
  - `ID_NIK` (16 digit)
  - `ID_NPWP` (15 & 16 digit)
  - `ID_PHONE` (format nomor HP Indonesia)
  - `ID_KTP_LABELLED_PII` (*fuzzy/tolerant regex* + *next-line fallback* untuk `Nama`, `Tempat/Tgl Lahir`, `Alamat`, `RT/RW`, `Kel/Desa`, `Kecamatan`).
- [x] **3.2** Tambahkan fungsi validasi deterministik lokal untuk NIK (cek kode wilayah, tanggal lahir DDMMYY + aturan perempuan `+40`, panjang 16 digit) dan NPWP (15/16 digit) di `backend/app/core/pii_guard.py`.
- [x] **3.3** Implementasikan orchestrator `redact_ocr_lines()` di `pii_guard.py`: jalankan validasi lokal NIK/NPWP sebelum masking, redact teks penuh maupun per baris `redacted_ocr_lines` dengan placeholder bertipe (`<ID_NIK_1>`, dst.), dan kembalikan ringkasan `pii_entities_detected` tanpa nilai mentah.
- [x] **3.4** Tulis unit test ketat di `backend/tests/test_pii_guard.py`: pastikan 0% raw NIK, NPWP, Nama, TTL, Alamat, dan HP lolos ke `redacted_text` maupun `redacted_ocr_lines`, termasuk pada teks KTP dengan typo OCR (`Narna`, `Alarnat`).

## Milestone 4: Structured Parsing (Gemini + Langfuse) & Deterministic Validators
- [x] **4.1** Definisikan schema Pydantic v2 di `backend/app/schemas/documents.py` untuk `KTPData`, `NPWPData`, `FakturPajakData`, `VendorInvoiceData`, dan wrapper `ExtractionOutput` (termasuk `doc_type`).
- [x] **4.2** Buat `backend/app/core/llm_parser.py` menggunakan `google-genai` (`gemini-2.5-flash-lite`) dengan *structured output* Pydantic v2. Pastikan input prompt **hanya** menerima `redacted_text`, di-wrap dengan trace **Langfuse**, dan memiliki 1x retry + fallback aman jika gagal.
- [x] **4.3** Buat `backend/app/core/validators.py` untuk validasi deterministik pasca-ekstraksi:
  - Cek aritmatika Faktur Pajak (mendukung PPN 11%, PPN 12% langsung, dan PPN 12% DPP Nilai Lain `11/12`, toleransi `± Rp 10`, plus label skema tarif terdeteksi).
  - Cek aritmatika Vendor Invoice (`sum(line_items) == subtotal`, `subtotal - discount + tax == grand_total` dalam toleransi `± Rp 10`).
  - Gabungkan hasil validasi lokal NIK/NPWP dari Milestone 3 ke format standar `ValidationResult`.
- [x] **4.4** Tulis unit test di `backend/tests/test_validators.py` mencakup semua skema PPN (11%, 12%, DPP 11/12), batas toleransi `± Rp 10`, dan kasus mismatch.

## Milestone 5: Triage Engine, API Endpoints & 3 Synthetic Demo Samples
- [x] **5.1** Buat `backend/app/core/triage.py` yang mengevaluasi `ocr_mean_confidence`, `blur_score`, `skew_angle`, dan `validation_results` untuk menentukan `AUTO_APPROVED` vs `NEEDS_REVIEW` beserta `triage_reasons`.
- [x] **5.2** Buat script pembuat 3 gambar sampel sintetis di `backend/app/assets/samples/` (`clean_faktur_pajak.png`, `tilted_blurry_ktp.png`, `mismatched_vendor_invoice.png`) menggunakan Pillow/OpenCV dengan data 100% fiktif.
- [x] **5.3** Implementasikan endpoint di `backend/app/api/v1/documents.py` (`POST /extract`, `GET /samples`, `POST /samples/{sample_id}/extract`) dengan jaminan **Zero-Retention** (hapus buffer/temp file di blok `finally` + catat `RAW_FILE_PURGED` di `audit_logs`).
- [x] **5.4** Implementasikan endpoint di `backend/app/api/v1/review.py` (`GET /queue`, `GET /{job_id}`, `PATCH /{job_id}`) beserta pencatatan `HUMAN_REVIEWED` di `audit_logs`.
- [x] **5.5** Tulis integration test di `backend/tests/test_api.py` (dengan mock LLM client) untuk memverifikasi alur end-to-end ketiga sampel sintetis dan aksi Human Review.

## Milestone 6: Automated Eval Harness (`evals/`)
- [x] **6.1** Buat `backend/evals/generate_dataset.py` untuk men-generate 24 dokumen sintetis terprogram (6 per tipe dokumen: clean, blurry, tilted, arithmetic mismatch) beserta file `ground_truth.json`.
- [x] **6.2** Buat `backend/evals/metrics.py` untuk menghitung:
  - **Field F1** (perbandingan field non-PII hasil ekstraksi vs ground truth)
  - **PII Leakage Rate** (cek keberadaan substring PII asli dari ground truth pada `redacted_text` & prompt LLM — wajib `0.0%`)
  - **p95 Latency** (ms)
  - **Estimated Cost** (Rp per 1.000 dokumen berdasarkan token usage Gemini 2.5 Flash-Lite).
- [x] **6.3** Buat `backend/evals/run_eval.py` yang menjalankan dataset terhadap pipeline dan mencetak ringkasan tabel Markdown siap tempel ke `README.md`.

## Milestone 7: Next.js Review Queue UI & Deployment Readiness
- [ ] **7.1** Inisialisasi aplikasi Next.js (App Router + TypeScript + Tailwind CSS) di `frontend/` dan buat typed API client di `frontend/src/lib/api.ts`.
- [ ] **7.2** Buat komponen `UploadPanel.tsx` (upload drag-and-drop + 3 tombol satu-klik untuk sampel sintetis).
- [ ] **7.3** Buat komponen `RedactedPreview.tsx` (menampilkan teks PII ter-redaksi yang dikirim ke LLM dengan highlight warna pada token `<ID_...>` serta badge metrik OCR/blur).
- [ ] **7.4** Buat komponen `ValidationPanel.tsx` (menampilkan JSON terstruktur + badge status hijau/merah untuk checksum NIK/NPWP, aritmatika, skema PPN, dan status triage).
- [ ] **7.5** Buat komponen `ReviewQueueTab.tsx` (daftar dokumen `NEEDS_REVIEW`, tampilan `redacted_ocr_lines` + skor confidence per baris + alasan gagal validasi, editor JSON sederhana, serta tombol Approve/Reject).
- [ ] **7.6** Buat `backend/Dockerfile` (multi-stage build, unduh `en_core_web_sm` dan model RapidOCR saat build time agar cold start cepat dan RAM $\le 2$ GB).
- [ ] **7.7** Lakukan verifikasi akhir: jalankan `docker compose up --build`, uji alur 2-Minute Recruiter Verification untuk ketiga sampel sintetis di browser, dan pastikan seluruh `pytest` lulus.