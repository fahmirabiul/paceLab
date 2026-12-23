from datetime import date, timedelta
from typing import Any, Optional
from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)
from src.periodization import normalize_garmin_hr_zones

LOWER_BODY_KEYWORDS = (
    "SQUAT",
    "LUNGE",
    "DEADLIFT",
    "LEG",
    "CALF",
    "HIP",
    "GLUTE",
    "HAMSTRING",
    "QUAD",
    "STEP_UP",
    "THRUSTER",
    "CLEAN",
    "SNATCH",
)

UPPER_BODY_KEYWORDS = (
    "BENCH",
    "CHEST",
    "PUSH_UP",
    "PRESS",
    "ROW",
    "PULL",
    "LAT",
    "CURL",
    "TRICEP",
    "BICEP",
    "SHOULDER",
    "FLY",
    "PLANK",
    "CRUNCH",
    "CORE",
    "SIT_UP",
)


class GarminAuthError(Exception):
    """Raised when Garmin login or token restoration fails."""


class GarminMFARequired(Exception):
    """Raised when Garmin requires an MFA/2FA code to complete login."""

    def __init__(self, pending_api: Garmin) -> None:
        super().__init__("Garmin MFA code required.")
        self.mfa_state = pending_api


class GarminService:
    """Wrapper around garminconnect 0.3.2+ for multi-user Garmin sync."""

    def __init__(self, client: Garmin) -> None:
        self.client = client

    @classmethod
    def from_token_dump(cls, token_dump: str) -> "GarminService":
        """Restore a Garmin session from serialized DI token JSON."""
        try:
            api = Garmin()
            api.login(tokenstore=token_dump)
            return cls(api)
        except Exception as exc:
            raise GarminAuthError(f"Token Garmin tidak valid atau kedaluwarsa: {exc}") from exc

    @classmethod
    def login(cls, email: str, password: str) -> tuple["GarminService", str]:
        """Login using garminconnect's native curl_cffi multi-strategy auth."""
        try:
            api = Garmin(email, password, return_on_mfa=True)
            mfa_status, _ = api.login()
            if mfa_status == "needs_mfa":
                raise GarminMFARequired(api)
            return cls(api), api.client.dumps()
        except GarminMFARequired:
            raise
        except GarminConnectTooManyRequestsError as exc:
            raise GarminAuthError(
                "Garmin membatasi percobaan login (429). Tunggu beberapa menit lalu coba lagi."
            ) from exc
        except (GarminConnectAuthenticationError, GarminConnectConnectionError) as exc:
            raise GarminAuthError(f"Gagal login Garmin: {exc}") from exc
        except Exception as exc:
            raise GarminAuthError(f"Gagal login Garmin: {exc}") from exc

    @classmethod
    def resume_mfa(cls, pending_api: Garmin, mfa_code: str) -> tuple["GarminService", str]:
        """Complete a pending MFA login using the code provided by the user."""
        try:
            pending_api.resume_login({}, mfa_code)
            return cls(pending_api), pending_api.client.dumps()
        except Exception as exc:
            raise GarminAuthError(f"Verifikasi 2FA Garmin gagal: {exc}") from exc

    def export_token_dump(self) -> str:
        return self.client.client.dumps()

    def get_recent_runs(self, limit: int = 5) -> list[dict[str, Any]]:
        activities = self.client.get_activities(0, max(limit * 3, 15))
        runs = [
            a
            for a in activities
            if "running" in (a.get("activityType", {}).get("typeKey", "")).lower()
        ]
        return runs[:limit]

    def get_runs_last_days(self, days: int = 90, max_scan: int = 100) -> list[dict[str, Any]]:
        """Fetch all running activities within the last N days."""
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        activities = self.client.get_activities(0, max_scan)
        runs = []
        for a in activities:
            type_key = (a.get("activityType", {}).get("typeKey", "")).lower()
            start_local = (a.get("startTimeLocal") or "")[:10]
            if "running" in type_key and start_local >= cutoff:
                runs.append(a)
        return runs

    def get_recent_strength(self, days: int = 7) -> list[dict[str, Any]]:
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        activities = self.client.get_activities(0, 20)
        strength = []
        for a in activities:
            type_key = (a.get("activityType", {}).get("typeKey", "")).lower()
            start_local = (a.get("startTimeLocal") or "")[:10]
            if ("strength" in type_key or "training" in type_key) and start_local >= cutoff:
                strength.append(a)
        return strength

    def get_runs_by_date(self, target_date: date) -> list[dict[str, Any]]:
        """Fetch all running activities on target_date sorted chronologically oldest-first."""
        iso = target_date.isoformat()
        activities = self.client.get_activities_by_date(iso, iso) or []
        runs = [
            a
            for a in activities
            if "running" in (a.get("activityType", {}).get("typeKey", "")).lower()
        ]
        runs.sort(key=lambda a: str(a.get("startTimeLocal") or ""))
        return runs

    def get_strength_for_window(self, end_date: date, days: int = 5) -> list[dict[str, Any]]:
        """Fetch strength activities in [end_date - days, end_date] for historical spacing checks."""
        start_iso = (end_date - timedelta(days=days)).isoformat()
        end_iso = end_date.isoformat()
        activities = self.client.get_activities_by_date(start_iso, end_iso) or []
        return [
            a
            for a in activities
            if any(
                k in (a.get("activityType", {}).get("typeKey", "")).lower()
                for k in ("strength", "training")
            )
        ]

    def get_user_hr_zones(self, hr_max_fallback: Optional[int] = None) -> Optional[dict[str, Any]]:
        """Fetch configured Z1-Z5 HR zones from Garmin profile if available."""
        for method_name in ("get_heart_rate_zones", "get_heart_rate_zones_v2"):
            method = getattr(self.client, method_name, None)
            if not callable(method):
                continue
            try:
                raw = method()
                normalized = normalize_garmin_hr_zones(raw, hr_max_fallback=hr_max_fallback)
                if normalized:
                    return normalized
            except Exception:
                continue
        return None

    def get_strength_focus(self, activity_id: str | int) -> tuple[str, list[str]]:
        """Inspect exercise sets inside a strength activity to guess upper vs lower_full."""
        exercises: list[str] = []
        try:
            data = self.client.get_activity_exercise_sets(activity_id)
            sets = data.get("exerciseSets") or [] if isinstance(data, dict) else []
            for s in sets:
                if s.get("setType") != "ACTIVE":
                    continue
                for ex in s.get("exercises") or []:
                    cat = ex.get("category") or ""
                    name = ex.get("name") or ""
                    label = f"{cat} {name}".strip()
                    if label:
                        exercises.append(label)
        except Exception:
            pass

        if not exercises:
            return "unknown", []

        joined = " ".join(exercises).upper()
        has_lower = any(k in joined for k in LOWER_BODY_KEYWORDS)
        has_upper = any(k in joined for k in UPPER_BODY_KEYWORDS)
        unique_ex = list(dict.fromkeys(exercises))[:5]

        if has_lower:
            return "lower_full", unique_ex
        if has_upper:
            return "upper", unique_ex
        return "unknown", unique_ex

    def get_activity_details(self, activity_id: str | int) -> dict[str, Any]:
        """Fetch splits, typed splits, HR zones, and time-series detail metrics for a run."""
        splits = {}
        typed_splits = {}
        hr_zones = []
        activity_metrics = {}
        try:
            splits = self.client.get_activity_splits(activity_id)
        except Exception:
            splits = {}
        try:
            typed_splits = self.client.get_activity_typed_splits(activity_id)
        except Exception:
            typed_splits = {}
        try:
            hr_zones = self.client.get_activity_hr_in_timezones(activity_id)
        except Exception:
            hr_zones = []
        try:
            activity_metrics = self.client.get_activity_details(activity_id, maxchart=2000) or {}
        except Exception:
            activity_metrics = {}
        return {
            "splits": splits,
            "typed_splits": typed_splits,
            "hr_zones": hr_zones,
            "activity_metrics": activity_metrics,
        }

    def get_daily_wellness(self, target_date: date) -> dict[str, Any]:
        """Fetch sleep, RHR, HRV status, plus optional Body Battery & Garmin Training Readiness."""
        iso = target_date.isoformat()
        sleep_minutes = None
        sleep_score = None
        rhr = None
        hrv_status = None
        body_battery = None
        garmin_readiness_score = None
        garmin_readiness_level = None

        try:
            sleep_data = self.client.get_sleep_data(iso)
            dto = sleep_data.get("dailySleepDTO") or {}
            sleep_seconds = dto.get("sleepTimeSeconds")
            if sleep_seconds:
                sleep_minutes = round(sleep_seconds / 60)
            sleep_scores = dto.get("sleepScores") or {}
            overall = sleep_scores.get("overall") or {}
            sleep_score = overall.get("value")
        except Exception:
            pass

        try:
            stats = self.client.get_stats(iso)
            rhr = stats.get("restingHeartRate")
            body_battery = (
                stats.get("bodyBatteryAtWakeTime")
                or stats.get("bodyBatteryHighestValue")
                or stats.get("bodyBatteryMostRecentValue")
            )
        except Exception:
            pass

        if body_battery is None:
            try:
                bb_list = self.client.get_body_battery(iso, iso) or []
                if bb_list and isinstance(bb_list[0], dict):
                    body_battery = bb_list[0].get("charged") or bb_list[0].get("highestValue")
            except Exception:
                pass

        try:
            hrv_data = self.client.get_hrv_data(iso)
            if isinstance(hrv_data, dict):
                summary = hrv_data.get("hrvSummary") or {}
                hrv_status = summary.get("status")
        except Exception:
            pass

        try:
            tr = self.client.get_morning_training_readiness(iso)
            if isinstance(tr, dict) and tr.get("score") is not None:
                garmin_readiness_score = int(tr["score"])
                garmin_readiness_level = tr.get("level")
        except Exception:
            pass

        return {
            "log_date": iso,
            "sleep_minutes": sleep_minutes,
            "sleep_score": sleep_score,
            "rhr": rhr,
            "hrv_status": hrv_status,
            "body_battery": body_battery,
            "garmin_readiness_score": garmin_readiness_score,
            "garmin_readiness_level": garmin_readiness_level,
        }
