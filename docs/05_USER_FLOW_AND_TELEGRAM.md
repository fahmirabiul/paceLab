# Tahap 5: User Flow & Interaksi Telegram (`paceLab`)

Dokumen ini menetapkan alur interaksi pengguna di Telegram, daftar perintah (*commands*), tombol aksi, serta mekanisme pesan otomatis (*scheduler*).

---

## 1. Gaya Navigasi
- **Slash Commands + Inline Buttons:** Chat tetap bersih tanpa *persistent reply keyboard* di bawah layar. Perintah utama didaftarkan ke menu Telegram (`/`), dan pesan tertentu dilengkapi tombol aksi cepat (*Inline Keyboard*).

---

## 2. Alur Onboarding User Baru (`/start`)
Berjalan berurutan (*conversational state machine*) untuk setiap `chat_id` baru:
1. **Profil Dasar:** Nama panggilan, usia, dan *HR Max* / *Zone 2* (atau estimasi otomatis).
2. **Koneksi Garmin (`/connect_garmin`):**
   - Input email & password Garmin -> **pesan password langsung dihapus bot** -> token `garth` & kredensial dienkripsi -> verifikasi tarik 1 data *wellness*.
3. **Target Race (1 atau 2):**
   - Input Race 1 (wajib: nama, jarak, tanggal) & Race 2 (opsional).
4. **Penentuan VDOT Awal (Hybrid):**
   - User memilih: **Auto-Scan Garmin** (90 hari terakhir) untuk usulan VDOT, **atau Input Manual** (VDOT / hasil TT 5K–10K).
5. **Pemilihan Mode Plan (Hybrid):**
   - **BYOP:** User kirim file `.md` / *paste* teks -> bot parse ke JSON -> tampilkan preview + tombol `[Konfirmasi & Kunci]`.
   - **Auto-Generate:** Bot membuatkan *Training Block* otomatis via *Engine Periodisasi Jack Daniels*.

---

## 3. Daftar Command Utama
| Command | Fungsi | Keterangan |
| :--- | :--- | :--- |
| `/sync [YYYY-MM-DD]` | Tarik & Evaluasi Lari | Mengambil aktivitas terbaru (atau tanggal tertentu) dan mengirim evaluasi format *Signal-First + 2-Mode Skeleton*. |
| `/meso` | Evaluasi Mingguan & Blok | Menampilkan akumulasi KM pekan berjalan, sisa sesi, status S&C & jeda 48 jam, serta progres fase blok aktif. *(Memuat Modul Jeff Nippard)*. |
| `/makro` | Lintasan 2 Race & Tren | Menampilkan hitung mundur menuju Race 1 & Race 2, tren *Efficiency Factor* & VDOT 30–90 hari, serta kesiapan target pace. |
| `/plan` | Kelola Training Block | Melihat jadwal blok aktif, atau mengimpor/memperbarui blok baru (BYOP) / hitung ulang (Auto). |
| `/log_sc` | Catat S&C Manual | Mencatat sesi *Strength Training* jika lupa direkam di jam Garmin (menjaga aturan jeda 48 jam). |
| `/rest [alasan]` | Catat Istirahat / Sakit | Mencatat hari istirahat/sakit agar tidak dihitung bolos dan memicu *safety rule* jika absen >10–14 hari. |
| `/settings` | Pengaturan Akun | Toggle *Morning Check* (on/off), update VDOT manual, atur zona HR, atau ganti akun Garmin. |

---

## 4. Jadwal Pesan Proaktif (*Scheduler*)
1. **Auto Post-Run Evaluation (Aktif Default):** Bot mengecek aktivitas Garmin baru secara berkala. Begitu lari baru terdeteksi, evaluasi langsung dikirim ke user (tanpa perlu ketik `/sync`).
2. **Auto Weekly Review (Aktif Default):** Setiap **Minggu malam**, bot mengirim rangkuman `/meso` otomatis sebagai penutup pekan.
3. **Morning Readiness Check (Opsional — Default Off):** Dapat diaktifkan di `/settings` untuk menerima ringkasan durasi tidur + RHR pagi hari serta lampu hijau/kuning/merah untuk menu hari itu.
