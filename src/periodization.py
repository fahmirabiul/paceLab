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


def _velocity_for_vo2(target_vo2: float) -> float:
    """Invert Daniels-Gilbert oxygen cost equation -> running velocity (m/min)."""
    a = 0.000104
    b = 0.182258
    c = -(4.60 + target_vo2)
    discriminant = max(0.0, b * b - 4 * a * c)
    return (-b + math.sqrt(discriminant)) / (2 * a)


def _pace_sec_for_pct_vo2max(vdot: float, pct_vo2max: float) -> int:
    velocity_m_min = _velocity_for_vo2(vdot * pct_vo2max)
    return int(round((1000.0 / velocity_m_min) * 60.0))


def _format_sec_per_km(sec_per_km: int) -> str:
    m, s = divmod(max(1, int(round(sec_per_km))), 60)
    return f"{m}:{s:02d}/km"


def get_vdot_training_paces(vdot: float) -> dict[str, str]:
    """Return Jack Daniels E, M, T, I, R training paces strictly per kilometer."""
    if not (20.0 <= vdot <= 85.0):
        raise ValueError("VDOT harus berada di antara 20 sampai 85.")

    e_slow = _format_sec_per_km(_pace_sec_for_pct_vo2max(vdot, 0.59))
    e_fast = _format_sec_per_km(_pace_sec_for_pct_vo2max(vdot, 0.74))
    m_pace = _format_sec_per_km(_pace_sec_for_pct_vo2max(vdot, 0.80))
    t_pace = _format_sec_per_km(_pace_sec_for_pct_vo2max(vdot, 0.88))
    i_sec = _pace_sec_for_pct_vo2max(vdot, 0.98)
    i_pace = _format_sec_per_km(i_sec)
    # R-pace is ~6s/400m (~15s/km) faster than I-pace
    r_pace = _format_sec_per_km(max(120, i_sec - 15))

    return {
        "E": f"{e_fast} - {e_slow}",
        "M": m_pace,
        "T": t_pace,
        "I": i_pace,
        "R": r_pace,
    }


def calculate_hr_zones_from_max(hr_max: int) -> dict[str, Any]:
    """Compute 5 HR zones from HR Max using Jack Daniels / standard percentages."""
    return {
        "source": "hr_max_fallback",
        "hr_max": hr_max,
        "Z1": {"label": "Recovery", "min_bpm": int(round(hr_max * 0.50)), "max_bpm": int(round(hr_max * 0.64))},
        "Z2": {"label": "Easy / Aerobic", "min_bpm": int(round(hr_max * 0.65)), "max_bpm": int(round(hr_max * 0.79))},
        "Z3": {"label": "Marathon Pace", "min_bpm": int(round(hr_max * 0.80)), "max_bpm": int(round(hr_max * 0.87))},
        "Z4": {"label": "Threshold", "min_bpm": int(round(hr_max * 0.88)), "max_bpm": int(round(hr_max * 0.92))},
        "Z5": {"label": "VO2max / Interval", "min_bpm": int(round(hr_max * 0.93)), "max_bpm": hr_max},
    }


