import calendar
from datetime import date, timedelta
import math
import re
from typing import Any, Optional


def estimate_vdot_from_run(distance_km: float, duration_seconds: int) -> Optional[float]:
    """Estimate Jack Daniels VDOT from a run (>=3 km) using Daniels/Gilbert equations."""
    if distance_km < 3.0 or duration_seconds <= 0:
        return None
    dist_m = distance_km * 1000.0
    t_min = duration_seconds / 60.0
    v = dist_m / t_min  # meters per min
    vo2 = -4.60 + 0.182258 * v + 0.000104 * (v**2)
    pct_vo2max = (
        0.8
        + 0.1894393 * math.exp(-0.012778 * t_min)
        + 0.2989558 * math.exp(-0.1932605 * t_min)
    )
    if pct_vo2max <= 0:
        return None
    vdot = round(vo2 / pct_vo2max, 1)
    if 20.0 <= vdot <= 85.0:
        return vdot
    return None


def parse_distance_km(raw_dist: str) -> float:
    """Parse flexible distance like '10', '10km', '21,1', or '21.1 km'."""
    cleaned = re.sub(r"\s*km?$", "", raw_dist.strip().lower()).replace(",", ".")
    val = float(cleaned)
    if val <= 0:
        raise ValueError("Jarak harus lebih dari 0.")
    return round(val, 2)


def parse_flexible_race_date(raw_str: str) -> tuple[str, bool]:
    """Parse 'YYYY-MM-DD' (exact) or 'YYYY-MM' (estimated mid-month) into (iso_date, is_estimated)."""
    cleaned = raw_str.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        date.fromisoformat(cleaned)
        return cleaned, False
    if re.fullmatch(r"\d{4}-\d{2}", cleaned):
        year, month = map(int, cleaned.split("-"))
        max_day = calendar.monthrange(year, month)[1]
        est_day = min(15, max_day)
        return date(year, month, est_day).isoformat(), True
    raise ValueError("Format tanggal harus YYYY-MM-DD atau YYYY-MM (estimasi bulan).")


