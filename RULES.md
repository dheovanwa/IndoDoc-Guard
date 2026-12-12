# RULES.md — IndoDoc-Guard Engineering Standards

## 1. Aturan Kepatuhan UU PDP & Privasi (Non-Negotiable)
- **Zero Raw PII to External APIs:** Dilarang keras mengirim gambar mentah, teks OCR mentah, atau nilai asli NIK/NPWP/Nama/TTL/Alamat/HP ke Gemini API, Langfuse, atau layanan eksternal mana pun. Hanya `redacted_text` yang boleh keluar dari batas server.
- **Zero-Retention File Mentah:** File upload harus diproses dari memory (`bytes`) atau `tempfile.TemporaryDirectory()` yang wajib dihapus di blok `finally` sebelum HTTP response dikembalikan. Dilarang menyimpan file gambar/PDF asli ke disk permanen, database, atau object storage.
- **Zero Raw PII in Logs & DB:** Logger aplikasi (`logging`), `audit_logs`, dan pesan error HTTP tidak boleh mencetak nilai NIK, NPWP, Nama, atau teks OCR mentah.

## 2. Batasan Dependency & Resource (Target Container 2 GB RAM)
- **Dilarang menginstal `paddlepaddle` atau `paddleocr` penuh.** Wajib gunakan `rapidocr-onnxruntime` untuk menjaga penggunaan RAM di kisaran ~350–500 MB dan ukuran image Docker tetap ramping.
- **Model spaCy ringan saja:** Wajib gunakan `en_core_web_sm` untuk Presidio. Dilarang mengunduh `en_core_web_lg` atau model transformer (`en_core_web_trf`).
- **OpenCV Headless:** Wajib gunakan `opencv-python-headless` (bukan `opencv-python`) agar tidak menarik dependency GUI/X11 di Docker.
- **Downscale Wajib:** Setiap gambar yang masuk ke OCR wajib melalui EXIF auto-orient dan downscale ke sisi terpanjang maks. `1600px`.

## 3. Konvensi Kode
- **Backend (Python 3.11+):**
  - Gunakan type hints penuh dan **Pydantic v2** (`model_validate`, `model_dump`, `ConfigDict`); hindari sintaks Pydantic v1 yang deprecated.
  - Pisahkan *pure business logic* (`app/core/`) dari HTTP layer (`app/api/`) dan database layer (`app/db/`). Modul di `app/core/` tidak boleh mengimpor `fastapi` atau objek `Session` SQLAlchemy.
  - Gunakan singleton/lifespan initialization untuk `RapidOCR` dan Presidio `AnalyzerEngine` agar model tidak di-load ulang di setiap request.
- **Frontend (Next.js / TypeScript):**
  - Gunakan strict TypeScript (`strict: true`); hindari tipe `any`.
  - Semua URL backend diambil dari environment variable `NEXT_PUBLIC_API_BASE_URL` (tidak boleh hardcoded `localhost` di komponen).

## 4. Standar Testing & Evaluasi
- **Unit test wajib deterministik & offline:** Test di `backend/tests/` tidak boleh memanggil Gemini API atau Langfuse sungguhan (wajib gunakan mock/stub untuk external clients).
- **Mandatory PII Leakage Test:** Setiap perubahan pada `pii_recognizers.py` atau `pii_guard.py` wajib lulus test `PII Leakage Rate == 0.0%` termasuk skenario OCR typo pada label KTP.
- **Data Sintetis 100% Fiktif:** Semua sampel demo di `assets/samples/` dan dataset di `evals/` wajib menggunakan data buatan yang 100% fiktif (dilarang keras menggunakan scan KTP/NPWP/Faktur asli milik siapa pun).