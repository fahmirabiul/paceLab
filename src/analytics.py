from dataclasses import dataclass, field
from datetime import date
import statistics
from typing import Any, Optional
from src.formatting import format_minutes_hm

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
    strides_summary: Optional[dict[str, Any]] = None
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


def _evaluate_stride_metrics(
    bursts: list[dict[str, Any]],
    rest_durations: list[float],
    source: str,
) -> dict[str, Any]:
    """Summarize detected strides and check Jack Daniels execution gaps."""
    count = len(bursts)
    avg_dur = sum(b["duration_s"] for b in bursts) / count
    max_dur = max(b["duration_s"] for b in bursts)
    cads = [b["avg_cadence"] for b in bursts if b.get("avg_cadence")]
    avg_cad = round(sum(cads) / len(cads)) if cads else None
    speeds = [b["avg_speed_mps"] for b in bursts if b.get("avg_speed_mps")]
    avg_pace_sec = int(round(1000.0 / (sum(speeds) / len(speeds)))) if speeds else 0
    avg_rest = (sum(rest_durations) / len(rest_durations)) if rest_durations else None

    issues: list[str] = []
    if avg_dur > 25.0 or max_dur > 30.0:
        issues.append(
            f"Durasi strides terlalu panjang (rata-rata {avg_dur:.0f}s, maks {max_dur:.0f}s > target Daniels 15–20s)."
        )
    if avg_rest is not None and avg_rest < 35.0:
        issues.append(
            f"Jeda recovery antar-strides terlalu singkat ({avg_rest:.0f}s < 35s; target Daniels 45–60s penuh)."
        )
    if avg_cad is not None and avg_cad < 185:
        issues.append(
            f"Cadence saat strides masih {avg_cad} spm (< 185 spm, kurang eksplosif/ringan)."
        )

    return {
        "count": count,
        "avg_duration_s": round(avg_dur, 1),
        "avg_cadence": avg_cad,
        "avg_pace": format_pace(avg_pace_sec) if avg_pace_sec else "-",
        "avg_rest_s": round(avg_rest, 1) if avg_rest is not None else None,
        "source": source,
        "issues": issues,
    }


def _extract_time_series_samples(activity_metrics: dict[str, Any]) -> list[dict[str, float]]:
    """Parse Garmin get_activity_details metricDescriptors + activityDetailMetrics into sorted samples."""
    descriptors = activity_metrics.get("metricDescriptors") or []
    rows = activity_metrics.get("activityDetailMetrics") or []
    if not descriptors or not rows:
        return []

    idx_map: dict[str, int] = {}
    for d in descriptors:
        key = d.get("key")
        idx = d.get("metricsIndex")
        if key is not None and idx is not None:
            idx_map[str(key)] = int(idx)

    time_idx = idx_map.get("sumElapsedDuration", idx_map.get("directTimestamp"))
    speed_idx = idx_map.get("directSpeed")
    cad_idx = idx_map.get("directDoubleCadence", idx_map.get("directRunCadence"))
    hr_idx = idx_map.get("directHeartRate")
    if time_idx is None or speed_idx is None:
        return []

    raw_samples: list[dict[str, float]] = []
    t0: Optional[float] = None
    for row in rows:
        vals = row.get("metrics") or []
        if time_idx >= len(vals) or speed_idx >= len(vals):
            continue
        t_val = vals[time_idx]
        s_val = vals[speed_idx]
        if t_val is None or s_val is None:
            continue
        t_num = float(t_val)
        if "directTimestamp" in idx_map and time_idx == idx_map["directTimestamp"] and t_num > 1e10:
            t_num /= 1000.0
        if t0 is None:
            t0 = t_num
        t_sec = t_num - t0 if t_num >= t0 and t0 > 1e6 else t_num

        cad_val = float(vals[cad_idx]) if (cad_idx is not None and cad_idx < len(vals) and vals[cad_idx] is not None) else None
        hr_val = float(vals[hr_idx]) if (hr_idx is not None and hr_idx < len(vals) and vals[hr_idx] is not None) else None
        raw_samples.append({
            "t": t_sec,
            "speed": float(s_val),
            "cadence": cad_val if cad_val is not None else -1.0,
            "hr": hr_val if hr_val is not None else -1.0,
        })

    if not raw_samples:
        return []

    # Normalize single-leg Garmin cadence (e.g. 88 spm -> 176 spm)
    valid_cads = [s["cadence"] for s in raw_samples if s["cadence"] > 0]
    if valid_cads and statistics.median(valid_cads) < 120.0:
        for s in raw_samples:
            if s["cadence"] > 0:
                s["cadence"] *= 2.0

    raw_samples.sort(key=lambda x: x["t"])
    return raw_samples


