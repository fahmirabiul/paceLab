# Peta Jalan Pengembangan paceLab (6 Tahap)

Dokumen ini menjadi panduan utama pengembangan **paceLab**. Tahap 1–5 berfokus pada desain arsitektur dan spesifikasi (belum menyentuh kode program). Penulisan kode dimulai pada Tahap 6.

## Status Tahapan

- [x] **Tahap 1: Identitas, Persona & Gaya Komunikasi**
  - Branding `paceLab`, karakter pelatih, serta aturan output adaptif (Signal-First + 2-Mode Skeleton). Detail: [01_PERSONA_AND_COMMUNICATION.md](01_PERSONA_AND_COMMUNICATION.md).
- [x] **Tahap 2: Lingkungan Pengembangan & Tech Stack**
  - Python 3.11+, Supabase (PostgreSQL), enkripsi kredensial Garmin (`Fernet`), dan skema *Always-On* di PC lokal. Detail: [02_TECH_STACK_AND_ENVIRONMENT.md](02_TECH_STACK_AND_ENVIRONMENT.md).
- [x] **Tahap 3: Kurasi Knowledge Base & Engine Periodisasi 2 Race**
  - Modularisasi 1 Core + 2 Modul Kondisional serta algoritma *Backward Scheduling* 2-Race & VDOT *safety rules*. Detail: [03_KNOWLEDGE_AND_PERIODIZATION.md](03_KNOWLEDGE_AND_PERIODIZATION.md).
- [ ] **Tahap 4: Data Pipeline & Anomaly Detection Engine *(Draft — Perlu Diskusi Ulang)***
  - Kebijakan Hybrid BYOP/Auto-Plan & VDOT sudah disepakati; detail metrik Garmin, *Pre-Computation* Anomali, dan skema Supabase masih berupa draft awal untuk direview ulang. Draft: [04_DATA_PIPELINE_AND_ANOMALY_ENGINE.md](04_DATA_PIPELINE_AND_ANOMALY_ENGINE.md).
- [ ] **Tahap 5: User Flow & Interaksi Telegram *(Draft — Menunggu Finalisasi Tahap 4)***
  - Preferensi navigasi, scheduler, dan `/log_sc` & `/rest` sudah dicatat sebagai draft awal untuk diselaraskan setelah Tahap 4 final. Draft: [05_USER_FLOW_AND_TELEGRAM.md](05_USER_FLOW_AND_TELEGRAM.md).
- [ ] **Tahap 6: Build MVP, Kalibrasi AI & Deployment**
  - Implementasi kode, uji coba prompt dengan data riwayat asli, automasi cron, dan deploy.

## Konteks Awal (Migrasi dari Bot Lama)
- Bot lama (`garmin-coach-bot`) menggunakan `.env` statis (`GARMIN_EMAIL`, `GARMIN_PASSWORD`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GITHUB_TOKEN`) sehingga terkunci untuk 1 akun.
- Evaluasi bot lama terlalu kaku mengikuti template markdown dan terasa seperti membacakan laporan mentah tanpa menyimpulkan tren perjalanan maupun celah anomali.
- Sumber knowledge utama periodisasi & training block berasal dari *Jack Daniels' Running Formula* (`daniels-running-formula.md`), dilengkapi biomekanika Jay Dicharry dan S&C Jeff Nippard.
