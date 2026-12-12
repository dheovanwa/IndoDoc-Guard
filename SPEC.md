# SPEC.md — IndoDoc-Guard

## 1. Tujuan Proyek
**IndoDoc-Guard** adalah REST API ekstraksi dokumen back-office Indonesia (*e-KTP, NPWP, Faktur Pajak, Vendor Invoice*) yang menerapkan prinsip *data minimization* UU PDP dengan melakukan OCR dan redaksi PII secara lokal sebelum mengirimkan teks ke LLM eksternal. Dilengkapi validasi deterministik (struktur NIK/NPWP dan aritmatika PPN/Coretax), routing eskalasi *Human-in-the-Loop (HITL)* berbasis *confidence score*, *automated eval harness*, serta UI Next.js untuk verifikasi demo dalam 2 menit.

## 2. Daftar Fitur MVP
1. **Local Image Preprocessing & OCR Pipeline**
   - Validasi input (JPEG/PNG/WEBP atau halaman pertama PDF, ukuran maks. 5 MB).
   - EXIF auto-orient, downscale sisi terpanjang maks. `1600px`, estimasi *blur score* (Laplacian variance) dan *skew angle* via OpenCV.
   - OCR lokal menggunakan `rapidocr-onnxruntime` (PP-OCRv4 ONNX) yang mengembalikan teks per baris, koordinat bounding box, dan skor confidence per baris.
2. **UU PDP PII Guardrail (Local Validation & Redaction)**
   - Deteksi PII lokal dengan Microsoft Presidio (`en_core_web_sm`) + custom Indonesian recognizers:
     - `ID_NIK` (16 digit)
     - `ID_NPWP` (15 digit format lama & 16 digit format baru/NIK)
     - `ID_PHONE` (`+62`, `62`, `08`)
     - `ID_KTP_LABELLED_PII` (*fuzzy/tolerant regex* + *next-line fallback* untuk label KTP: `Nama`, `Tempat/Tgl Lahir`, `Alamat`, `RT/RW`, `Kel/Desa`, `Kecamatan`)
     - Entity `PERSON` bawaan Presidio sebagai *defense-in-depth*.
   - Validasi deterministik NIK & NPWP dijalankan secara lokal **sebelum** redaksi; hanya status validasi dan placeholder bertipe (`<ID_NIK_1>`, `<ID_NPWP_1>`, `<ID_NAME_1>`, `<ID_DOB_1>`, `<ID_ADDRESS_1>`, `<ID_PHONE_1>`) yang diteruskan ke tahap berikutnya.
3. **Structured Parsing & Observability**
   - Parsing teks ter-redaksi menjadi JSON terstruktur (Pydantic v2) menggunakan **Gemini 2.5 Flash-Lite**.
   - **Zero raw PII & zero raw image** dikirim ke API eksternal.
   - Tracing otomatis ke **Langfuse** (hanya mencatat *redacted prompt*, latency, token usage, dan estimasi biaya).
4. **Deterministic Validation Engine**
   - **e-KTP:** Cek struktur 16 digit NIK (6 digit kode wilayah, DDMMYY valid dengan aturan `+40` untuk perempuan, 4 digit nomor urut).
   - **NPWP:** Cek panjang dan format 15 digit (lama) atau 16 digit (Coretax/NIK).
   - **Faktur Pajak & Vendor Invoice:** Cek aritmatika `Subtotal / Harga Jual`, `Diskon`, `DPP`, `PPN`, dan `Grand Total` dengan toleransi pembulatan `± Rp 10`. Mendukung 3 skema PPN valid:
     - PPN 11% (`0.11 × DPP`)
     - PPN 12% langsung (`0.12 × Harga Jual`)
     - PPN 12% DPP Nilai Lain / Coretax (`0.12 × (11/12) × Harga Jual`)
5. **Confidence-Based Triage & Zero-Retention Storage**
   - Routing otomatis ke `AUTO_APPROVED` atau `NEEDS_REVIEW` berdasarkan threshold kualitas gambar, OCR confidence, dan hasil validasi deterministik.
   - **Zero-Retention:** File mentah diproses di memory/temp lalu langsung dihapus sebelum response dikirim. PostgreSQL hanya menyimpan `redacted_text`, `redacted_ocr_lines` (teks + confidence), JSON ekstraksi, hasil validasi, alasan triage, dan `audit_logs`.
6. **3 Pre-loaded Synthetic Demo Samples**
   - Endpoint & aset bawaan untuk verifikasi cepat:
     1. `clean_faktur_pajak` $\rightarrow$ lolos semua validasi (`AUTO_APPROVED`).
     2. `tilted_blurry_ktp` $\rightarrow$ redaksi PII aktif + blur/OCR rendah (`NEEDS_REVIEW`).
     3. `mismatched_vendor_invoice` $\rightarrow$ gagal cek aritmatika PPN/Total (`NEEDS_REVIEW`).
