# Panduan Penggunaan & Use Case `paceLab`

Dokumen ini merangkum seluruh alur interaksi dan perintah (*slash commands*) yang tersedia di bot Telegram **paceLab**.

---

## 1. Alur Awal (Onboarding User Baru)

### `/start` — Pendaftaran Profil & Target
**Kapan dipakai:** Pertama kali membuka bot.
- **Alur:**
  1. Isi **Nama & Usia** (contoh: `Fahmi, 28`) -> otomatis menghitung estimasi HR Max.
  2. Isi **Target Race 1 (Utama)** -> format `Nama, Jarak(km), Tanggal, Target Pace` (tanggal boleh eksak `2027-05-23` atau estimasi bulan `2027-05`).
  3. Isi **Target Race 2 (Opsional)** atau klik **`⏭️ Lewati Race 2`**.
  4. Isi **VDOT** saat ini (contoh: `36`) atau pilih **`🔍 Belum tahu`**.
  5. Pilih Mode Plan: **`📋 BYOP`** (kirim teks/file `.md` -> preview -> **`✅ Konfirmasi & Kunci Plan`**) atau **`⚙️ Auto-Generate`**.
- Di setiap langkah tersedia tombol **`❌ Batal`** (atau ketik `/cancel`).

### `/connect_garmin` — Menghubungkan Akun Garmin
**Kapan dipakai:** Setelah `/start`, atau saat mengganti akun Garmin.
- **Alur:**
  1. Masukkan **Email Garmin**.
  2. Masukkan **Password Garmin** *(pesan chat password langsung dihapus otomatis oleh bot)*.
  3. Jika akun memakai 2FA, bot otomatis meminta **Kode 2FA** dari email/authenticator.
  4. Token sesi dienkripsi dan disimpan ke Supabase agar bot tidak login SSO berulang kali.

---

## 2. Penggunaan Harian & Evaluasi Latihan

### `/sync [tanggal]` — Tarik & Evaluasi Lari (Terbaru / Tanggal Tertentu)
**Kapan dipakai:** Tepat setelah selesai lari dan jam Garmin sudah sinkron ke aplikasi Garmin Connect, atau kapan saja ingin mengevaluasi lari di tanggal tertentu (misal `/sync 2026-12-20`, `/sync 20-12-2026`, atau `/sync kemarin`).
- **Yang dilakukan bot:**
  - Jika tanpa tanggal (`/sync`): menarik lari terbaru + riwayat S&C 5 hari terakhir + data tidur & RHR hari itu.
  - Jika menyertakan tanggal (`/sync [tanggal]`): mengambil **seluruh sesi lari** pada tanggal tersebut dan mengevaluasinya **satu per satu secara berurutan** dengan *baseline* historis yang dihitung mundur relatif terhadap tanggal lari itu.
  - Jika sesi pada tanggal tersebut sudah pernah dievaluasi, bot langsung menampilkan hasil dari cache database disertai tombol **`🔄 Evaluasi Ulang`** (hemat kuota & instan).
  - Mendeteksi jenis sesi (`Easy Run`, `Quality Session`, atau `Long Run`), menghitung *GAP*, *Efficiency Factor*, *Cardiac Drift*, asimetri *GCT Balance*, utang tidur, serta jarak waktu dari sesi S&C terakhir.
  - Mengirim evaluasi format **Signal-First (`🟢`/`🟡`/`🔴`) + 2-Mode Skeleton** (polos tanpa pertanyaan penutup).
- **Otomatis:** Tanpa mengetik `/sync`, scheduler mengecek aktivitas baru setiap **1 jam** dan langsung mengirim evaluasi jika ada lari baru.

### `/log_sc` — Catat Strength Training Manual
**Kapan dipakai:** Jika Anda latihan beban (*S&C Performance*) di rumah/gym **tanpa** merekam aktivitasnya di jam Garmin.
- **Cara pakai:** Ketuk `/log_sc` (atau tombol **`🏋️ Catat S&C`** di `/start`) untuk langsung memilih tombol **`Lower Body Berat`**, **`Upper / Core`**, atau **`Full Body S&C`**, atau ketik manual `/log_sc Dumbbell Lower`.
- **Efek:** Bot tetap memperhitungkan jarak waktu S&C terhadap sesi *Speed/VO2max* dan *Long Run* berikutnya.

