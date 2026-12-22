"""Interactive local test for Garmin sync + Pre-Computation Engine (Stage 6 Step 3)."""

from datetime import date
from getpass import getpass
from pathlib import Path
from src.analytics import analyze_run, format_pace
from src.garmin_service import GarminAuthError, GarminMFARequired, GarminService

SESSION_FILE = Path(".garth_test_session")


def get_garmin_client() -> GarminService:
    if SESSION_FILE.exists():
        try:
            print("Memakai session token lokal tersimpan (.garth_test_session)...")
            return GarminService.from_token_dump(SESSION_FILE.read_text(encoding="utf-8"))
        except GarminAuthError:
            print("Session lokal kedaluwarsa, login ulang...")

    email = input("Garmin Email: ").strip()
    password = getpass("Garmin Password (disembunyikan): ")

    try:
        garmin, token_dump = GarminService.login(email, password)
    except GarminMFARequired as mfa_err:
        code = input("Masukkan kode 2FA/MFA dari email/authenticator: ").strip()
        garmin, token_dump = GarminService.resume_mfa(mfa_err.mfa_state, code)

    SESSION_FILE.write_text(token_dump, encoding="utf-8")
    print("Session token disimpan lokal ke .garth_test_session (tidak perlu login SSO lagi).")
    return garmin


def main() -> None:
    print("=== paceLab: Test Garmin Sync & Pre-Computation ===")
    garmin = get_garmin_client()

    runs = garmin.get_recent_runs(limit=1)
    if not runs:
        print("Tidak ada aktivitas lari ditemukan.")
        return

    latest = runs[0]
    act_id = latest["activityId"]
    act_date = date.fromisoformat((latest.get("startTimeLocal") or "")[:10])
    details = garmin.get_activity_details(act_id)
    wellness = garmin.get_daily_wellness(act_date)

    result = analyze_run(latest, details, wellness_today=wellness)

    signal_icon = {"green": "[GREEN]", "yellow": "[YELLOW]", "red": "[RED]"}[result.signal_status]
    print("\n--- HASIL PRE-COMPUTATION PYTHON ---")
    print(f"{signal_icon} {result.activity_name} ({result.activity_date})")
    print(f"Jarak: {result.distance_km} km | Raw Pace: {format_pace(result.raw_pace_sec_per_km)} | GAP: {format_pace(result.gap_pace_sec_per_km)}")
    print(f"Avg HR: {result.avg_hr} bpm | EF: {result.efficiency_factor} | Drift: {result.cardiac_drift_pct}%")
    print(f"Cadence: {result.avg_cadence} spm | GCT Balance: {result.gct_balance_left_pct}% | Zone 1-2: {result.zone2_pct}%")
    print(f"Wellness ({wellness['log_date']}): Tidur {wellness['sleep_minutes']} menit | Score {wellness['sleep_score']} | RHR {wellness['rhr']} bpm")
    print("Highlights:", result.highlights or "-")
    print("Anomalies:", result.anomalies or "-")
    print("Inject Modul Biomekanika (Dicharry)?", result.include_biomechanics)


if __name__ == "__main__":
    main()
