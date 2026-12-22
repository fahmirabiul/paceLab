from dataclasses import dataclass, field
from datetime import date
from typing import Any, Optional

DAYS_ID = {
    0: "senin",
    1: "selasa",
    2: "rabu",
    3: "kamis",
    4: "jumat",
    5: "sabtu",
    6: "minggu",
}


@dataclass
class RunAnalysis:
    garmin_activity_id: str
    activity_date: str
    activity_name: str
    session_category: str  # "easy" | "quality" | "long_run"
    distance_km: float
    duration_seconds: int
    raw_pace_sec_per_km: int
    gap_pace_sec_per_km: int
    elevation_gain_m: float
    elevation_loss_m: float
    avg_hr: Optional[int]
    max_hr: Optional[int]
    efficiency_factor: Optional[float]
    cardiac_drift_pct: Optional[float]
    avg_cadence: Optional[int]
    gct_balance_left_pct: Optional[float]
    zone2_pct: Optional[float]
    signal_status: str  # "green" | "yellow" | "red"
    is_interval_workout: bool = False
    work_summary: Optional[dict[str, Any]] = None
    anomalies: list[str] = field(default_factory=list)
    highlights: list[str] = field(default_factory=list)
    include_biomechanics: bool = False


def format_pace(sec_per_km: Optional[int]) -> str:
    if not sec_per_km or sec_per_km <= 0:
        return "-"
    minutes, seconds = divmod(int(round(sec_per_km)), 60)
    return f"{minutes}:{seconds:02d}/km"


def estimate_gap_sec_per_km(
    distance_km: float,
    duration_seconds: int,
    elevation_gain_m: float,
    elevation_loss_m: float,
    garmin_gap_speed_mps: Optional[float] = None,
) -> int:
    """Use Garmin GAP if provided; otherwise estimate from elevation gain/loss."""
    if garmin_gap_speed_mps and garmin_gap_speed_mps > 0:
        return int(round(1000.0 / garmin_gap_speed_mps))

    if distance_km <= 0 or duration_seconds <= 0:
        return 0

    raw_pace = duration_seconds / distance_km
    gain_per_km = elevation_gain_m / distance_km
    loss_per_km = elevation_loss_m / distance_km
    adjusted = raw_pace - (gain_per_km * 0.45) + (loss_per_km * 0.2)
    return max(120, int(round(adjusted)))


