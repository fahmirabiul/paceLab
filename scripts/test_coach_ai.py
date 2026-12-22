"""Quick test for CoachAI (Stage 6 Step 4) using a realistic sample RunAnalysis."""

from src.analytics import RunAnalysis
from src.coach_ai import CoachAI
from src.config import load_settings


def main() -> None:
    settings = load_settings()
    coach = CoachAI(api_key=settings.gemini_api_key, model=settings.gemini_model)

    sample_yellow = RunAnalysis(
        garmin_activity_id="sample-001",
        activity_date="2026-12-21",
        activity_name="Easy Run Pagi",
        session_category="easy",
        distance_km=8.1,
        duration_seconds=3260,
        raw_pace_sec_per_km=402,
        gap_pace_sec_per_km=394,
        elevation_gain_m=42.0,
        elevation_loss_m=40.0,
        avg_hr=151,
        max_hr=164,
        efficiency_factor=0.995,
        cardiac_drift_pct=7.4,
        avg_cadence=172,
        gct_balance_left_pct=51.7,
        zone2_pct=76.5,
        signal_status="yellow",
        anomalies=[
            "Cardiac drift sedang (7.4%, batas ideal <5%).",
            "Durasi di HR Zone 1-2 hanya 76.5% (kebocoran ke zona atas).",
            "Asimetri GCT Balance 51.7% / 48.3% (>1.5%).",
            "Tidur di bawah batas 7 jam: 6j 20m.",
        ],
        highlights=[
            "Rute berkontur (+42m / -40m), evaluasi berpatokan pada GAP 6:34/km."
        ],
        include_biomechanics=True,
    )

    output = coach.evaluate_run(
        sample_yellow,
        session_type="Easy Run",
        wellness_today={"sleep_minutes": 380, "sleep_score": 78, "rhr": 54},
        baseline={"avg_ef": 1.01, "avg_rhr": 52},
        recent_sc_hours_ago=36.0,
    )
    print("=== CONTOH OUTPUT PACELAB (GEMINI) ===\n")
    print(output)


if __name__ == "__main__":
    main()