def detect_easy_strides(
    activity: dict[str, Any],
    details: dict[str, Any],
) -> tuple[Optional[dict[str, Any]], Optional[float], Optional[float]]:
    """
    Detect Jack Daniels Strides (>=3 patterned surges: 10-35s, +12 spm or >=185 spm,
    +20% speed over Easy baseline, with recovery gaps) inside an Easy Run.

    Returns: (strides_summary, steady_only_ef, steady_only_drift_pct)
    """
    act_name = (activity.get("activityName") or "").lower()
    if any(k in act_name for k in ("interval", "threshold", "tempo", "rep", "r-pace", "track", "race")):
        return None, None, None

    # 1. Try time-series detection first (works without pressing Lap button)
    samples = _extract_time_series_samples(details.get("activity_metrics") or {})
    if len(samples) >= 20:
        running_samples = [s for s in samples if s["speed"] >= 1.2 and (s["cadence"] < 0 or s["cadence"] >= 135.0)]
        if len(running_samples) >= 20:
            easy_speed = statistics.median([s["speed"] for s in running_samples])
            cad_list = [s["cadence"] for s in running_samples if s["cadence"] >= 135.0]
            easy_cad = statistics.median(cad_list) if cad_list else 170.0

            speed_thresh = easy_speed * 1.20
            cad_thresh = max(185.0, easy_cad + 12.0)

            def _is_surge(s: dict[str, float]) -> bool:
                if s["speed"] < speed_thresh:
                    return False
                if s["cadence"] > 0:
                    return s["cadence"] >= cad_thresh
                return True

            # Group contiguous surge samples (allow <=4s micro-dip inside a burst)
            raw_bursts: list[list[dict[str, float]]] = []
            current: list[dict[str, float]] = []
            for s in samples:
                if _is_surge(s):
                    if current and (s["t"] - current[-1]["t"]) <= 4.5:
                        current.append(s)
                    else:
                        if current:
                            raw_bursts.append(current)
                        current = [s]
                elif current and (s["t"] - current[-1]["t"]) > 4.5:
                    raw_bursts.append(current)
                    current = []
            if current:
                raw_bursts.append(current)

            valid_bursts: list[dict[str, Any]] = []
            for b in raw_bursts:
                dur = b[-1]["t"] - b[0]["t"]
                if dur == 0 and len(b) >= 2:
                    dur = len(b) * 2.0
                # Estimate sample step padding for start/end
                if 10.0 <= dur <= 35.0:
                    cads = [x["cadence"] for x in b if x["cadence"] > 0]
                    valid_bursts.append({
                        "start_t": b[0]["t"],
                        "end_t": b[-1]["t"],
                        "duration_s": dur,
                        "avg_speed_mps": sum(x["speed"] for x in b) / len(b),
                        "avg_cadence": (sum(cads) / len(cads)) if cads else None,
                    })

            # Must have >=3 surges with recovery gaps >=20s between them
            if len(valid_bursts) >= 3:
                patterned: list[dict[str, Any]] = [valid_bursts[0]]
                rest_gaps: list[float] = []
                for nxt in valid_bursts[1:]:
                    gap = nxt["start_t"] - patterned[-1]["end_t"]
                    if gap >= 20.0:
                        rest_gaps.append(gap)
                        patterned.append(nxt)

                if len(patterned) >= 3:
                    # Isolate steady running samples outside stride + recovery windows
                    stride_windows = [(b["start_t"] - 4.0, b["end_t"] + 65.0) for b in patterned]
                    steady = [
                        s
                        for s in running_samples
                        if not any(w0 <= s["t"] <= w1 for (w0, w1) in stride_windows)
                    ]
                    steady_ef = None
                    steady_drift = None
                    hr_steady = [s for s in steady if s["hr"] > 0]
                    if len(hr_steady) >= 10:
                        avg_spd_m_min = (sum(s["speed"] for s in hr_steady) / len(hr_steady)) * 60.0
                        avg_hr_st = sum(s["hr"] for s in hr_steady) / len(hr_steady)
                        if avg_hr_st > 0:
                            steady_ef = round(avg_spd_m_min / avg_hr_st, 3)
                        mid = len(hr_steady) // 2
                        h1, h2 = hr_steady[:mid], hr_steady[mid:]
                        ef1 = ((sum(x["speed"] for x in h1) / len(h1)) * 60.0) / (sum(x["hr"] for x in h1) / len(h1))
                        ef2 = ((sum(x["speed"] for x in h2) / len(h2)) * 60.0) / (sum(x["hr"] for x in h2) / len(h2))
                        if ef1 > 0:
                            steady_drift = round(((ef1 - ef2) / ef1) * 100.0, 2)

                    return _evaluate_stride_metrics(patterned, rest_gaps, "time_series"), steady_ef, steady_drift

    # 2. Fallback: manual/typed laps where majority of distance is Easy (>=2 km) + >=3 short stride laps (<=35s)
    typed_raw = details.get("typed_splits") or {}
    laps = typed_raw.get("splits") or typed_raw.get("lapDTOs") or (details.get("splits") or {}).get("lapDTOs") or []
    if len(laps) >= 5:
        short_work: list[dict[str, Any]] = []
        rec_rests: list[float] = []
        steady_laps: list[dict[str, Any]] = []
        for idx, lap in enumerate(laps):
            dur = float(lap.get("duration") or 0)
            dist = float(lap.get("distance") or 0)
            cad = float(lap.get("averageRunCadence") or 0)
            l_type = (lap.get("type") or lap.get("intensityType") or "").upper()
            if 10.0 <= dur <= 35.0 and dist <= 180.0 and (cad == 0 or cad >= 175.0) and l_type not in ("RECOVERY", "REST"):
                short_work.append({
                    "duration_s": dur,
                    "avg_speed_mps": (dist / dur) if dur > 0 else 0.0,
                    "avg_cadence": cad if cad > 0 else None,
                })
                if idx + 1 < len(laps):
                    nxt = laps[idx + 1]
                    nxt_type = (nxt.get("type") or nxt.get("intensityType") or "").upper()
                    nxt_cad = float(nxt.get("averageRunCadence") or 180)
                    if nxt_type in ("RECOVERY", "REST") or nxt_cad < 145:
                        rec_rests.append(float(nxt.get("duration") or 0))
            elif (cad == 0 or cad >= 135.0) and l_type not in ("RECOVERY", "REST") and dist >= 300.0:
                steady_laps.append(lap)

        steady_dist = sum(float(l.get("distance") or 0) for l in steady_laps)
        if len(short_work) >= 3 and steady_dist >= 2000.0:
            steady_drift = compute_cardiac_drift({"lapDTOs": steady_laps}) if len(steady_laps) >= 2 else None
            tot_d = sum(float(l.get("distance") or 0) for l in steady_laps)
            tot_t = sum(float(l.get("duration") or 0) for l in steady_laps)
            w_hr = sum(float(l.get("averageHR") or 0) * float(l.get("duration") or 0) for l in steady_laps if l.get("averageHR"))
            steady_ef = None
            if tot_t > 0 and w_hr > 0:
                steady_ef = round(((tot_d / tot_t) * 60.0) / (w_hr / tot_t), 3)
            return _evaluate_stride_metrics(short_work, rec_rests, "manual_laps"), steady_ef, steady_drift

    return None, None, None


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
    strides_summary, steady_ef, steady_drift = detect_easy_strides(activity, details)
    work_summary = None if strides_summary else extract_work_laps_summary(details)
    is_interval_workout = work_summary is not None
    if strides_summary:
        session_cat = "easy"
        session_label = f"Easy Run + {strides_summary['count']}x Strides"
    else:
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
    if strides_summary and steady_ef is not None:
        ef = steady_ef
    elif not is_interval_workout and not has_walking_recovery_avg and session_cat in ("easy", "long_run"):
        if gap_pace > 0 and avg_hr and avg_hr > 0:
            gap_speed_m_per_min = 1000.0 / (gap_pace / 60.0)
            ef = round(gap_speed_m_per_min / avg_hr, 3)

    # Cardiac drift is only valid for steady-state runs, NOT interval/repetition workouts
    if strides_summary and steady_drift is not None:
        drift = steady_drift
    else:
        drift = None if is_interval_workout else compute_cardiac_drift(details.get("splits") or {})
    zone2_pct = compute_zone2_pct(details.get("hr_zones") or [], duration_s)

    anomalies: list[str] = []
    highlights: list[str] = []
    include_biomechanics = False
    severity = 0  # 0=green, 1=yellow, 2=red

    if strides_summary:
        rest_str = f", jeda ~{strides_summary['avg_rest_s']:.0f}s" if strides_summary.get("avg_rest_s") else ""
        cad_str = f", cadence {strides_summary['avg_cadence']} spm" if strides_summary.get("avg_cadence") else ""
        highlights.append(
            f"Terdeteksi {strides_summary['count']}x Strides (rata-rata {strides_summary['avg_duration_s']:.0f}s @ {strides_summary['avg_pace']}{cad_str}{rest_str}; diisolasi dari EF & Cardiac Drift)."
        )
        for s_issue in strides_summary.get("issues") or []:
            severity = max(severity, 1)
            include_biomechanics = True
            anomalies.append(s_issue)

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
        strides_summary=strides_summary,
        anomalies=anomalies,
        highlights=highlights,
        include_biomechanics=include_biomechanics,
    )


