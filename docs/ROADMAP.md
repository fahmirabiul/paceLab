# Peta Jalan Pengembangan paceLab (6 Tahap)

Dokumen ini menjadi panduan utama pengembangan **paceLab**. Tahap 1–5 berfokus pada desain arsitektur dan spesifikasi (belum menyentuh kode program). Penulisan kode dimulai pada Tahap 6.

## Status Tahapan

- [x] **Tahap 1: Identitas, Persona & Gaya Komunikasi**
  - Branding `paceLab`, karakter pelatih, serta aturan output adaptif (Signal-First + 2-Mode Skeleton). Detail: [01_PERSONA_AND_COMMUNICATION.md](01_PERSONA_AND_COMMUNICATION.md).
- [x] **Tahap 2: Lingkungan Pengembangan & Tech Stack**
  - Python 3.11+, Supabase (PostgreSQL), enkripsi kredensial Garmin (`Fernet`), dan skema *Always-On* di PC lokal. Detail: [02_TECH_STACK_AND_ENVIRONMENT.md](02_TECH_STACK_AND_ENVIRONMENT.md).
- [x] **Tahap 3: Kurasi Knowledge Base & Engine Periodisasi 2 Race**
  - Modularisasi 1 Core + 2 Modul Kondisional serta algoritma *Backward Scheduling* 2-Race & VDOT *safety rules*. Detail: [03_KNOWLEDGE_AND_PERIODIZATION.md](03_KNOWLEDGE_AND_PERIODIZATION.md).
- [ ] **Tahap 4: Data Pipeline & Anomaly Detection Engine**
  - Metrik Garmin yang ditarik, lapisan *pre-computation* (EF, Cardiac Drift, Asymmetry, Sleep Debt), dan memori tren 30–90 hari.
- [ ] **Tahap 5: User Flow & Interaksi Telegram**
  - Onboarding multi-user (`/start`, `/connect_garmin`), siklus Morning Check, Post-Run Debrief, Weekly Wrap-up, dan tombol interaktif.
- [ ] **Tahap 6: Build MVP, Kalibrasi AI & Deployment**
  - Implementasi kode, uji coba prompt dengan data riwayat asli, automasi cron, dan deploy.

## Konteks Awal (Migrasi dari Bot Lama)
- Bot lama (`garmin-coach-bot`) menggunakan `.env` statis (`GARMIN_EMAIL`, `GARMIN_PASSWORD`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GITHUB_TOKEN`) sehingga terkunci untuk 1 akun.
- Evaluasi bot lama terlalu kaku mengikuti template markdown dan terasa seperti membacakan laporan mentah tanpa menyimpulkan tren perjalanan maupun celah anomali.
- Sumber knowledge utama periodisasi & training block berasal dari *Jack Daniels' Running Formula* (`daniels-running-formula.md`), dilengkapi biomekanika Jay Dicharry dan S&C Jeff Nippard.
