# Tahap 5: User Flow & Interaksi Telegram (`paceLab`)

Dokumen ini menetapkan alur interaksi pengguna di Telegram, daftar perintah (*commands*), tombol aksi, serta mekanisme pesan otomatis (*scheduler*).

---

## 1. Gaya Navigasi
- **Slash Commands + Inline Buttons:** Chat tetap bersih tanpa *persistent reply keyboard* di bawah layar. Perintah utama didaftarkan ke menu Telegram (`/`).
- **Aturan Tombol Inline:**
  - Pesan **evaluasi sesi baru** (`/sync` / *Auto Post-Run*) tampil **polos tanpa tombol** agar tetap ringkas sesuai Tahap 1. Khusus saat memanggil ulang sesi yang **sudah pernah dievaluasi** (dari cache `activity_logs`), pesan dilengkapi tombol `[Evaluasi Ulang]`.
  - Alur **wizard multi-langkah** (`/start`, `/plan`) dilengkapi tombol `[Batal]` agar user tidak terjebak di tengah *state*.
  - Notifikasi konfirmasi (seperti update VDOT atau token Garmin expired) dilengkapi tombol aksi cepat (*Inline Keyboard*).

---

## 2. Alur Onboarding User Baru (`/start`)
Berjalan berurutan (*conversational state machine*) untuk setiap `chat_id` baru:
1. **Profil Dasar:** Nama panggilan, usia, dan *HR Max* (estimasi otomatis jika belum tahu; zona HR diprioritaskan mengambil dari profil Garmin setelah koneksi, dengan *fallback* kalkulasi dari *HR Max*).
2. **Koneksi Garmin (`/connect_garmin`):**
   - Input email & password Garmin -> **pesan password langsung dihapus bot** -> token `garth` & kredensial dienkripsi -> verifikasi tarik 1 data *wellness*.
   - **2FA/MFA Kondisional:** Akun tanpa 2FA cukup **1x input** (email + password). Jika server Garmin meminta OTP (akun dengan 2FA/MFA), bot memunculkan langkah input kode OTP 1x saat login.
   - **Token Expired:** Jika *auto-sync* gagal karena token kedaluwarsa, bot mengirim notifikasi dengan tombol `[Re-connect Garmin]`.
3. **Target Race (1 atau 2):**
   - Input Race 1 (wajib: nama, jarak, tanggal eksak `YYYY-MM-DD` atau estimasi bulan `YYYY-MM`) & Race 2 (opsional).
   - Jika memakai estimasi bulan, ditandai `is_estimated_date = true` (`~Estimasi`).
4. **Penentuan VDOT Awal (Hybrid):**
   - User memilih: **Auto-Scan Garmin** (90 hari terakhir) untuk usulan VDOT, **atau Input Manual** (VDOT / hasil TT 5K–10K).
5. **Pemilihan Mode Plan (Hybrid):**
   - **BYOP:** User kirim file `.md` / *paste* teks -> bot parse ke JSON -> tampilkan preview + tombol `[Konfirmasi & Kunci]`.
   - **Auto-Generate:** Bot membuatkan *Training Block* otomatis via *Engine Periodisasi Jack Daniels*.

---

## 3. Daftar Command Utama
| Command | Fungsi | Keterangan |
| :--- | :--- | :--- |
| `/sync [tanggal]` | Tarik & Evaluasi Lari | Mengambil aktivitas terbaru, atau tanggal tertentu (mendukung `YYYY-MM-DD`, `DD-MM-YYYY`, dan `kemarin`; tercantum di menu `/` & panduan bot). Jika terdapat $>1$ sesi lari pada tanggal tersebut, seluruh sesi dievaluasi **satu per satu secara berurutan**. Sesi yang sudah ada di `activity_logs` langsung diambil dari cache database disertai tombol `[Evaluasi Ulang]`. |
| `/meso` | Evaluasi Mingguan & Blok | Menampilkan akumulasi KM pekan berjalan, sisa sesi, status S&C & jeda 48 jam (khusus *Lower Body* berat), serta progres fase blok aktif. *(Memuat Modul Jeff Nippard)*. |
| `/makro` | Lintasan 2 Race & Tren | Menampilkan hitung mundur menuju Race 1 & Race 2, tren *Efficiency Factor* & VDOT 30–90 hari, serta kesiapan target pace. |
| `/plan` | Kelola Training Block & Race | Melihat jadwal blok aktif, impor/perbarui blok (BYOP) / hitung ulang (Auto), serta **kelola Target Race** (dengan 3 opsi pasca-ubah race: `[Auto-Update Block]`, `[Upload Plan Baru (BYOP)]`, atau `[Biarkan Block Saat Ini]`). |
| `/log_sc` | Catat S&C Manual | Mencatat sesi *Strength Training* manual dengan tombol pilih jenis (`Lower Body Berat` -> memicu jeda 48 jam vs `Upper Body / Core / Ringan` -> tidak memblokir lari) dan waktu (`Hari Ini` / `Kemarin`). |
| `/settings` | Pengaturan Akun | Menyediakan tombol **`[Profil VDOT & Pace]`** (menampilkan VDOT aktif, mapping pace **per km `min/km`** untuk zona `E`, `M`, `T`, `I`, `R` tanpa split 200m/400m, serta zona HR aktif), toggle *Morning Check* (on/off), update VDOT manual, atur zona HR, atau ganti/re-connect akun Garmin. |

> **Catatan Mekanisme Otomatis (Tanpa Command Khusus):**
> - **Deteksi Absen & Safety Rule VDOT:** Absen lari $> 10\text{--}14$ hari dideteksi otomatis dari riwayat `activity_logs` (tidak memerlukan command `/rest`).
> - **Konfirmasi Update VDOT:** Baik untuk kenaikan (hasil TT/Race) maupun saran penurunan ($> 10\text{--}14$ hari absen), bot mengirim notifikasi dengan tombol inline `[Setuju Update VDOT]` / `[Pertahankan]`.

---

## 4. Jadwal Pesan Proaktif (*Scheduler*)
1. **Auto Post-Run Evaluation (Aktif Default):** Bot mengecek aktivitas Garmin baru secara berkala. Begitu lari baru terdeteksi, evaluasi langsung dikirim ke user (tanpa perlu ketik `/sync`).
2. **Auto Weekly Review (Aktif Default):** Setiap **Minggu pukul 20:00 WIB**, bot mengirim rangkuman `/meso` otomatis sebagai penutup pekan.
3. **Morning Readiness Check (Opsional — Default Off, + Tombol Cepat `🌅 Cek Readiness`):** Dapat diaktifkan di `/settings` (atau dipicu manual kapan saja lewat tombol cepat di menu utama / `/settings`). Mulai dijalankan pukul **05:00 WIB**; jika data tidur malam tersebut belum tersedia di Garmin, bot melakukan *retry* setiap **1 jam** (`06:00`, `07:00`, `08:00`) hingga data tidur terdeteksi, maksimal hingga pukul **09:00 WIB**. Menggunakan algoritma multi-faktor (Tidur + utang tidur 2 malam, RHR vs baseline 14 hari, HRV Status, Body Battery/Training Readiness opsional, jeda 48 jam S&C Lower Body/Long Run, dan jadwal Training Block aktif) untuk memberi vonis menu hari itu.
