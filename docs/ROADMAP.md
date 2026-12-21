# Peta Jalan Pengembangan paceLab (6 Tahap)

Dokumen ini menjadi panduan utama pengembangan **paceLab**. Tahap 1–5 berfokus pada desain arsitektur dan spesifikasi (belum menyentuh kode program). Penulisan kode dimulai pada Tahap 6.

## Status Tahapan

- [x] **Tahap 1: Identitas, Persona & Gaya Komunikasi**
  - Branding `paceLab`, karakter pelatih, serta aturan output adaptif (Signal-First + 2-Mode Skeleton). Detail: [01_PERSONA_AND_COMMUNICATION.md](01_PERSONA_AND_COMMUNICATION.md).
- [x] **Tahap 2: Lingkungan Pengembangan & Tech Stack**
  - Python 3.11+, Supabase (PostgreSQL), enkripsi kredensial Garmin (`Fernet`), dan skema *Always-On* di PC lokal. Detail: [02_TECH_STACK_AND_ENVIRONMENT.md](02_TECH_STACK_AND_ENVIRONMENT.md).
- [x] **Tahap 3: Kurasi Knowledge Base & Engine Periodisasi 2 Race**
  - Modularisasi 1 Core + 2 Modul Kondisional serta algoritma *Backward Scheduling* 2-Race & VDOT *safety rules*. Detail: [03_KNOWLEDGE_AND_PERIODIZATION.md](03_KNOWLEDGE_AND_PERIODIZATION.md).
- [x] **Tahap 4: Data Pipeline & Anomaly Detection Engine**
  - Kebijakan Hybrid BYOP/Auto-Plan & VDOT, metrik Garmin, *Pre-Computation* Anomali, aturan S&C *Lower Body* 48 jam, dan skema Supabase. Detail: [04_DATA_PIPELINE_AND_ANOMALY_ENGINE.md](04_DATA_PIPELINE_AND_ANOMALY_ENGINE.md).
- [x] **Tahap 5: User Flow & Interaksi Telegram**
  - Navigasi command + inline buttons (`[Batal]` pada wizard, evaluasi harian polos), `/connect_garmin` (2FA kondisional + `[Re-connect Garmin]`), `/log_sc`, kelola Target Race di `/plan`, konfirmasi VDOT, serta scheduler (Morning Check `05:00` retry s.d `09:00` WIB & Weekly Review Minggu `20:00` WIB). Detail: [05_USER_FLOW_AND_TELEGRAM.md](05_USER_FLOW_AND_TELEGRAM.md).
- [ ] **Tahap 6: Build MVP, Kalibrasi AI & Deployment**
  - Implementasi kode, uji coba prompt dengan data riwayat asli, automasi cron, dan deploy.

## Konteks Awal (Migrasi dari Bot Lama)
- Bot lama (`garmin-coach-bot`) menggunakan `.env` statis (`GARMIN_EMAIL`, `GARMIN_PASSWORD`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GITHUB_TOKEN`) sehingga terkunci untuk 1 akun.
- Evaluasi bot lama terlalu kaku mengikuti template markdown dan terasa seperti membacakan laporan mentah tanpa menyimpulkan tren perjalanan maupun celah anomali.
- Sumber knowledge utama periodisasi & training block berasal dari *Jack Daniels' Running Formula* (`daniels-running-formula.md`), dilengkapi biomekanika Jay Dicharry dan S&C Jeff Nippard.