def normalize_garmin_hr_zones(
    raw_zones: Any, hr_max_fallback: Optional[int] = None
) -> Optional[dict[str, Any]]:
    """Normalize Garmin get_heart_rate_zones payload into Z1-Z5 dict."""
    if not raw_zones:
        return None

    selected = raw_zones
    if isinstance(raw_zones, list):
        running_item = next(
            (x for x in raw_zones if isinstance(x, dict) and str(x.get("sport", "")).upper() == "RUNNING"),
            None,
        )
        selected = running_item or next(
            (x for x in raw_zones if isinstance(x, dict) and ("zone1Floor" in x or "zones" in x)),
            None,
        )
        if not selected:
            return None

    if not isinstance(selected, dict):
        return None

    labels = ["Recovery", "Easy / Aerobic", "Marathon Pace", "Threshold", "VO2max / Interval"]
    if "zone1Floor" in selected:
        max_hr = int(selected.get("maxHeartRateUsed") or hr_max_fallback or 190)
        floors = [
            int(selected.get("zone1Floor") or round(max_hr * 0.50)),
            int(selected.get("zone2Floor") or round(max_hr * 0.65)),
            int(selected.get("zone3Floor") or round(max_hr * 0.80)),
            int(selected.get("zone4Floor") or round(max_hr * 0.88)),
            int(selected.get("zone5Floor") or round(max_hr * 0.93)),
        ]
        result: dict[str, Any] = {"source": "garmin_profile", "hr_max": max_hr}
        for idx, floor in enumerate(floors, start=1):
            ceil_bpm = (floors[idx] - 1) if idx < 5 else max_hr
            result[f"Z{idx}"] = {
                "label": labels[idx - 1],
                "min_bpm": floor,
                "max_bpm": max(floor, ceil_bpm),
            }
        return result

    zone_list = selected.get("zones")
    if isinstance(zone_list, list) and len(zone_list) >= 5:
        result = {"source": "garmin_profile"}
        for idx, z in enumerate(zone_list[:5], start=1):
            low = int(z.get("zoneLowBoundary") or z.get("min") or 0)
            high = int(z.get("zoneHighBoundary") or z.get("max") or 0)
            if low > 0 and high >= low:
                result[f"Z{idx}"] = {"label": labels[idx - 1], "min_bpm": low, "max_bpm": high}
        if "Z2" in result:
            return result

    return None


def format_vdot_profile_text(user: dict[str, Any]) -> str:
    """Format user's VDOT per-km training paces (E, M, T, I, R) and HR zones."""
    vdot_raw = user.get("vdot")
    if not vdot_raw:
        return "VDOT Anda belum diatur. Pilih **Update VDOT** di menu /settings terlebih dahulu."

    vdot = float(vdot_raw)
    paces = get_vdot_training_paces(vdot)
    hr_zones = user.get("hr_zones")
    if not isinstance(hr_zones, dict) or "Z2" not in hr_zones:
        hr_max = int(user.get("hr_max") or (220 - int(user.get("age") or 30)))
        hr_zones = calculate_hr_zones_from_max(hr_max)
        if user.get("hr_zone2_min") and user.get("hr_zone2_max"):
            hr_zones["Z2"]["min_bpm"] = int(user["hr_zone2_min"])
            hr_zones["Z2"]["max_bpm"] = int(user["hr_zone2_max"])

    src_label = "Profil Garmin" if hr_zones.get("source") == "garmin_profile" else "Estimasi HR Max"
    lines = [
        f"🎯 **Profil VDOT & Target Pace (VDOT {vdot:g})**",
        "",
        "**Target Pace Latihan (per km):**",
        f"• **Easy (E):** `{paces['E']}`",
        f"• **Marathon (M):** `{paces['M']}`",
        f"• **Threshold (T):** `{paces['T']}`",
        f"• **Interval (I):** `{paces['I']}`",
        f"• **Repetition (R):** `{paces['R']}`",
        "",
        f"**Zona Heart Rate ({src_label}):**",
        f"• **Z1 Recovery:** `{hr_zones['Z1']['min_bpm']}–{hr_zones['Z1']['max_bpm']} bpm`",
        f"• **Z2 Easy:** `{hr_zones['Z2']['min_bpm']}–{hr_zones['Z2']['max_bpm']} bpm`",
        f"• **Z3 Marathon:** `{hr_zones['Z3']['min_bpm']}–{hr_zones['Z3']['max_bpm']} bpm`",
        f"• **Z4 Threshold:** `{hr_zones['Z4']['min_bpm']}–{hr_zones['Z4']['max_bpm']} bpm`",
        f"• **Z5 Interval:** `{hr_zones['Z5']['min_bpm']}–{hr_zones['Z5']['max_bpm']} bpm`",
    ]
    return "\n".join(lines)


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
