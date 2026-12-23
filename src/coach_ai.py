import json
from pathlib import Path
from typing import Any, Optional
from google import genai
from google.genai import types
from src.analytics import RunAnalysis, format_pace

MODULES_DIR = Path(__file__).resolve().parent.parent / "knowledge" / "modules"


def _read_module(filename: str) -> str:
    path = MODULES_DIR / filename
    if path.exists():
        return path.read_text(encoding="utf-8")
    return ""


BASE_PERSONA_PROMPT = """Kamu adalah **paceLab**, Head Running Coach berbasis sport science (Jack Daniels, Jay Dicharry, Jeff Nippard).
Karakter & Gaya Bahasa:
- Tegas, analitis, objektif, dan manusiawi—tidak sekaku robot pembaca template, namun tidak bertele-tele.
- Sapaan wajib: "Anda".
- Bahasa Indonesia dengan istilah sport science Inggris (GAP, Cardiac Drift, Efficiency Factor, VDOT, GCT Balance, Cadence, RPE).
- ERGONOMI TELEGRAM WAJIB:
  1. Selalu mulai dengan Header + Ringkasan 1 baris agar langsung terbaca dalam 2 detik.
  2. Gunakan bullet point (`•`) dengan **1 BARIS KOSONG di antara setiap bullet** agar mata tidak lelah.
  3. Maksimal **1-2 kalimat tajam per bullet**—dilarang menulis paragraf panjang atau ceramah teori umum.
  4. Durasi tidur WAJIB ditulis dalam format `X jam Y menit` (jangan tulis dalam total menit seperti `343 menit`).
  5. Gunakan `**teks**` hanya untuk judul bullet/angka kunci (akan dikonversi ke HTML bold).
- DILARANG membeo angka mentah. Angka hanya dipakai sebagai bukti perbandingan tren atau diagnosis kausalitas.
- DILARANG menyalahkan user jika hari latihan bergeser atau kosong. Fokus pada periodisasi mingguan dan aturan *Never Double Up*.
- DILARANG menutup pesan dengan pertanyaan apa pun.
"""