7. **Automated Eval Harness (`evals/`)**
   - Generator dataset sintetis terprogram (20–30 dokumen + ground-truth JSON dengan variasi clean, blur, miring, dan error aritmatika).
   - Runner evaluasi CLI/`pytest` untuk mengukur: **Field F1**, **PII Leakage Rate** (target `0.0%`), **p95 Latency**, dan **Estimasi Biaya (Rp / 1.000 dokumen)**.
8. **Next.js Review Queue UI**
   - Upload dokumen atau pilih 1 dari 3 sampel sintetis.
   - Tampilan hasil: (1) **Redacted PII Preview** yang dikirim ke LLM, (2) **Validated JSON** + badge checksum/aritmatika/skema PPN, (3) Tab **Human Review Queue** yang menampilkan `redacted_ocr_lines` (dengan skor confidence), alasan gagal validasi, dan aksi *Edit JSON / Approve / Reject*.

## 3. Out of Scope (MVP)
- Autentikasi user penuh, RBAC, dan arsitektur multi-tenant.
- Antrean pemrosesan asinkron / batch PDF multi-halaman (Redis, Celery, webhook).
- Penyimpanan permanen file gambar/PDF asli (S3/GCS) atau *PII tokenization vault* untuk *re-identification*.
- Integrasi langsung ke API eksternal Dukcapil atau DJP e-Faktur/Coretax.
- Fine-tuning model OCR atau VLM sendiri.

## 4. Tech Stack
- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, `rapidocr-onnxruntime`, `opencv-python-headless`, `Pillow`, `pypdfium2`, `presidio-analyzer`, `presidio-anonymizer`, `spacy` (`en_core_web_sm`), `google-genai` (`gemini-2.5-flash-lite`), SQLAlchemy 2.0, Alembic, `psycopg[binary]`, `langfuse`, `pytest`.
- **Database:** PostgreSQL 15+ (Managed: Neon / Supabase / Render).
- **Frontend:** Next.js 15 (App Router), TypeScript, Tailwind CSS.
- **Infra & Deployment:** Docker (single backend image < 1 GB, target RAM $\le$ 2 GB), Fly.io / Render (Backend), Vercel (Frontend).

## 5. Struktur Folder
```text
indodoc-guard/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI entrypoint, CORS, lifespan
│   │   ├── config.py               # Pydantic Settings (env & thresholds)
│   │   ├── api/
│   │   │   └── v1/
│   │   │       ├── documents.py    # POST /extract, GET /samples, POST /samples/{id}/extract
│   │   │       └── review.py       # GET /queue, GET /{job_id}, PATCH /{job_id}/review
│   │   ├── core/
│   │   │   ├── preprocess.py       # EXIF orient, downscale 1600px, blur & skew metrics
│   │   │   ├── ocr.py              # RapidOCR wrapper (lines + confidence)
│   │   │   ├── pii_recognizers.py  # Custom Presidio recognizers (NIK, NPWP, Phone, KTP labels)
│   │   │   ├── pii_guard.py        # Local NIK/NPWP validation + Presidio redaction
│   │   │   ├── llm_parser.py       # Gemini 2.5 Flash-Lite structured parsing + Langfuse trace
│   │   │   ├── validators.py       # Deterministic arithmetic (PPN 11%/12%/DPP 11/12) & schema checks
│   │   │   └── triage.py           # Confidence & validation routing engine
│   │   ├── db/
│   │   │   ├── session.py          # SQLAlchemy engine & session dependency
│   │   │   ├── models.py           # DocumentJob & AuditLog ORM models
│   │   │   └── migrations/         # Alembic migrations
│   │   ├── schemas/
│   │   │   ├── documents.py        # Pydantic v2 schemas per doc_type (KTP, NPWP, FakturPajak, Invoice)
│   │   │   └── api.py              # Request/Response DTOs
│   │   └── assets/
│   │       └── samples/            # 3 pre-loaded synthetic demo images
│   ├── evals/
│   │   ├── generate_dataset.py     # Programmatic synthetic dataset generator (20-30 docs + ground truth)
│   │   ├── run_eval.py             # CLI eval runner (Field F1, PII Leakage, p95 Latency, Cost)
│   │   └── metrics.py              # Metric calculation helpers
│   ├── tests/                      # Unit & API integration tests
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── alembic.ini
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── layout.tsx
│   │   │   └── page.tsx            # Main workspace: Upload/Samples + Results + Human Review Tab
│   │   ├── components/
│   │   │   ├── UploadPanel.tsx     # Drag-and-drop + 3 synthetic sample triggers
│   │   │   ├── RedactedPreview.tsx # Redacted PII text & OCR confidence viewer
│   │   │   ├── ValidationPanel.tsx # Structured JSON + arithmetic/checksum/PPN badges
│   │   │   └── ReviewQueueTab.tsx  # HITL queue list, redacted OCR context, edit/approve/reject
│   │   └── lib/
│   │       └── api.ts              # Typed backend API client
│   ├── package.json
│   └── next.config.ts
├── docker-compose.yml              # Local dev (backend + postgres)
├── SPEC.md
├── PLAN.md
└── RULES.md
```

