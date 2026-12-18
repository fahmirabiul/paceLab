# Tahap 2: Lingkungan Pengembangan & Tech Stack (`paceLab`)

Dokumen ini menetapkan fondasi teknis **paceLab** agar mendukung multi-user, aman menyimpan akun Garmin, dan stabil berjalan *always-on*.

---

## 1. Pilihan Tech Stack Utama
- **Bahasa Pemrograman:** **Python 3.11+**
  - *Alasan:* Ekosistem integrasi Garmin (`garminconnect` + `garth`) paling stabil di Python, lengkap dengan library komputasi numerik, enkripsi, dan scheduler.
- **Telegram Framework:** `python-telegram-bot` (v20+, async *long-polling*)
- **AI Engine:** Google Gemini (`google-genai` SDK)
- **Garmin Integration:** `garminconnect` & `garth` (manajemen OAuth session token per user)
- **Database:** **Supabase (PostgreSQL)** via `supabase-py` atau `SQLAlchemy` + `psycopg`
- **Enkripsi:** `cryptography` (Fernet symmetric encryption)
- **Scheduler:** `APScheduler` (berjalan di dalam event loop bot untuk auto-sync, Morning Check, dan Weekly Review)

---

## 2. Arsitektur Keamanan & `.env`
Berbeda dengan bot lama, `.env` hanya menyimpan kunci aplikasi global (tidak ada akun Garmin atau `TELEGRAM_CHAT_ID` personal di `.env`):

```env
TELEGRAM_BOT_TOKEN=
GEMINI_API_KEY=
SUPABASE_URL=
SUPABASE_KEY=
ENCRYPTION_KEY=
```

### Aturan Keamanan Akun Garmin User:
1. Saat user mengetik `/connect_garmin`, bot meminta email & password Garmin.
2. Begitu pesan diterima, **bot langsung menghapus pesan chat berisi password** dari riwayat chat Telegram.
3. Password dan *session token* Garmin (`garth` token) dienkripsi menggunakan `ENCRYPTION_KEY` sebelum disimpan ke tabel `users` di Supabase.
4. Dekripsi hanya dilakukan di memori sesaat sebelum melakukan sinkronisasi data Garmin.

---

## 3. Skema Running Program (*Always-On*)
- **Lingkungan Awal:** PC Kantor Lokal (Windows) yang menyala 24/7.
- **Process Manager:** Dijalankan sebagai proses *long-running* (dapat dikelola dengan **PM2** via `--interpreter python` atau **Windows Task Scheduler** saat startup agar otomatis hidup kembali jika PC restart).
- **Portabilitas ke VPS:** Karena database berada di Supabase (cloud), migrasi dari PC lokal ke VPS Linux di masa depan cukup memindahkan kode + `.env` tanpa perlu migrasi file database.

---

## 4. Panduan Tahapan Konfigurasi Supabase (Untuk Tahap 6)
Saat masuk ke fase implementasi nanti, berikut urutan langkah yang akan dilakukan di Supabase:
1. **Buat Project Baru:** Login ke dashboard Supabase -> *New Project* (beri nama misal `pacelab-db`, pilih region terdekat seperti `Singapore`).
2. **Ambil Kredensial API:** Masuk ke *Project Settings -> API*, salin `Project URL` (`SUPABASE_URL`) dan `service_role` key (`SUPABASE_KEY` — gunakan `service_role` di backend Python agar bebas hambatan RLS saat bot mengakses data multi-user).
3. **Jalankan Skema SQL (Table Creation):** Buka menu *SQL Editor* di Supabase dan jalankan skrip SQL pembuatan tabel (`users`, `race_goals`, `training_blocks`, `activity_logs`, `wellness_logs`) yang akan dirancang detail di Tahap 4 & 5.
4. **Verifikasi Koneksi:** Tes baca-tulis 1 baris dummy dari script Python lokal sebelum menghubungkan ke Telegram.