def evaluate_morning_readiness(
    wellness_today: dict[str, Any],
    wellness_history_14d: Optional[list[dict[str, Any]]] = None,
    baseline: Optional[dict[str, Any]] = None,
    active_block: Optional[dict[str, Any]] = None,
    weekly_summary: Optional[dict[str, Any]] = None,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """
    Multi-factor Morning Readiness assessment compatible with all Garmin watches.

    Combines sleep duration (including 2-night consecutive <7h debt), 14d RHR delta,
    HRV status, optional Body Battery / Garmin Readiness, 48h Lower-Body S&C / >150m
    Long Run spacing, and active Training Block schedule/remaining quota.
    """
    ref_today = today or date.today()
    today_iso = ref_today.isoformat()
    history = [w for w in (wellness_history_14d or []) if str(w.get("log_date") or "") < today_iso]

    sleep_min = wellness_today.get("sleep_minutes")
    sleep_score = wellness_today.get("sleep_score")
    rhr = wellness_today.get("rhr")
    hrv_status = (wellness_today.get("hrv_status") or "").upper() or None
    body_battery = wellness_today.get("body_battery")
    garmin_tr = wellness_today.get("garmin_readiness_score")

    rhr_vals = [int(w["rhr"]) for w in history if w.get("rhr")]
    rhr_base = round(sum(rhr_vals) / len(rhr_vals), 1) if rhr_vals else (baseline or {}).get("avg_rhr")

    severity = 0  # 0=green, 1=yellow, 2=red
    signals: list[str] = []

    if sleep_min is not None:
        prev_sleep = history[-1].get("sleep_minutes") if history else None
        consecutive_low = prev_sleep is not None and int(prev_sleep) < 420
        if sleep_min < 360:
            severity = max(severity, 2)
            signals.append(f"Tidur kritis {format_minutes_hm(sleep_min)} (<6 jam)")
        elif sleep_min < 420 and consecutive_low:
            severity = max(severity, 2)
            signals.append(f"Utang tidur 2+ malam beruntun ({format_minutes_hm(sleep_min)})")
        elif sleep_min < 420:
            severity = max(severity, 1)
            signals.append(f"Tidur {format_minutes_hm(sleep_min)} (<7 jam)")
        else:
            signals.append(f"Tidur optimal {format_minutes_hm(sleep_min)}")

    if rhr is not None:
        if rhr_base:
            delta = rhr - rhr_base
            if delta >= 8:
                severity = max(severity, 2)
                signals.append(f"RHR {rhr} bpm (+{delta:.0f} vs baseline {rhr_base:.0f})")
            elif delta >= 5:
                severity = max(severity, 1)
                signals.append(f"RHR {rhr} bpm (+{delta:.0f} vs baseline {rhr_base:.0f})")
            else:
                signals.append(f"RHR stabil {rhr} bpm (baseline {rhr_base:.0f})")
        else:
            signals.append(f"RHR {rhr} bpm")

    if hrv_status:
        if hrv_status in ("LOW", "UNBALANCED", "POOR"):
            severity = max(severity, 2 if severity >= 1 else 1)
        signals.append(f"HRV {hrv_status}")

    extras: list[str] = []
    if sleep_score is not None:
        extras.append(f"Sleep Score {sleep_score}")
    if body_battery is not None:
        extras.append(f"Body Battery {body_battery}")
    if garmin_tr is not None:
        extras.append(f"Garmin Readiness {garmin_tr}")

    # 48h Lower-Body S&C & >150m Long Run spacing check
    b = baseline or {}
    lower_sc_h = b.get("last_lower_sc_hours_ago")
    lr_h = b.get("last_long_run_hours_ago")
    lr_dur = b.get("last_long_run_duration_min") or 0

    load_notes: list[str] = []
    quality_blocked_by_sc = False
    if lower_sc_h is not None and lower_sc_h < 48.0:
        quality_blocked_by_sc = True
        load_notes.append(f"Jeda S&C Lower Body baru {lower_sc_h:.0f} jam (<48 jam — tunda Quality/VO2max)")
    if lr_h is not None and lr_h < 48.0 and lr_dur > 150:
        load_notes.append(f"Pasca Long Run >150 menit ({lr_h:.0f} jam lalu — hindari S&C berat)")
    if not load_notes:
        load_notes.append("Jeda beban S&C Lower Body ≥48 jam aman")

    # Inspect today's Training Block schedule / remaining quota
    day_name = DAYS_ID[ref_today.weekday()]
    today_menu_hint = None
    has_quality_remaining = False
    if active_block:
        sessions = active_block.get("sessions_json") or []
        realized = (weekly_summary or {}).get("realized_counts") or {}
        for s in sessions:
            if not isinstance(s, dict):
                continue
            s_day = (s.get("day") or "").strip().lower()
            cat = s.get("category") or ""
            lbl = s.get("label") or cat
            if s_day == day_name:
                today_menu_hint = f"{lbl} ({cat})"
                break
            if cat in ("quality", "long_run"):
                done_cnt = int(realized.get(cat, 0))
                if done_cnt < int(s.get("count") or 1):
                    has_quality_remaining = True

    signal = {0: "green", 1: "yellow", 2: "red"}[severity]
    emoji = {"green": "🟢", "yellow": "🟡", "red": "🔴"}[signal]

    if signal == "red":
        verdict = "Prioritaskan Rest Day atau Easy sangat ringan ≤30 menit; tunda Quality dan Long Run."
    elif signal == "yellow":
        if today_menu_hint and ("quality" in today_menu_hint or "long_run" in today_menu_hint):
            verdict = f"Jadwal hari ini ({today_menu_hint}) sebaiknya ditukar ke Easy Run Zone 2 atau istirahat."
        elif quality_blocked_by_sc:
            verdict = "Jalankan Easy Run ringan saja; tunda sesi Quality hingga jeda S&C melewati 48 jam."
        else:
            verdict = "Aman untuk Easy Run Zone 2 santai; tunda sesi Quality/intensitas tinggi hingga pulih."
    else:
        if quality_blocked_by_sc:
            verdict = "Pemulihan tidur baik, namun jeda S&C Lower Body <48 jam—eksekusi Easy Run hari ini dan simpan Quality untuk besok."
        elif today_menu_hint:
            verdict = f"Siap eksekusi menu terjadwal hari ini: {today_menu_hint}."
        elif has_quality_remaining:
            verdict = "Kondisi prima—aman mengeksekusi sesi Quality atau Long Run sesuai kuota blok."
        else:
            verdict = "Kondisi prima untuk menjalankan menu lari atau S&C hari ini."

    bullet_1 = "• **Sinyal & Tren:** " + ", ".join(signals) + (f" ({' | '.join(extras)})" if extras else "") + "."
    bullet_2 = "• **Status Jeda Beban:** " + "; ".join(load_notes) + "."
    bullet_3 = f"• **Vonis Menu Hari Ini:** {verdict}"

    text = f"{emoji} **Morning Readiness ({today_iso})**\n\n{bullet_1}\n\n{bullet_2}\n\n{bullet_3}"
    return {
        "signal": signal,
        "text": text,
        "rhr_baseline": rhr_base,
    }
