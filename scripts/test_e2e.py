"""Comprehensive End-to-End test suite for paceLab (formatting, analytics, periodization, AI, DB)."""

from src.analytics import analyze_run
from src.coach_ai import CoachAI
from src.config import load_settings
from src.crypto import SecretCipher
from src.db import Database
from src.formatting import format_minutes_hm, split_telegram_message, to_telegram_html
from src.periodization import generate_auto_blocks, parse_flexible_race_date


def test_formatting() -> None:
    assert format_minutes_hm(343) == "5 jam 43 menit"
    sample = "**📊 RINGKASAN MESO**\n[long_run] & HR < 155 *HRV LOW* `VDOT 36`"
    html_out = to_telegram_html(sample)
    assert "<b>📊 RINGKASAN MESO</b>" in html_out
    assert "<i>HRV LOW</i>" in html_out
    assert "<code>VDOT 36</code>" in html_out
    assert "[long_run]" in html_out
    assert "&amp;" in html_out and "&lt;" in html_out
    assert "**" not in html_out

    long_msg = "\n".join(["• Baris uji ergonomi" for _ in range(300)])
    chunks = split_telegram_message(long_msg, max_len=1000)
    assert len(chunks) > 1 and all(len(c) <= 1000 for c in chunks)
    print("[PASS] 1. Formatting & HTML Safety")


def test_periodization() -> None:
    assert parse_flexible_race_date("2027-05") == ("2027-05-15", True)
    assert parse_flexible_race_date("2027-05-23") == ("2027-05-23", False)
    b1 = generate_auto_blocks("10K Sub-50", 10, "2027-05-23")
    b2 = generate_auto_blocks("10K Sub-50", 10, "2027-05-23", "HM Sub-2:00", 21.1, "2027-09-19")
    assert len(b1) == 4 and len(b2) == 6
    print("[PASS] 2. Periodization & Flexible Race Dates")


def test_analytics_scenarios() -> None:
    # A. Easy Run mulus
    easy_act = {
        "activityId": "e1",
        "startTimeLocal": "2026-12-20 06:00:00",
        "activityName": "Easy Run",
        "distance": 8000,
        "duration": 3200,
        "averageHR": 146,
        "averageRunningCadenceInStepsPerMinute": 174,
    }
    easy_det = {
        "splits": {
            "lapDTOs": [
                {"distance": 4000, "duration": 1600, "averageHR": 145, "averageRunCadence": 174},
                {"distance": 4000, "duration": 1600, "averageHR": 147, "averageRunCadence": 174},
            ]
        },
        "hr_zones": [{"zoneNumber": 2, "secsInZone": 3000}],
    }
    res_easy = analyze_run(easy_act, easy_det, wellness_today={"sleep_minutes": 440, "rhr": 51})
    assert res_easy.signal_status == "green" and not res_easy.is_interval_workout

    # B. Repetition session (walking rest must NOT trigger drift/cadence fatigue!)
    rep_act = {
        "activityId": "r1",
        "startTimeLocal": "2026-12-22 06:00:00",
        "activityName": "Running",
        "distance": 5010,
        "duration": 2230,
        "averageHR": 132,
        "averageRunningCadenceInStepsPerMinute": 146,
    }
    rep_det = {
        "typed_splits": {
            "splits": [
                {"type": "WARMUP", "distance": 1500, "duration": 600, "averageHR": 135, "averageRunCadence": 170},
                {"type": "INTERVAL", "distance": 200, "duration": 55, "averageHR": 158, "averageRunCadence": 190},
                {"type": "RECOVERY", "distance": 200, "duration": 140, "averageHR": 115, "averageRunCadence": 110},
                {"type": "INTERVAL", "distance": 200, "duration": 54, "averageHR": 162, "averageRunCadence": 192},
                {"type": "RECOVERY", "distance": 200, "duration": 145, "averageHR": 116, "averageRunCadence": 108},
            ]
        },
        "hr_zones": [],
    }
    res_rep = analyze_run(
        rep_act,
        rep_det,
        wellness_today={"sleep_minutes": 343, "rhr": 51, "hrv_status": "LOW"},
        baseline={"last_lower_sc_hours_ago": None},
    )
    assert res_rep.is_interval_workout and res_rep.cardiac_drift_pct is None
    assert res_rep.work_summary and res_rep.work_summary["work_avg_cadence"] == 191
    assert res_rep.signal_status == "red"  # sleep < 6h triggers red, NOT S&C
    assert not any("S&C" in a for a in res_rep.anomalies)
    print("[PASS] 3. Analytics Engine (Easy + Repetition + Upper/Lower S&C isolation)")
    return res_rep