## 6. Skema Data & API Utama

### 6.1 Database Schema (PostgreSQL)
- **`document_jobs`**
  - `id` (UUID, PK)
  - `doc_type` (ENUM: `KTP`, `NPWP`, `FAKTUR_PAJAK`, `VENDOR_INVOICE`, `UNKNOWN`)
  - `status` (ENUM: `AUTO_APPROVED`, `NEEDS_REVIEW`, `HUMAN_APPROVED`, `HUMAN_REJECTED`)
  - `ocr_mean_confidence` (FLOAT)
  - `blur_score` (FLOAT)
  - `skew_angle` (FLOAT)
  - `redacted_text` (TEXT) — *teks penuh setelah redaksi PII*
  - `redacted_ocr_lines` (JSONB) — *array `{line_no, text, confidence}` setelah redaksi*
  - `pii_entities_detected` (JSONB) — *ringkasan tipe & jumlah entity yang di-mask, tanpa nilai asli*
  - `extracted_json` (JSONB) — *output terstruktur dari LLM*
  - `validation_results` (JSONB) — *array `{rule_name, passed, detail, metadata}`*
  - `triage_reasons` (JSONB) — *array string alasan masuk `NEEDS_REVIEW`*
  - `reviewed_json` (JSONB, nullable) — *hasil koreksi reviewer*
  - `reviewer_notes` (TEXT, nullable)
  - `langfuse_trace_id` (VARCHAR, nullable)
  - `processing_ms` (INTEGER)
  - `created_at` (TIMESTAMPTZ), `reviewed_at` (TIMESTAMPTZ, nullable)
- **`audit_logs`**
  - `id` (UUID, PK)
  - `job_id` (UUID, FK $\rightarrow$ `document_jobs.id`)
  - `event_type` (VARCHAR: `UPLOAD_RECEIVED`, `PII_REDACTED`, `RAW_FILE_PURGED`, `LLM_PARSED`, `TRIAGED`, `HUMAN_REVIEWED`)
  - `metadata` (JSONB) — *dilarang menyimpan raw PII*
  - `created_at` (TIMESTAMPTZ)

### 6.2 REST API Endpoints
| Method | Endpoint | Deskripsi |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check status service, DB, dan kesiapan OCR model. |
| `POST` | `/api/v1/documents/extract` | Upload multipart file (`image/*` atau `application/pdf`), jalankan full pipeline, kembalikan `DocumentJobResponse`. |
| `GET` | `/api/v1/documents/samples` | Daftar 3 sampel sintetis pre-loaded (`id`, `label`, `description`, `expected_outcome`). |
| `POST` | `/api/v1/documents/samples/{sample_id}/extract` | Jalankan full pipeline menggunakan salah satu sampel sintetis bawaan. |
| `GET` | `/api/v1/review/queue` | Daftar job dengan filter `?status=NEEDS_REVIEW` (default), diurutkan terbaru. |
| `GET` | `/api/v1/review/{job_id}` | Detail lengkap 1 job beserta `redacted_ocr_lines`, `validation_results`, dan `audit_logs`. |
| `PATCH` | `/api/v1/review/{job_id}` | Submit keputusan reviewer (`action`: `APPROVE` / `REJECT`, `reviewed_json`, `reviewer_notes`). |

## 7. Edge Cases & Mitigasi
1. **Foto KTP buram, glare, atau miring parah:** OpenCV menghitung *blur score* dan *skew angle*; jika melewati ambang batas (`blur_score < 100` atau `|skew_angle| > 10°`), pipeline tetap berjalan namun otomatis dipaksa ke `NEEDS_REVIEW` dengan alasan eksplisit.
2. **Label KTP salah baca oleh OCR (mis. `Nama` $\rightarrow$ `Narna`):** `ID_KTP_LABELLED_PII` menggunakan *fuzzy/tolerant regex* + *next-line fallback*, dibackup oleh Presidio `PERSON` NER agar tidak ada kebocoran nama mentah ke LLM.
3. **PDF multi-halaman atau file resolusi raksasa (12MP+):** Hanya halaman ke-1 PDF yang dirender (`pypdfium2`), dan semua gambar di-downscale ke maks. `1600px` sebelum masuk OCR untuk mencegah OOM pada container 2GB.
4. **Faktur Pajak format Coretax (DPP Nilai Lain 11/12) & pembulatan rupiah:** Validator menerima PPN 11%, PPN 12% langsung, dan PPN 12% atas `11/12 × Harga Jual` dengan toleransi `± Rp 10`.
5. **LLM timeout atau output JSON tidak valid:** Retry 1x dengan backoff singkat; jika tetap gagal, job tidak crash—status diset `NEEDS_REVIEW` dengan `triage_reasons: ["LLM_PARSING_FAILED"]` dan `redacted_ocr_lines` tetap tersimpan untuk review manual.
6. **File korup atau format tidak didukung:** Tolak di layer FastAPI dengan HTTP `400`/`415` sebelum menyentuh OCR/DB.