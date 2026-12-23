# Tahap 4: Data Pipeline, Anomaly Detection Engine & Skema Database (`paceLab`)

Dokumen ini menetapkan alur penarikan data Garmin, perhitungan anomali di Python (*Pre-Computation Layer*), kebijakan kepemilikan *Training Block*, dan skema tabel Supabase.

---

## 1. Kebijakan Kepemilikan Training Block & VDOT (Hybrid)

### A. Kepemilikan Training Block (Per-User)
1. **Mode BYOP (*Bring Your Own Plan*):**
   - Diperuntukkan bagi user yang sudah memiliki rencana latihan sendiri (baik berupa daftar menu mingguan bebas hari, jadwal `Senin–Minggu`, maupun fase blok).
   - **Struktur Seragam (`Weekly Quota + Optional Day`):** Parser AI mengubah teks/file `.md` menjadi objek sesi terstandar (`category`: `easy`/`quality`/`long_run`/`strength`, `label`, `count`, `day` opsional atau `null`). Sesi *Prehab* tidak dihitung sebagai kuota wajib terpisah.
   - **Aturan Proteksi (*Read-Only Plan* & Non-Punitive):** Bot dilarang mengubah isi *Training Block* di database dan tidak menghakimi jika hari lari bergeser atau kosong. Fokus evaluasi adalah periodisasi mingguan dan saran penyesuaian taktis saat ada *Red Flag*.
2. **Mode Auto-Generate:**
   - Diperuntukkan bagi user baru yang belum memiliki *training block*. Bot menyusun blok latihan otomatis menggunakan *Engine Periodisasi Jack Daniels* (Tahap 3), serta mendukung tanggal race estimasi (`is_estimated_date`).

### B. Penentuan VDOT Awal (Hybrid)
- **Auto-Scan Garmin:** Bot memindai riwayat aktivitas 90 hari terakhir untuk mengusulkan VDOT awal (bagi user yang belum tahu VDOT-nya).
- **Input Manual:** User yang sudah mengetahui VDOT atau hasil *Time Trial* (5K/10K) dapat langsung menginput secara manual.

---

## 2. Data Garmin yang Ditarik (`garminconnect`)
1. **Aktivitas Lari (*Running*):**
   - Jarak, durasi, *Raw Pace*, *Elevation Gain/Loss*, *GAP* (atau kalkulasi estimasi GAP di Python dari data elevasi).
   - *Avg HR*, *Max HR*, distribusi waktu per *HR Zone* (Z1–Z5).
   - *Running Dynamics:* *Cadence*, *GCT*, *GCT Balance* (kiri/kanan), *Vertical Oscillation (VO)* *(bersifat opsional/graceful fallback jika jam user tidak mendukung)*.
   - *Splits / Laps:* Data per-km atau per-lap untuk membandingkan paruh 1 vs paruh 2, serta memfilter lap jalan kaki *recovery* (`< 135 spm`).
2. **Aktivitas Strength / S&C:**
   - Menarik aktivitas *Strength Training* dari Garmin untuk mendeteksi jadwal latihan beban dan mengawal aturan jeda minimal 48 jam sebelum *Quality/Long Run* khusus untuk **S&C Lower Body beban berat** (*Upper Body/Core/Ringan* tidak memblokir sesi lari).
3. **Wellness Harian:**
   - Durasi tidur aktual (jam & menit), *Sleep Score* (pelengkap), *Resting Heart Rate (RHR)*, serta *HRV Status* / *Body Battery* (jika tersedia).
4. **Profil & Zona HR (`get_heart_rate_zones`):**
   - Menarik konfigurasi zona HR (Z1–Z5) langsung dari akun Garmin user jika sudah diset. Jika kosong/tidak tersedia di Garmin, sistem otomatis **fallback** menghitung zona dari *HR Max* user.

---

## 3. Pre-Computation & Anomaly Detection Rules (Python -> Gemini)
Python menghitung metrik berikut dan menentukan status sinyal (`🟢` / `🟡` / `🔴`) sebelum memanggil Gemini:

1. **Efficiency Factor (EF) & Tren 14–28 Hari:**
   - Rumus: `Kecepatan GAP (meter/menit) ÷ Avg HR`.
   - Dibandingkan dengan rata-rata EF 14–28 hari terakhir pada tipe sesi yang sama.
2. **Cardiac Drift (Paruh 1 vs Paruh 2):**
   - `< 5%`: Aman (`🟢`) | `5% – 10%`: Celah hidrasi/panas (`🟡`) | `> 10%`: Drift berlebih (`🔴`).
3. **Kepatuhan Zona & *Downhill Exception*:**
   - Pada *Easy Run*, kebocoran >20% durasi ke Zone 3/4 -> `🟡`/`🔴`.
   - *Pengecualian Turunan:* Raw pace cepat di akhir sesi karena turunan curam **tetapi** GAP & HR tetap di Zone 2 dengan cadence tinggi -> tetap `🟢`.
4. **Anomali Biomekanika & Deteksi `Easy + Strides`:**
   - *GCT Balance* selisih `> 1.5%` -> `🟡`/`🔴`.
   - *Cadence* turun signifikan di 20% akhir sesi (setelah memfilter lap jalan kaki).
   - **Deteksi `Easy Run + Strides` (*Time-Series* + Fallback Lap Manual):** Memindai data *time-series* `get_activity_details` ($\ge 3$ lonjakan berpola berdurasi `10–35s`, cadence naik $\ge +12\text{ spm}$ atau $\ge 185\text{ spm}$, kecepatan naik $\ge 20\%$ dari *baseline* Easy, dan jeda pemulihan). Segmen Strides & jedanya **diisolasi** dari kalkulasi EF & Cardiac Drift, kategori sesi tetap `easy`, dan celah Strides (durasi $>25\text{--}30\text{s}$ atau jeda $<35\text{s}$) dievaluasi tersendiri.
5. **Recovery & Utang Tidur:**
   - Tidur aktual `< 7 jam` (1 malam = `🟡`; `< 6 jam` atau 2+ malam beruntun = `🔴`).
   - *RHR* naik `≥ +5 bpm` di atas baseline 14 hari -> `🟡`/`🔴`.
6. **Akurasi Konteks Historis (Evaluasi Tanggal Lampau):**
   - Saat mengevaluasi aktivitas pada tanggal tertentu di masa lalu, seluruh *baseline* (tren EF 14–28 hari, tidur malam sebelumnya, RHR hari sesi, serta cek jeda S&C 48 jam) dihitung secara kronologis **mundur relatif terhadap tanggal aktivitas tersebut**.

---

## 4. Strategi Sinkronisasi Garmin
- **Auto-Sync Berkala:** Scheduler mengecek aktivitas baru & data wellness harian secara otomatis; aktivitas lari baru yang belum dievaluasi langsung diproses dan dikirim ke Telegram user.
- **Manual Sync:** User dapat memicu sinkronisasi instan lewat command/tombol di Telegram kapan saja setelah selesai lari.

---

## 5. Skema Tabel Inti Supabase (Multi-User)
1. `users`: `chat_id` (PK), nama/profil fisik, `vdot`, `hr_zones`, `plan_mode` (`byop` / `auto`), `garmin_email`, `garmin_token_encrypted`, `is_active`.
2. `race_goals`: `user_id` (FK), prioritas (`primary` / `secondary`), nama race, jarak, tanggal race, target pace.
3. `training_blocks`: `user_id` (FK), blok aktif, tanggal mulai/selesai, target volume mingguan, daftar sesi terstruktur (JSON), `is_locked` (`true` untuk BYOP).
4. `activity_logs`: `user_id` (FK), `garmin_activity_id` (unique), tanggal, tipe (`run` / `strength`), jarak, durasi, `gap_pace`, `avg_hr`, `ef`, `cardiac_drift`, `gct_balance`, `signal_status` (`green`/`yellow`/`red`), ringkasan evaluasi.
5. `wellness_logs`: `user_id` (FK), tanggal, `sleep_minutes`, `sleep_score`, `rhr`, `hrv_status`.
6. `knowledge_cache`: `topic_tag` (unique), ringkasan aturan kasus baru dari `knowledge/sources/`, `usage_count`, `updated_at`.