### `/rest` — Catat Hari Istirahat / Sakit
**Kapan dipakai:** Saat mengambil *rest day* tambahan, pemulihan otot, atau sedang sakit.
- **Cara pakai:** Ketuk `/rest` (atau tombol **`🛌 Catat Rest/Sakit`** di `/start`) untuk memilih tombol **`Rest Terencana`**, **`Pemulihan Otot / Sendi`**, atau **`Sakit / Kurang Tidur`**, atau ketik manual `/rest Demam`.
- **Efek:** Tercatat di laporan mingguan (`/meso`) sehingga ketiadaan sesi terbaca sebagai pemulihan terencana, bukan tanpa keterangan.

---

## 3. Evaluasi Mingguan, Target Race & Manajemen Plan

### `/meso` — Evaluasi Mingguan & Blok Aktif (Tingkat Meso)
**Kapan dipakai:** Kapan saja ingin mengecek progres pekan berjalan (Senin–hari ini), sisa kuota latihan, dan kesesuaian S&C.
- **Isi laporan:** Ketercapaian kuota (`easy`, `quality`, `long_run`, `strength`), total kilometer, status jeda S&C (*Dicharry/Daniels*), tren tidur & RHR pekan ini, dan saran pembagian sisa sesi (tanpa menyalahkan hari bergeser & tetap patuh *Never Double Up*).
- **Otomatis:** Dikirim rutin setiap **Minggu pukul 20:00 WIB**.

### `/makro` — Lintasan Target Race & Tren Jangka Panjang (Tingkat Makro)
**Kapan dipakai:** Ingin melihat gambaran besar apakah progres kebugaran Anda mengarah tepat ke Target Race 1 (dan Race 2).
- **Isi laporan:** Hitung mundur pekan menuju race (dengan label `~Estimasi` jika tanggal masih perkiraan bulan), tren *Efficiency Factor* 30–90 hari, dan penilaian kesiapan VDOT.

### `/plan` — Kelola Training Block & Tanggal Race
**Kapan dipakai:** Ingin melihat blok aktif, memperbarui/mengganti plan BYOP, atau mengubah tanggal race ketika tanggal resmi keluar.
- **Tombol aksi di `/plan`:**
  - **`📋 Import / Ganti Plan BYOP`**: Paste teks/kirim `.md` baru -> preview -> **`✅ Konfirmasi & Kunci Plan`**.
  - **`📅 Ubah Tanggal Race`**: Pilih Race 1/2 -> masukkan `YYYY-MM-DD` atau `YYYY-MM` *(jika mode Auto, blok otomatis dihitung ulang)*.
  - **`🔄 Hitung Ulang Auto-Plan`**: Menghitung ulang seluruh fase Jack Daniels dari target race Anda.

---

## 4. Pengaturan & Utilitas

### `/settings` — Pengaturan Akun
- **`🎯 Profil VDOT & Pace`**: Menampilkan nilai VDOT aktif, mapping target pace **per km (`min/km`)** untuk seluruh zona latihan Jack Daniels (**E**, **M**, **T**, **I**, **R**), serta zona Heart Rate aktif (prioritas diambil dari profil Garmin, dengan *fallback* kalkulasi *HR Max*).
- **`🌅 Cek Readiness`** *(tersedia di menu `/start` & `/settings`)*: Menilai kesiapan latihan hari ini secara instan dari kombinasi durasi tidur (termasuk utang tidur 2 malam), RHR vs baseline 14 hari, HRV Status, jeda 48 jam S&C *Lower Body*, serta jadwal *Training Block* aktif untuk menghasilkan vonis menu hari ini.
- Toggle **🌅 Morning Check (`ON`/`OFF`)**: Jika `ON`, bot otomatis mengirim laporan *Morning Readiness* setiap pagi (pukul `05:00`–`09:00` WIB hingga data tidur Garmin masuk).
- **`🎯 Update VDOT`** & **`📥 Tarik Riwayat 90 Hari`**.
- **`🔄 Re-connect Garmin`**: Memperbarui sesi/login Garmin jika token kedaluwarsa.

### `/cancel`
Membatalkan proses input/wizard yang sedang berlangsung kapan saja.

---

## 5. Daftar Menu untuk `@BotFather` (`/setcommands`)
Salin daftar ini ke `@BotFather` -> `/setcommands` agar tombol **Menu** di pojok kiri bawah Telegram terisi rapi:

```text
sync - Tarik & evaluasi lari terbaru atau /sync tanggal
meso - Evaluasi progres mingguan dan kuota sesi
makro - Evaluasi lintasan target race dan tren VDOT
plan - Lihat blok aktif, import plan, atau ubah tanggal race
log_sc - Catat sesi Strength Training manual
rest - Catat hari istirahat atau sakit
settings - Pengaturan Morning Check dan koneksi Garmin
connect_garmin - Hubungkan atau sambungkan ulang akun Garmin
start - Daftar profil baru paceLab
cancel - Batalkan proses yang sedang berjalan
```