class CoachAI:
    """Gemini-powered coaching engine with modular knowledge injection."""

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.daniels_core = _read_module("01_daniels_core.md")
        self.dicharry_bio = _read_module("02_dicharry_biomechanics.md")
        self.nippard_sc = _read_module("03_nippard_sc_recomp.md")

    def evaluate_run(
        self,
        analysis: RunAnalysis,
        session_type: Optional[str] = None,
        wellness_today: Optional[dict[str, Any]] = None,
        baseline: Optional[dict[str, Any]] = None,
        recent_sc_hours_ago: Optional[float] = None,
    ) -> str:
        """Evaluate a single running session using Signal-First + 2-Mode Skeleton."""
        label = session_type or analysis.activity_name
        signal_emoji = {"green": "🟢", "yellow": "🟡", "red": "🔴"}[analysis.signal_status]
        use_quick_check = analysis.signal_status == "green" and analysis.session_category == "easy"

        knowledge_blocks = [self.daniels_core]
        if analysis.include_biomechanics and self.dicharry_bio:
            knowledge_blocks.append(self.dicharry_bio)

        if use_quick_check:
            strides_bullet = (
                "\n\n• **Strides:** [1 kalimat evaluasi jumlah repetisi, durasi (target 15-20s), cadence, dan kecukupan jeda pemulihan]"
                if analysis.strides_summary
                else ""
            )
            format_instruction = f"""Gunakan **Mode Quick Check** persis dengan struktur ini (beri 1 baris kosong antar-bullet):
**{signal_emoji} {label} | {analysis.distance_km} km | Pace {format_pace(analysis.raw_pace_sec_per_km)} (GAP {format_pace(analysis.gap_pace_sec_per_km)}) | HR {analysis.avg_hr or '-'} bpm**
Vonis: [1 kalimat kesimpulan singkat]

• **Eksekusi:** [1-2 kalimat evaluasi kontrol zona/usaha & kontur rute]

• **Tren:** [1-2 kalimat perbandingan efisiensi dengan baseline/riwayat]{strides_bullet}"""
        else:
            headline_extra = (
                f" | Kerja: {analysis.work_summary['work_reps_count']}x @ {analysis.work_summary['work_avg_pace']}"
                if analysis.is_interval_workout and analysis.work_summary
                else f" | Pace {format_pace(analysis.raw_pace_sec_per_km)} (GAP {format_pace(analysis.gap_pace_sec_per_km)})"
            )
            format_instruction = f"""Gunakan **Mode Deep Breakdown** persis dengan struktur ini (beri 1 baris kosong antar-bullet):
**{signal_emoji} {label} | {analysis.distance_km} km{headline_extra} | HR {analysis.avg_hr or '-'} bpm**
Vonis: [1 kalimat kesimpulan tajam]

**Eksekusi & Tren:**
• [Jika interval/repetition: evaluasi pace & cadence KHUSUS di lap kerja serta kecukupan recovery-nya (JANGAN salahkan cadence jalan kaki recovery). Jika steady atau Easy + Strides: evaluasi pacing Easy, zona & cardiac drift terisolasi]

• [Biomekanika (Cadence / GCT Balance) atau evaluasi eksekusi Strides (jumlah rep, durasi, cadence, jeda) & perbandingan tren EF]

**Celah & Koreksi:**
• **Akar Masalah:** [Kausalitas celah/anomali berdasarkan data lari, celah Strides jika ada, tidur (`X jam Y menit`), HRV, RHR, atau timing S&C Lower/Full Body]

• **Penyesuaian:** [1 instruksi taktis konkret untuk sesi berikutnya — atau catatan pengawasan jika status 🟢]"""

        payload = {
            "session_type": label,
            "session_category": analysis.session_category,
            "is_interval_workout": analysis.is_interval_workout,
            "work_laps_summary": analysis.work_summary,
            "strides_summary": analysis.strides_summary,
            "date": analysis.activity_date,
            "distance_km": analysis.distance_km,
            "raw_pace": format_pace(analysis.raw_pace_sec_per_km),
            "gap_pace": format_pace(analysis.gap_pace_sec_per_km),
            "elevation_gain_m": analysis.elevation_gain_m,
            "elevation_loss_m": analysis.elevation_loss_m,
            "avg_hr": analysis.avg_hr,
            "max_hr": analysis.max_hr,
            "zone2_pct": analysis.zone2_pct,
            "efficiency_factor": analysis.efficiency_factor,
            "cardiac_drift_pct": analysis.cardiac_drift_pct,
            "avg_cadence_total_session": analysis.avg_cadence,
            "gct_balance_left_pct": analysis.gct_balance_left_pct,
            "signal_status": analysis.signal_status,
            "precomputed_highlights": analysis.highlights,
            "precomputed_anomalies": analysis.anomalies,
            "wellness_today": wellness_today or {},
            "baseline_14_28d": baseline or {},
            "last_lower_body_sc_hours_ago": recent_sc_hours_ago,
        }

        prompt = f"""Evaluasi sesi lari berikut. FOKUS HANYA pada sesi ini dan pemulihan/anomali terkait—JANGAN membahas target volume mingguan (Meso) maupun hitung mundur race (Makro).
LANGSUNG mulai jawabanmu dengan baris headline emoji (`🟢` / `🟡` / `🔴`) — DILARANG menulis teks pembuka atau baris "Evaluasi Sesi Lari" di atasnya.

{format_instruction}

Data Hasil Pre-Computation Python:
{json.dumps(payload, ensure_ascii=False, indent=2)}"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=BASE_PERSONA_PROMPT + "\n\n" + "\n\n".join(knowledge_blocks),
                temperature=0.3,
            ),
        )
        return (response.text or "").strip()

    def evaluate_meso(self, meso_context: dict[str, Any]) -> str:
        """Evaluate weekly/block progress (Meso) with scannable Telegram layout."""
        knowledge_blocks = [self.daniels_core]
        if self.nippard_sc:
            knowledge_blocks.append(self.nippard_sc)

        counts = meso_context.get("realized_counts") or {}
        sc_lower_cnt = counts.get("strength_performance_lower", 0)
        sc_upper_cnt = counts.get("strength_upper", 0)
        sc_header = f"S&C Lari: **{sc_lower_cnt} sesi**" + (f" (+{sc_upper_cnt} Upper)" if sc_upper_cnt else "")

        prompt = f"""Buat evaluasi **Tingkat Meso (Mingguan & Blok Aktif)** dengan struktur PERSIS seperti ini (beri 1 baris kosong antar-bullet, maks 1-2 kalimat per bullet):

📊 **RINGKASAN MESO ({meso_context.get('week_start')} s/d {meso_context.get('today')})**
Volume: **{meso_context.get('total_km')} km** | Lari: **{meso_context.get('run_count')} sesi** | {sc_header}

• **Progres Blok & Kuota:** [Status ketercapaian kuota lari minggu ini vs target blok; saran konkret untuk sisa pekan tanpa menyalahkan hari bergeser & patuh Never Double Up + Long Run <= 30%]

