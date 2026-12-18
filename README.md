# paceLab

**paceLab** adalah bot pelatih lari & performa di Telegram berbasis *sport science* (Jack Daniels' *Running Formula*, Jay Dicharry's *Running Rewired*, dan Jeff Nippard's *Body Recomposition*) yang terintegrasi dengan data Garmin dan ditenagai oleh Gemini.

## Tujuan Utama Proyek
Merombak konsep coach bot dari "pembaca laporan harian yang kaku" menjadi **pelatih analitis yang dinamis, berorientasi tren, dan multi-user**:
1. **Anomaly & Gap Hunter:** Mengevaluasi celah latihan, *cardiac drift*, tren *Efficiency Factor*, dan anomali biomekanika—bukan sekadar membacakan ulang angka Garmin.
2. **Connected 2-Race Timeline:** Periodisasi dinamis yang menghubungkan dua target race berurutan secara adaptif.
3. **Multi-User Ready:** Memisahkan konfigurasi user dari `.env` ke database terenkripsi agar bot bisa digunakan oleh banyak pelari.

## Dokumentasi Perencanaan (`docs/`)
Semua hasil diskusi desain (Tahap 1–5) disimpan di folder `docs/` agar konteks pengembangan tetap terjaga di perangkat mana pun:
- [ROADMAP.md](docs/ROADMAP.md) — Peta jalan pengembangan 6 tahap & status terkini.