def test_ai_readability_and_db(rep_analysis) -> None:
    settings = load_settings()
    cipher = SecretCipher(settings.encryption_key)
    assert cipher.decrypt(cipher.encrypt("pacelab-secret")) == "pacelab-secret"
    db = Database(settings.supabase_url, settings.supabase_key)
    assert db.health_check()

    coach = CoachAI(api_key=settings.gemini_api_key, model=settings.gemini_model)

    run_txt = coach.evaluate_run(
        rep_analysis,
        wellness_today={"sleep_minutes": 343, "sleep": "5 jam 43 menit", "rhr": 51, "hrv_status": "LOW"},
        baseline={"avg_ef": 1.01, "avg_rhr": 51},
        recent_sc_hours_ago=None,
    )
    assert not run_txt.endswith("?")
    assert "343 menit" not in run_txt
    run_html = to_telegram_html(run_txt)
    assert "**" not in run_html

    meso_txt = coach.evaluate_meso(
        {
            "week_start": "2026-12-21",
            "today": "2026-12-22",
            "total_km": 5.01,
            "run_count": 1,
            "realized_counts": {"easy": 0, "quality": 1, "long_run": 0, "strength_performance_lower": 0, "strength_upper": 1},
            "runs": [{"date": "2026-12-22", "label": "Repetition 200m/400m", "km": 5.01, "signal": "red"}],
            "strength_sessions": [{"date": "2026-12-21", "sc_focus": "upper", "label": "Strength"}],
            "wellness_week": [{"date": "2026-12-22", "sleep": "5 jam 43 menit", "rhr": 51, "hrv_status": "LOW"}],
            "active_block": {"block_name": "Fase II", "weekly_volume_target": "4-5 sesi"},
        }
    )
    assert not meso_txt.endswith("?")
    meso_html = to_telegram_html(meso_txt)
    assert "**" not in meso_html

    makro_txt = coach.evaluate_makro(
        {
            "today": "2026-12-22",
            "vdot": 36.0,
            "plan_mode": "byop",
            "race_goals": [
                {"priority": "primary", "race_name": "10K Sub-50", "distance_km": 10, "race_date": "2027-05-23", "is_estimated_date": False, "days_remaining": 152, "weeks_remaining": 22}
            ],
            "total_runs_90d": 18,
            "total_km_90d": 145.2,
            "ef_trend_90d": [{"date": "2026-11-25", "ef": 0.98}, {"date": "2026-12-20", "ef": 1.02}],
        }
    )
    assert not makro_txt.endswith("?")
    makro_html = to_telegram_html(makro_txt)
    assert "**" not in makro_html

    print("[PASS] 4. DB + Crypto + Live Gemini Ergonomics\n")
    print("--- PREVIEW /sync (HTML READY) ---\n" + run_html + "\n")
    print("--- PREVIEW /meso (HTML READY) ---\n" + meso_html + "\n")
    print("--- PREVIEW /makro (HTML READY) ---\n" + makro_html + "\n")


if __name__ == "__main__":
    test_formatting()
    test_periodization()
    rep = test_analytics_scenarios()
    test_ai_readability_and_db(rep)
    print("=== ALL E2E TESTS PASSED ===")