def extract_work_laps_summary(details: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Separate Work Laps from Warm-up/Recovery/Cool-down using typed_splits or lapDTOs."""
    typed_raw = details.get("typed_splits") or {}
    typed_laps = typed_raw.get("splits") or typed_raw.get("lapDTOs") or []

    work_laps: list[dict[str, Any]] = []
    rec_laps: list[dict[str, Any]] = []

    def _split_work_and_rec(laps: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        explicit_intervals: list[dict[str, Any]] = []
        active_laps: list[dict[str, Any]] = []
        rest_laps: list[dict[str, Any]] = []
        for lap in laps:
            l_type = (lap.get("type") or lap.get("intensityType") or "").upper()
            if l_type == "INTERVAL":
                explicit_intervals.append(lap)
            elif l_type == "ACTIVE":
                active_laps.append(lap)
            elif l_type in ("RECOVERY", "REST"):
                rest_laps.append(lap)

        # True structured interval workouts tag laps as INTERVAL, OR pair ACTIVE reps with RECOVERY/REST laps.
        # Steady Easy/Long runs with 1-km auto-laps are tagged ACTIVE with 0 recovery laps -> NOT intervals.
        if len(explicit_intervals) >= 2:
            return explicit_intervals, rest_laps
        if len(active_laps) >= 2 and len(rest_laps) >= len(active_laps) - 1:
            return active_laps, rest_laps
        return [], []

    if typed_laps:
        work_laps, rec_laps = _split_work_and_rec(typed_laps)

    # Fallback: inspect raw lapDTOs if typed_splits had no structured interval/recovery pattern
    if len(work_laps) < 2:
        raw_laps = (details.get("splits") or {}).get("lapDTOs") or []
        work_laps, rec_laps = _split_work_and_rec(raw_laps)
        if len(work_laps) < 2 and len(raw_laps) >= 4:
            # Heuristic: walking recovery laps (<135 spm) paired with faster running laps
            walk_laps = [
                l for l in raw_laps if 0 < (l.get("averageRunCadence") or 180) < 135
            ]
            fast_laps = [
                l
                for l in raw_laps
                if (l.get("averageRunCadence") or 0) >= 165
                and 10 <= (l.get("duration") or 0) <= 360
                and 100 <= (l.get("distance") or 0) <= 2100
            ]
            if len(walk_laps) >= max(2, len(fast_laps) // 2) and len(fast_laps) >= 2:
                work_laps = fast_laps
                rec_laps = walk_laps

    if len(work_laps) < 2:
        return None

    total_dist = sum(float(l.get("distance") or 0) for l in work_laps)
    total_dur = sum(float(l.get("duration") or 0) for l in work_laps)
    if total_dist <= 0 or total_dur <= 0:
        return None

    work_pace_sec = int(round(total_dur / (total_dist / 1000.0)))
    hrs = [l.get("averageHR") for l in work_laps if l.get("averageHR")]
    cads = [
        l.get("averageRunCadence")
        for l in work_laps
        if l.get("averageRunCadence")
    ]
    rec_cads = [
        l.get("averageRunCadence")
        for l in rec_laps
        if l.get("averageRunCadence")
    ]

    return {
        "work_reps_count": len(work_laps),
        "avg_rep_distance_m": round(total_dist / len(work_laps)),
        "avg_rep_duration_s": round(total_dur / len(work_laps)),
        "work_avg_pace": format_pace(work_pace_sec),
        "work_avg_pace_sec": work_pace_sec,
        "work_avg_hr": round(sum(hrs) / len(hrs)) if hrs else None,
        "work_avg_cadence": round(sum(cads) / len(cads)) if cads else None,
        "recovery_laps_count": len(rec_laps),
        "recovery_avg_cadence": round(sum(rec_cads) / len(rec_cads)) if rec_cads else None,
    }


def compute_cardiac_drift(splits: dict[str, Any]) -> Optional[float]:
    """Compare first-half vs second-half Efficiency (speed / HR) for steady runs."""
    laps = splits.get("lapDTOs") or []
    running_laps = [
        lap
        for lap in laps
        if (lap.get("distance") or 0) >= 200
        and (lap.get("duration") or 0) >= 30
        and (lap.get("averageHR") or 0) > 0
        and (lap.get("averageRunCadence") or 160) >= 135
    ]
    if len(running_laps) < 2:
        return None

    mid = len(running_laps) // 2
    first_half = running_laps[:mid]
    second_half = running_laps[mid:]

    def half_ef(group: list[dict[str, Any]]) -> Optional[float]:
        total_dist = sum(l.get("distance", 0) for l in group)
        total_dur = sum(l.get("duration", 0) for l in group)
        weighted_hr = sum(l.get("averageHR", 0) * l.get("duration", 0) for l in group)
        if total_dur <= 0 or weighted_hr <= 0 or total_dist <= 0:
            return None
        speed_m_per_min = (total_dist / total_dur) * 60.0
        avg_hr = weighted_hr / total_dur
        return speed_m_per_min / avg_hr

    ef1 = half_ef(first_half)
    ef2 = half_ef(second_half)
    if not ef1 or not ef2 or ef1 <= 0:
        return None

    drift_pct = ((ef1 - ef2) / ef1) * 100.0
    return round(drift_pct, 2)


def compute_zone2_pct(hr_zones: list[dict[str, Any]], total_duration_s: int) -> Optional[float]:
    if not hr_zones or total_duration_s <= 0:
        return None
    z1_z2_seconds = 0.0
    for z in hr_zones:
        if z.get("zoneNumber") in (1, 2):
            z1_z2_seconds += float(z.get("secsInZone") or 0.0)
    return round((z1_z2_seconds / total_duration_s) * 100.0, 1)


def compute_high_zone_pct(hr_zones: list[dict[str, Any]], total_duration_s: int) -> float:
    if not hr_zones or total_duration_s <= 0:
        return 0.0
    z4_z5_seconds = 0.0
    for z in hr_zones:
        if z.get("zoneNumber") in (4, 5):
            z4_z5_seconds += float(z.get("secsInZone") or 0.0)
    return round((z4_z5_seconds / total_duration_s) * 100.0, 1)


def detect_session_category(
    activity: dict[str, Any],
    details: dict[str, Any],
    work_summary: Optional[dict[str, Any]] = None,
    active_block: Optional[dict[str, Any]] = None,
) -> tuple[str, str]:
    """Detect easy, quality, or long_run from Garmin typed splits, HR zones, and optional block hints."""
    name = (activity.get("activityName") or "").lower()
    duration_s = float(activity.get("duration") or 0.0)
    distance_km = float(activity.get("distance") or 0.0) / 1000.0
    high_z_pct = compute_high_zone_pct(details.get("hr_zones") or [], int(duration_s))

    # Hint from active block's quality menu (ignore any item labeled Long Run)
    block_quality_label = None
    if active_block:
        for item in active_block.get("sessions_json") or []:
            if isinstance(item, dict) and item.get("category") == "quality":
                lbl = item.get("label") or ""
                if "long" not in lbl.lower():
                    block_quality_label = lbl
                    break

    if work_summary:
        avg_rep_s = work_summary.get("avg_rep_duration_s") or 0
        if avg_rep_s <= 130:
            if block_quality_label and any(k in block_quality_label.lower() for k in ("rep", "r-pace", "200", "400", "speed")):
                return "quality", block_quality_label
            return "quality", "Repetition Session (R-Pace)"
        if avg_rep_s <= 360:
            return "quality", block_quality_label or "Interval Session (I-Pace)"
        return "quality", "Cruise Intervals (T-Pace)"

    if any(k in name for k in ("tempo", "threshold", "interval", "rep", "r-pace", "speed", "track")):
        return "quality", "Quality Session"
    if "long" in name:
        return "long_run", "Long Run"
    if any(k in name for k in ("easy", "recovery", "santai")):
        return "easy", "Easy Run"

    if duration_s >= 4500 or distance_km >= 11.5:
        return "long_run", "Long Run"
    if high_z_pct >= 18.0:
        return "quality", block_quality_label or "Quality Session (Threshold/Tempo)"
    return "easy", "Easy Run"


def analyze_run(
    activity: dict[str, Any],
    details: dict[str, Any],
    wellness_today: Optional[dict[str, Any]] = None,
    baseline: Optional[dict[str, Any]] = None,
    active_block: Optional[dict[str, Any]] = None,
) -> RunAnalysis:
    """Run deterministic pre-computation and anomaly detection on a Garmin run."""
    work_summary = extract_work_laps_summary(details)
    is_interval_workout = work_summary is not None
    session_cat, session_label = detect_session_category(
        activity, details, work_summary=work_summary, active_block=active_block
    )

    distance_m = float(activity.get("distance") or 0.0)
    distance_km = round(distance_m / 1000.0, 2)
    duration_s = int(round(float(activity.get("duration") or 0.0)))
    raw_pace = int(round(duration_s / distance_km)) if distance_km > 0 else 0

    elev_gain = float(activity.get("elevationGain") or 0.0)
    elev_loss = float(activity.get("elevationLoss") or 0.0)
    garmin_gap_speed = activity.get("avgGradeAdjustedSpeed")
    gap_pace = estimate_gap_sec_per_km(
        distance_km, duration_s, elev_gain, elev_loss, garmin_gap_speed
    )

    avg_hr = int(round(activity["averageHR"])) if activity.get("averageHR") else None
    max_hr = int(round(activity["maxHR"])) if activity.get("maxHR") else None
    avg_cadence = (
        int(round(activity["averageRunningCadenceInStepsPerMinute"]))
        if activity.get("averageRunningCadenceInStepsPerMinute")
        else None
    )

    gct_balance = activity.get("avgGroundContactBalance")
    if gct_balance is not None:
        gct_balance = round(float(gct_balance), 1)

    ef = None
    has_walking_recovery_avg = avg_cadence is not None and avg_cadence < 155 and not details
    if not is_interval_workout and not has_walking_recovery_avg and session_cat in ("easy", "long_run"):
        if gap_pace > 0 and avg_hr and avg_hr > 0:
            gap_speed_m_per_min = 1000.0 / (gap_pace / 60.0)
            ef = round(gap_speed_m_per_min / avg_hr, 3)

    # Cardiac drift is only valid for steady-state runs, NOT interval/repetition workouts
    drift = None if is_interval_workout else compute_cardiac_drift(details.get("splits") or {})
    zone2_pct = compute_zone2_pct(details.get("hr_zones") or [], duration_s)

    anomalies: list[str] = []
    highlights: list[str] = []
    include_biomechanics = False
    severity = 0  # 0=green, 1=yellow, 2=red

    if is_interval_workout and work_summary:
        highlights.append(
            f"Terdeteksi {work_summary['work_reps_count']}x lap kerja (~{work_summary['avg_rep_distance_m']}m) @ {work_summary['work_avg_pace']} (cadence kerja: {work_summary.get('work_avg_cadence') or '-'} spm)."
        )
        work_cad = work_summary.get("work_avg_cadence")
        if work_cad and work_cad < 168:
            severity = max(severity, 1)
            include_biomechanics = True
            anomalies.append(f"Cadence rata-rata di lap kerja hanya {work_cad} spm (kurang eksplosif).")

    # 1. Cardiac Drift check (steady runs only)
    if drift is not None:
        if drift > 10.0:
            severity = max(severity, 2)
            anomalies.append(f"Cardiac drift tinggi ({drift:.1f}% > 10%).")
        elif drift >= 5.0:
            severity = max(severity, 1)
            anomalies.append(f"Cardiac drift sedang ({drift:.1f}%, batas ideal <5%).")
        else:
            highlights.append(f"Cardiac drift terkendali ({drift:.1f}%).")

    # 2. Easy/Long-Run HR Zone compliance
    if session_cat in ("easy", "long_run") and zone2_pct is not None and zone2_pct < 80.0:
        severity = max(severity, 2 if zone2_pct < 65.0 else 1)
        anomalies.append(
            f"Durasi di HR Zone 1-2 hanya {zone2_pct:.1f}% (kebocoran ke zona atas)."
        )

    # 3. GCT Balance asymmetry
    if gct_balance is not None and abs(gct_balance - 50.0) > 1.5:
        severity = max(severity, 1 if abs(gct_balance - 50.0) <= 2.2 else 2)
        include_biomechanics = True
        anomalies.append(
            f"Asimetri GCT Balance {gct_balance:.1f}% / {100.0 - gct_balance:.1f}% (>1.5%)."
        )

    # 4. Elevation / Downhill check
    if elev_gain >= 30 or elev_loss >= 30:
        include_biomechanics = True
        highlights.append(
            f"Rute berkontur (+{int(elev_gain)}m / -{int(elev_loss)}m), evaluasi berpatokan pada GAP {format_pace(gap_pace)}."
        )

    # 5. Nuanced Dicharry + Daniels S&C spacing check (ONLY for Lower/Full Body S&C)
    lower_sc_hours = (baseline or {}).get("last_lower_sc_hours_ago")
    if lower_sc_hours is not None:
        if session_cat == "quality" and lower_sc_hours < 48.0:
            severity = max(severity, 1)
            anomalies.append(
                f"Sesi Quality dilakukan {lower_sc_hours:.0f} jam pasca-S&C Lower/Full Body (<48 jam)."
            )
        elif session_cat == "long_run" and lower_sc_hours < 24.0:
            severity = max(severity, 1)
            anomalies.append(
                f"Long Run dilakukan {lower_sc_hours:.0f} jam pasca-S&C Lower/Full Body (<24 jam)."
            )

    # 6. Sleep, HRV & RHR check
    if wellness_today:
        sleep_min = wellness_today.get("sleep_minutes")
        if sleep_min is not None:
            if sleep_min < 360:
                severity = max(severity, 2)
                anomalies.append(f"Utang tidur kritis: {sleep_min // 60}j {sleep_min % 60}m (<6 jam).")
            elif sleep_min < 420:
                severity = max(severity, 1)
                anomalies.append(f"Tidur di bawah batas 7 jam: {sleep_min // 60}j {sleep_min % 60}m.")

        if (wellness_today.get("hrv_status") or "").upper() in ("LOW", "UNBALANCED", "POOR"):
            severity = max(severity, 1)
            anomalies.append(f"Status HRV terpantau {wellness_today['hrv_status']}.")

        rhr = wellness_today.get("rhr")
        base_rhr = (baseline or {}).get("avg_rhr")
        if rhr and base_rhr and (rhr - base_rhr) >= 5:
            severity = max(severity, 1)
            anomalies.append(f"RHR naik +{rhr - base_rhr:.0f} bpm di atas baseline ({base_rhr:.0f} bpm).")

    # 7. Efficiency Factor trend comparison (steady runs only)
    base_ef = (baseline or {}).get("avg_ef")
    if ef and base_ef:
        diff_pct = ((ef - base_ef) / base_ef) * 100.0
        if diff_pct >= 2.0:
            highlights.append(f"Efficiency Factor ({ef:.3f}) naik +{diff_pct:.1f}% dari baseline ({base_ef:.3f}).")
        elif diff_pct <= -4.0:
            severity = max(severity, 1)
            anomalies.append(f"Efficiency Factor ({ef:.3f}) turun {diff_pct:.1f}% dari baseline ({base_ef:.3f}).")

    signal = {0: "green", 1: "yellow", 2: "red"}[severity]

    return RunAnalysis(
        garmin_activity_id=str(activity.get("activityId")),
        activity_date=(activity.get("startTimeLocal") or "")[:10],
        activity_name=session_label,
        session_category=session_cat,
        distance_km=distance_km,
        duration_seconds=duration_s,
        raw_pace_sec_per_km=raw_pace,
        gap_pace_sec_per_km=gap_pace,
        elevation_gain_m=round(elev_gain, 1),
        elevation_loss_m=round(elev_loss, 1),
        avg_hr=avg_hr,
        max_hr=max_hr,
        efficiency_factor=ef,
        cardiac_drift_pct=drift,
        avg_cadence=avg_cadence,
        gct_balance_left_pct=gct_balance,
        zone2_pct=zone2_pct,
        signal_status=signal,
        is_interval_workout=is_interval_workout,
        work_summary=work_summary,
        anomalies=anomalies,
        highlights=highlights,
        include_biomechanics=include_biomechanics,
    )