def generate_auto_blocks(
    race1_name: str,
    race1_km: float,
    race1_date_str: str,
    race2_name: Optional[str] = None,
    race2_km: Optional[float] = None,
    race2_date_str: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Generate Jack Daniels 4-Phase training blocks with uniform Weekly Quota sessions."""
    today = date.today()
    r1_date = date.fromisoformat(race1_date_str)
    weeks_to_r1 = max(1, (r1_date - today).days // 7)

    blocks: list[dict[str, Any]] = []

    if weeks_to_r1 < 8:
        blocks.append(
            {
                "block_name": f"Persiapan Cepat: {race1_name}",
                "phase": "Fase III/IV (Specific & Taper)",
                "start_date": today.isoformat(),
                "end_date": r1_date.isoformat(),
                "weekly_volume_target": "30 - 40 km / minggu",
                "sessions": [
                    {"category": "long_run", "label": "Long Run (<= 30% volume, E-Pace)", "count": 1, "day": None},
                    {"category": "quality", "label": "Threshold T-Pace / Spesifik Lomba", "count": 1, "day": None},
                    {"category": "easy", "label": "Easy Run (HR Zone 2) + 6x Strides", "count": 2, "day": None},
                    {"category": "strength", "label": "Performance S&C (hindari <48j sebelum Quality)", "count": 1, "day": None},
                ],
            }
        )
    else:
        taper_w = 2 if race1_km <= 10.5 else 3
        p3_w = min(6, max(3, (weeks_to_r1 - taper_w) // 3))
        p2_w = min(6, max(3, (weeks_to_r1 - taper_w - p3_w) // 2))
        p1_w = max(2, weeks_to_r1 - taper_w - p3_w - p2_w)

        cursor = today
        specs = [
            (
                f"Blok 1 ({race1_name}): Base & Foundation",
                "Fase I (Base Aerobik)",
                p1_w,
                "32 - 38 km / minggu",
                [
                    {"category": "long_run", "label": "Long Run (<= 30% volume, E-Pace HR Zone 2)", "count": 1, "day": None},
                    {"category": "easy", "label": "Easy Run + 6x Strides 20s", "count": 2, "day": None},
                    {"category": "easy", "label": "Easy Run murni (HR Zone 2)", "count": 1, "day": None},
                    {"category": "strength", "label": "Performance S&C", "count": 1, "day": None},
                ],
            ),
            (
                f"Blok 2 ({race1_name}): Speed Economy",
                "Fase II (Initial Quality - R-Pace)",
                p2_w,
                "36 - 42 km / minggu",
                [
                    {"category": "quality", "label": "R-Pace (8x200m atau 6x400m, full recovery)", "count": 1, "day": None},
                    {"category": "long_run", "label": "Long Run (<= 30% volume, E-Pace)", "count": 1, "day": None},
                    {"category": "easy", "label": "Easy Run (HR Zone 2) + Strides", "count": 2, "day": None},
                    {"category": "strength", "label": "Performance S&C", "count": 1, "day": None},
                ],
            ),
            (
                f"Blok 3 ({race1_name}): Specific Quality",
                "Fase III (Threshold & Interval)",
                p3_w,
                "38 - 45 km / minggu",
                [
                    {"category": "quality", "label": "Threshold (Cruise Intervals / Tempo T-Pace)", "count": 1, "day": None},
                    {"category": "long_run", "label": "Long Run (<= 30% volume, E-Pace)", "count": 1, "day": None},
                    {"category": "easy", "label": "Easy Run (HR Zone 2)", "count": 2, "day": None},
                    {"category": "strength", "label": "Performance S&C", "count": 1, "day": None},
                ],
            ),
            (
                f"Blok 4 ({race1_name}): Peak & Taper",
                "Fase IV (Final Quality & Taper)",
                taper_w,
                "Turun 20-40% volume menuju hari-H",
                [
                    {"category": "quality", "label": "Race-Pace Sharpener ringan", "count": 1, "day": None},
                    {"category": "long_run", "label": "Long Run pendek (60-75 menit)", "count": 1, "day": None},
                    {"category": "easy", "label": "Easy Run singkat", "count": 2, "day": None},
                ],
            ),
        ]
        for name, phase, w_count, vol, sessions in specs:
            end = cursor + timedelta(weeks=w_count, days=-1)
            blocks.append(
                {
                    "block_name": name,
                    "phase": phase,
                    "start_date": cursor.isoformat(),
                    "end_date": end.isoformat(),
                    "weekly_volume_target": vol,
                    "sessions": sessions,
                }
            )
            cursor = end + timedelta(days=1)

    if race2_name and race2_date_str and race2_km:
        r2_date = date.fromisoformat(race2_date_str)
        rec_weeks = 1 if race1_km <= 10.5 else 2
        rec_start = r1_date + timedelta(days=1)
        rec_end = rec_start + timedelta(weeks=rec_weeks, days=-1)
        blocks.append(
            {
                "block_name": f"Transisi Pasca-{race1_name}",
                "phase": "Recovery Bridge",
                "start_date": rec_start.isoformat(),
                "end_date": rec_end.isoformat(),
                "weekly_volume_target": "50% volume normal (Easy murni)",
                "sessions": [
                    {"category": "easy", "label": "Easy Run ringan (tanpa Quality)", "count": 3, "day": None},
                ],
            }
        )
        bridge_start = rec_end + timedelta(days=1)
        rem_weeks = max(2, (r2_date - bridge_start).days // 7)
        blocks.append(
            {
                "block_name": f"Build-Up {race2_name}",
                "phase": "Fase III/IV (Spesifik Race 2)" if rem_weeks < 8 else "Fase II/III (Build-Up Race 2)",
                "start_date": bridge_start.isoformat(),
                "end_date": r2_date.isoformat(),
                "weekly_volume_target": "38 - 46 km / minggu (taper di 2 pekan akhir)",
                "sessions": [
                    {"category": "quality", "label": "Threshold / Marathon-Pace sesuai target Race 2", "count": 1, "day": None},
                    {"category": "long_run", "label": "Long Run progresif (<= 30% / max 150m)", "count": 1, "day": None},
                    {"category": "easy", "label": "Easy Run (HR Zone 2)", "count": 2, "day": None},
                ],
            }
        )

    return blocks