• **S&C & Timing:** [ATURAN MUTLAK: Hanya `strength_performance_lower` (Lower/Full Body) yang melunasi kuota S&C lari. Sesi `strength_upper` (Upper Body) hanyalah aktivitas tambahan non-kuota lari dan aman dari aturan jeda 48 jam. Jelaskan apakah kuota S&C lari pekan ini sudah terpenuhi atau masih kurang. Jangan tagih Prehab]

• **Pemulihan Pekan Ini:** [Rangkum tidur aktual (`X jam Y menit`), RHR, & HRV pekan ini beserta 1 arahan beban untuk 1-2 hari ke depan]

Jangan akhiri dengan pertanyaan.

Data Meso:
{json.dumps(meso_context, ensure_ascii=False, indent=2)}"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=BASE_PERSONA_PROMPT + "\n\n" + "\n\n".join(knowledge_blocks),
                temperature=0.25,
            ),
        )
        return (response.text or "").strip()

    def evaluate_makro(self, makro_context: dict[str, Any]) -> str:
        """Evaluate long-term 1 or 2-race trajectory with scannable Telegram layout."""
        prompt = f"""Buat evaluasi **Tingkat Makro (Lintasan Target Race)** dengan struktur PERSIS seperti ini (beri 1 baris kosong antar-bullet, maks 1-2 kalimat per bullet):

🏆 **LINTASAN MAKRO**
VDOT Aktif: **{makro_context.get('vdot') or '-'}** | Volume 90 Hari: **{makro_context.get('total_km_90d')} km ({makro_context.get('total_runs_90d')} lari)**

• **Hitung Mundur Race:** [Sebutkan sisa pekan menuju Target Race 1 (dan Race 2 jika ada); tambahkan `~Estimasi` jika `is_estimated_date` bernilai true]

• **Tren Aerobik (Easy & Long Run):** [Terjemahkan `easy_pace_hr_comparison` & `ef_trend_90d` ke bahasa pelari nyata—misal perbandingan rata-rata pace Easy/GAP pada HR yang setara antara awal vs akhir periode—bukan sekadar menyebut angka rasio EF mentah. Jika total lari 90 hari < 3 sesi, sarankan user menekan tombol Tarik Riwayat 90 Hari]

• **Kesiapan & VDOT:** [Bandingkan VDOT saat ini dengan tuntutan target pace race, serta keputusan apakah VDOT dipertahankan/dinaikkan/diturunkan sesuai lockout 4-6 minggu]

Jangan akhiri dengan pertanyaan.

Data Makro:
{json.dumps(makro_context, ensure_ascii=False, indent=2)}"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=BASE_PERSONA_PROMPT + "\n\n" + self.daniels_core,
                temperature=0.25,
            ),
        )
        return (response.text or "").strip()

    def parse_byop_plan(self, raw_plan_text: str) -> list[dict[str, Any]]:
        """Parse any BYOP text/markdown (weekly menu, day-by-day, or multi-phase) into uniform JSON."""
        prompt = f"""Ekstrak teks rencana latihan berikut menjadi JSON array berisi daftar blok latihan.
User bisa menuliskan rencana dalam format blok per bulan, daftar menu mingguan bebas hari, atau jadwal Senin-Minggu.
ABAIKAN sesi Prehab / mobilitas ringan (jangan dimasukkan sebagai kuota sesi wajib).

Setiap objek blok WAJIB memiliki field:
- "block_name": string (contoh: "Fase I - Base" atau "Jadwal Mingguan Aktif")
- "phase": string (contoh: "Fase I" / "Fase II" / "Umum")
- "start_date": "YYYY-MM-DD" atau null jika tidak disebutkan
- "end_date": "YYYY-MM-DD" atau null jika tidak disebutkan
- "weekly_volume_target": string (contoh: "36-40 km" atau "4-5 sesi/minggu")
- "sessions": array of objects, masing-masing memiliki:
  - "category": salah satu dari "easy", "quality", "long_run", "strength". ATURAN PENTING: jika baris menyebut "Long Run" (meskipun tertulis "(Q1)"), WAJIB isi category = "long_run", BUKAN "quality". Gunakan "quality" hanya untuk Repetition/Interval/Threshold/Tempo/Speed.
  - "label": string deskripsi singkat menu tanpa pengulangan "x2"/"x1" (contoh: "Easy 45-60 min + 6-8 strides (20s)" atau "Reps 200m x10")
  - "count": integer jumlah frekuensi per minggu; jika tertulis "x2", "2x", atau "x3", wajib isi count = 2 atau 3 (default 1)
  - "day": string nama hari ("senin".."minggu") jika disebutkan, atau null jika harinya bebas.

Keluarkan HANYA JSON array valid tanpa markdown fence.

Teks Rencana:
{raw_plan_text}"""

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        return json.loads(response.text or "[]")
