"""Tests for time-series Easy + Strides detection and multi-factor Morning Readiness."""

from __future__ import annotations

import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.analytics import analyze_run, evaluate_morning_readiness
from src.bot import PaceLabBot
from src.formatting import to_telegram_html


def _build_time_series_payload(
    steady_minutes: int = 30,
    stride_count: int = 6,
    stride_dur_s: int = 18,
    rest_dur_s: int = 50,
    stride_cadence: float = 196.0,
) -> dict:
    """Build synthetic Garmin activityDetailMetrics at 2-second intervals."""
    descriptors = [
        {"metricsIndex": 0, "key": "sumElapsedDuration"},
        {"metricsIndex": 1, "key": "directSpeed"},
        {"metricsIndex": 2, "key": "directRunCadence"},
        {"metricsIndex": 3, "key": "directHeartRate"},
    ]
    rows = []
    t = 0.0
    # Steady Easy segment (2.35 m/s ~ 7:05/km, 169 spm, 137 bpm)
    for _ in range((steady_minutes * 60) // 2):
        rows.append({"metrics": [t, 2.35, 169.0, 137.0]})
        t += 2.0

    # Strides + recovery segments
    for _ in range(stride_count):
        for _ in range(max(1, stride_dur_s // 2)):
            rows.append({"metrics": [t, 3.85, stride_cadence, 162.0]})
            t += 2.0
        for _ in range(max(1, rest_dur_s // 2)):
            rows.append({"metrics": [t, 1.0, 108.0, 125.0]})
            t += 2.0

    return {"metricDescriptors": descriptors, "activityDetailMetrics": rows}


def test_easy_plus_6_strides_clean() -> None:
    metrics = _build_time_series_payload(steady_minutes=30, stride_count=6, stride_dur_s=18, rest_dur_s=50)
    act = {
        "activityId": "stride_clean_1",
        "startTimeLocal": "2026-12-23 06:00:00",
        "activityName": "Running",
        "distance": 7000.0,
        "duration": 3030.0,
        "averageHR": 137,
        "averageRunningCadenceInStepsPerMinute": 169,
    }
    res = analyze_run(
        act,
        {
            "splits": {"lapDTOs": []},
            "typed_splits": {"splits": []},
            "hr_zones": [{"zoneNumber": 2, "secsInZone": 2850}],
            "activity_metrics": metrics,
        },
        wellness_today={"sleep_minutes": 450, "rhr": 50},
    )
    assert res.session_category == "easy"
    assert res.is_interval_workout is False
    assert res.activity_name == "Easy Run + 6x Strides"
    assert res.strides_summary is not None
    assert res.strides_summary["count"] == 6
    assert res.strides_summary["issues"] == []
    assert res.signal_status == "green"
    # EF and Drift isolated from steady easy samples (2.35 m/s * 60 / 137 = 1.029, drift = 0.0)
    assert res.efficiency_factor is not None and abs(res.efficiency_factor - 1.029) < 0.02
    assert res.cardiac_drift_pct == 0.0
    print("[PASS] 1. Time-Series Easy + 6x Strides Detection & EF/Drift Isolation")


def test_false_positive_guard_and_stride_gaps() -> None:
    # Only 2 surges -> must NOT be classified as Strides
    metrics_2 = _build_time_series_payload(steady_minutes=25, stride_count=2, stride_dur_s=18, rest_dur_s=50)
    act_2 = {
        "activityId": "stride_fp",
        "startTimeLocal": "2026-12-23 06:00:00",
        "activityName": "Easy Run",
        "distance": 5500.0,
        "duration": 2350.0,
        "averageHR": 138,
    }
    res_2 = analyze_run(act_2, {"activity_metrics": metrics_2, "hr_zones": [{"zoneNumber": 2, "secsInZone": 2300}]})
    assert res_2.strides_summary is None
    assert res_2.activity_name == "Easy Run"

    # 4 strides too long (32s > 25-30s) & rest too short (24s < 35s) -> yellow anomaly
    metrics_bad = _build_time_series_payload(steady_minutes=25, stride_count=4, stride_dur_s=32, rest_dur_s=24, stride_cadence=192.0)
    res_bad = analyze_run(act_2, {"activity_metrics": metrics_bad, "hr_zones": [{"zoneNumber": 2, "secsInZone": 2300}]})
    assert res_bad.strides_summary is not None
    assert res_bad.strides_summary["count"] == 4
    assert len(res_bad.strides_summary["issues"]) == 2
    assert res_bad.signal_status == "yellow"
    assert res_bad.include_biomechanics is True
    assert res_bad.session_category == "easy"
    print("[PASS] 2. Strides False-Positive Guard (<3 surges) & Celah Strides (Duration/Rest)")


def test_morning_readiness_multi_factor() -> None:
    today = date(2026, 12, 23)
    # Scenario A: 6h02m sleep + HRV LOW -> red actionable verdict
    res_a = evaluate_morning_readiness(
        wellness_today={"log_date": "2026-12-23", "sleep_minutes": 362, "sleep_score": 77, "rhr": 51, "hrv_status": "LOW"},
        wellness_history_14d=[{"log_date": "2026-12-21", "sleep_minutes": 440, "rhr": 50}],
        baseline={"last_lower_sc_hours_ago": None},
        today=today,
    )
    assert res_a["signal"] == "red"
    assert "6 jam 2 menit" in res_a["text"]
    assert "HRV LOW" in res_a["text"]
    assert "Vonis Menu Hari Ini" in res_a["text"]
    assert "**" not in to_telegram_html(res_a["text"])

    # Scenario B: Optimal sleep + RHR, but S&C Lower Body <48h -> advises Easy today
    res_b = evaluate_morning_readiness(
        wellness_today={"log_date": "2026-12-23", "sleep_minutes": 450, "rhr": 50, "body_battery": 82},
        wellness_history_14d=[{"log_date": "2026-12-22", "sleep_minutes": 450, "rhr": 50}],
        baseline={"last_lower_sc_hours_ago": 24.0},
        today=today,
    )
    assert res_b["signal"] == "green"
    assert "Body Battery 82" in res_b["text"]
    assert "<48 jam" in res_b["text"]
    assert "Easy Run" in res_b["text"]

    # Scenario C: 2 consecutive nights < 7h -> red
    res_c = evaluate_morning_readiness(
        wellness_today={"log_date": "2026-12-23", "sleep_minutes": 395, "rhr": 51},
        wellness_history_14d=[{"log_date": "2026-12-22", "sleep_minutes": 390, "rhr": 50}],
        today=today,
    )
    assert res_c["signal"] == "red"
    assert "2+ malam" in res_c["text"]
    print("[PASS] 3. Multi-Factor Morning Readiness (Sleep Debt, RHR Baseline, HRV, S&C 48h, Block)")


async def _run_morning_retry_test() -> None:
    sent_texts: list[str] = []

    class _FakeBot:
        async def send_message(self, chat_id: int, text: str, parse_mode: str = "", reply_markup=None):
            sent_texts.append(text)

    ctx = SimpleNamespace(bot=_FakeBot())
    db = MagicMock()
    db.get_recent_wellness_logs.return_value = [{"log_date": "2026-12-22", "sleep_minutes": 440, "rhr": 50}]
    db.get_baseline_metrics.return_value = {"avg_rhr": 50, "last_lower_sc_hours_ago": None}
    db.get_active_block.return_value = None
    db.get_weekly_summary.return_value = {"realized_counts": {}}

    garmin = MagicMock()
    # 05:00 attempt: sleep not synced yet -> returns False without sending
    garmin.get_daily_wellness.return_value = {"log_date": "2026-12-23", "sleep_minutes": None, "rhr": 51}

    bot = PaceLabBot(db=db, cipher=MagicMock(), coach=MagicMock())
    bot._get_garmin_for_user = MagicMock(return_value=garmin)

    user = {"chat_id": 123, "garmin_token_encrypted": "tok"}
    ok_5am = await bot.build_and_send_morning_readiness(user, date(2026, 12, 23), ctx, require_sleep=True)
    assert ok_5am is False and len(sent_texts) == 0

    # 06:00 attempt: sleep available -> sends 3-bullet readiness and returns True
    garmin.get_daily_wellness.return_value = {"log_date": "2026-12-23", "sleep_minutes": 430, "sleep_score": 82, "rhr": 50}
    ok_6am = await bot.build_and_send_morning_readiness(user, date(2026, 12, 23), ctx, require_sleep=True)
    assert ok_6am is True and len(sent_texts) == 1
    assert "Morning Readiness" in sent_texts[0]
    print("[PASS] 4. Morning Readiness 05:00-09:00 Sleep-Wait Retry Logic")


if __name__ == "__main__":
    test_easy_plus_6_strides_clean()
    test_false_positive_guard_and_stride_gaps()
    test_morning_readiness_multi_factor()
    asyncio.run(_run_morning_retry_test())
    print("=== ALL STRIDES & READINESS TESTS PASSED ===")
