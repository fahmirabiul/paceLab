# Tahap 3: Kurasi Knowledge Base & Engine Periodisasi (`paceLab`)

Dokumen ini mengatur bagaimana ilmu kepelatihan dipecah secara modular agar efisien bagi Gemini, serta aturan algoritma *Connected 2-Race Periodization*.

---

## 1. Arsitektur Knowledge Base (*Context Injection*)
Untuk mencegah prompt membengkak dan menjaga ketajaman analisis, sumber buku utuh disimpan di `knowledge/sources/` sedangkan modul ringkas yang dibaca bot saat *runtime* disimpan di `knowledge/modules/`:

- **Perpustakaan Referensi (`knowledge/sources/`):**
  - `daniels-running-formula.md` *(termasuk aturan hierarki race & periodisasi 2-race)*
  - `running-rewired-jay-dicharry.md`
  - `the-ultimate-guide-to-body-recomposition-jeff-nipard.md`

- **Modul Runtime (`knowledge/modules/`):**
  1. **Core Physiology (`01_daniels_core.md` — Selalu Aktif):**
     - Hukum *Least-Stress*, *GAP > Raw Pace*, zona VDOT (E/M/T/I/R), *Cardiac Drift*, batas *Long Run ≤ 30% / 150 menit*, *3–4 Week Volume Lockout*, dan aturan *Never Double Up*.
  2. **Modul Biomekanika & Cedera (`02_dicharry_biomechanics.md` — Kondisional):**
     - Kapan disuntikkan: Hanya saat Python mendeteksi anomali biomekanika (*GCT Balance* miring >1.5%, *Cadence* anjlok, atau *downhill eccentric load* tinggi) atau saat sesi khusus Prehab.
  3. **Modul S&C & Rekomposisi (`03_nippard_sc_recomp.md` — Kondisional):**
     - Kapan disuntikkan: Hanya pada perintah evaluasi mingguan (*Meso*), pengecekan kuota S&C **Lower Body beban berat** (jeda $\ge 48$ jam sebelum Quality/Long Run; sesi *Upper Body/Core/Ringan* tidak memicu blokir), dan strategi nutrisi/rekomposisi.

- **Mekanisme *On-Demand Lookup* & *Knowledge Cache* (Penanganan Kasus Baru):**
  1. Jika muncul kasus khusus di luar `knowledge/modules/` (misal: penyesuaian suhu panas, strategi *taper* spesifik, atau cedera tertentu), Python melakukan *Section Lookup* berbasis heading/kata kunci ke `knowledge/sources/` dan hanya mengambil sub-bab yang relevan.
  2. Intisari aturan dari kasus baru tersebut disimpan ke tabel `knowledge_cache` di Supabase berdasarkan tag/topik kasusnya, sehingga jika kasus yang sama muncul lagi, bot langsung mengambil dari cache tanpa perlu membaca ulang file sumber yang besar.
  3. File `knowledge/modules/*.md` tetap terjaga bersih (hanya diperbarui melalui kurasi repo, bukan diedit otomatis oleh bot).

---

## 2. Engine Periodisasi Dinamis (1 atau 2 Target Race)

### A. Hierarki & Input User
- **Target Race 1 (Primary / A-Race):** Prioritas utama penentuan siklus puncak dan *taper* penuh (wajib: jarak & tanggal).
- **Target Race 2 (Secondary / B-Race atau Lanjutan):** Opsional (jarak & tanggal).

### B. Backward Scheduling (Jack Daniels 4 Fase)
Sistem menghitung mundur dari tanggal **Race 1**:
1. **Fase I (Base / Foundation):** Volume aerobik (`E`).
2. **Fase II (Early Quality):** Kecepatan & mekanika lari (`R-Pace` & Strides).
3. **Fase III (Transition Quality):** $\text{VO}_2\text{max}$ & ambang laktat (`I` & `T`).
4. **Fase IV (Peak & Taper):** Spesifik lomba (`M`/`T`/`I`) dan penurunan volume.

**Batas Aman Algoritma:**
- **Persiapan > 24 minggu:** Kelebihan minggu dialokasikan memperpanjang **Fase I (Base)**, bukan Fase III.
- **Persiapan < 8 minggu:** Potong Fase I & II, fokus pemeliharaan aerobik ringan + **Fase III/IV** (spesifik & *taper*).

### C. Jembatan Antara Race 1 -> Race 2
- **Transisi / Recovery:** Setelah Race 1 selesai, otomatis masuk masa pemulihan **1–2 minggu** dengan volume ringan (proporsional dengan jarak Race 1).
- **Kalkulasi Ulang Menuju Race 2:**
  - Sisa waktu $\ge 12\text{--}16$ minggu -> Masuk ke **Fase II/III**.
  - Sisa waktu $< 8$ minggu -> Masuk ke **Fase III/IV** (spesifik & *taper*).

---

## 3. Aturan Update VDOT & Fleksibilitas Mingguan

### A. Update VDOT
- **Trigger Naik:** Dari hasil *Time Trial (5K/10K)* atau *Race* resmi dari Garmin (dikonfirmasi user).
- **Lockout Kenaikan:** VDOT tidak dinaikkan setiap minggu; minimal setelah **4–6 minggu** latihan konsisten atau lewat bukti TT/Race valid.
- **Safety Rule (Turun):** Jika absen lari $> 10\text{--}14$ hari (sakit/cedera/libur panjang), sistem menyarankan penurunan VDOT sementara sebesar **1–2 poin**.

### B. Prioritas Pemangkasan Sesi, Jadwal Fleksibel & *Never Double Up*
- **Periodisasi Mingguan > Kunci Hari:** Jadwal mingguan berfokus pada ketercapaian kuota mingguan (*Weekly Quota*), bukan mengunci mati hari kalender. Jika user menggeser hari latihan karena kesibukan atau ada hari yang kosong, bot **tidak boleh menyalahkan** (cukup menyinggung netral dan menjaga prioritas mingguan).
- **Prioritas Pemangkasan:** Jika waktu sempit atau kurang tidur: `1. Long Run` > `2. Quality / Easy + Strides` > `3. Easy Murni`.
- **Never Double Up:** Sesi terlewat **tidak pernah digabung** ke hari berikutnya.
- **Prehab Fleksibel:** Sesi Prehab tidak ditagih sebagai kuota terpisah; muncul sebagai rekomendasi saat terdeteksi anomali biomekanika/kelelahan.
