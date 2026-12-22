"""Unit & integration tests for VDOT pace profile, Garmin HR zones, and /sync [tanggal]."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.analytics import analyze_run
from src.bot import HELP_GUIDE_TEXT, PaceLabBot, parse_sync_date_arg
from src.db import Database
from src.formatting import to_telegram_html
from src.periodization import (
    calculate_hr_zones_from_max,
    format_vdot_profile_text,
    get_vdot_training_paces,
    normalize_garmin_hr_zones,
)


def test_vdot_paces_and_hr_zones() -> None:
    paces = get_vdot_training_paces(45.0)
    assert set(paces.keys()) == {"E", "M", "T", "I", "R"}
    for val in paces.values():
        assert "/km" in val

    garmin_raw = [
        {
            "sport": "RUNNING",
            "maxHeartRateUsed": 192,
            "zone1Floor": 96,
            "zone2Floor": 125,
            "zone3Floor": 152,
            "zone4Floor": 169,
            "zone5Floor": 179,
        }
    ]
    gz = normalize_garmin_hr_zones(garmin_raw)
    assert gz is not None and gz["source"] == "garmin_profile"
    assert gz["Z2"] == {"label": "Easy / Aerobic", "min_bpm": 125, "max_bpm": 151}

    fb = calculate_hr_zones_from_max(188)
    assert fb["source"] == "hr_max_fallback"
    assert fb["Z2"]["min_bpm"] == int(round(188 * 0.65))

    txt = format_vdot_profile_text({"vdot": 45.0, "hr_zones": gz})
    assert "Easy (E):" in txt
    assert "Interval (I):" in txt
    assert "Profil Garmin" in txt
    assert "400m" not in txt and "200m" not in txt
    assert "**" not in to_telegram_html(txt)
    print("[PASS] 1. VDOT Per-Km Paces & Garmin/HR-Max Zone Mapping")


def test_parse_sync_date_arg() -> None:
    today = date(2026, 12, 22)
    assert parse_sync_date_arg([], today=today) is None
    assert parse_sync_date_arg(["kemarin"], today=today) == date(2026, 12, 21)
    assert parse_sync_date_arg(["20-12-2026"], today=today) == date(2026, 12, 20)
    assert parse_sync_date_arg(["19/12/2026"], today=today) == date(2026, 12, 19)
    assert parse_sync_date_arg(["2026-12-18"], today=today) == date(2026, 12, 18)
    assert "/sync YYYY-MM-DD" in HELP_GUIDE_TEXT
    assert "Profil VDOT &amp; Pace" in HELP_GUIDE_TEXT
    print("[PASS] 2. /sync [tanggal] Parser & Help Guide")


def test_chronological_baseline_excludes_future() -> None:
    # Mock Supabase query chain to verify chronological filtering logic in Database.get_baseline_metrics
    acts_data = [
        {
            "garmin_activity_id": "run_past",
            "activity_type": "run",
            "session_label": "Easy Run",
            "duration_seconds": 2400,
            "efficiency_factor": 1.05,
            "activity_started_at": "2026-12-10T06:00:00+07:00",
            "activity_date": "2026-12-10",
        },
        {
            "garmin_activity_id": "sc_past",
            "activity_type": "strength",
            "sc_focus": "lower_full",
            "session_label": "S&C Lower",
            "duration_seconds": 2400,
            "efficiency_factor": None,
            "activity_started_at": "2026-12-14T18:00:00+07:00",
            "activity_date": "2026-12-14",
        },
        {
            "garmin_activity_id": "sc_future",
            "activity_type": "strength",
            "sc_focus": "lower_full",
            "session_label": "S&C Future",
            "duration_seconds": 2400,
            "efficiency_factor": None,
            "activity_started_at": "2026-12-17T18:00:00+07:00",
            "activity_date": "2026-12-17",
        },
    ]
    well_data = [
        {"log_date": "2026-12-12", "rhr": 50, "sleep_minutes": 440},
        {"log_date": "2026-12-15", "rhr": 65, "sleep_minutes": 300},  # same day as run; prior baseline excludes it
    ]

    class _MockQuery:
        def __init__(self, table_name: str) -> None:
            self.table_name = table_name
            self._rows = list(acts_data if table_name == "activity_logs" else well_data)

        def select(self, *_): return self
        def eq(self, *_): return self
        def gte(self, col, val):
            self._rows = [r for r in self._rows if str(r.get(col) or "") >= str(val)]
            return self
        def lte(self, col, val):
            self._rows = [r for r in self._rows if str(r.get(col) or "") <= str(val)]
            return self
        def execute(self):
            return SimpleNamespace(data=self._rows)

    db = Database.__new__(Database)
    db.client = SimpleNamespace(table=lambda name: _MockQuery(name))

    ref_dt = datetime(2026, 12, 15, 6, 0, tzinfo=timezone(timedelta(hours=7)))
    baseline = db.get_baseline_metrics(
        user_id=1,
        days=28,
        reference_date=date(2026, 12, 15),
        reference_dt=ref_dt,
        exclude_garmin_id="run_target",
    )
    assert baseline["avg_ef"] == 1.05
    assert baseline["avg_rhr"] == 50.0
    # 2026-12-14 18:00 -> 2026-12-15 06:00 = 12.0 hours ago (ignores Dec 17 future S&C)
    assert baseline["last_lower_sc_hours_ago"] == 12.0
    print("[PASS] 3. Chronological Historical Context (Ignores Future S&C & RHR)")


async def _run_date_sync_scenarios() -> None:
    sent_messages: list[tuple[str, Any]] = []

    class _FakeBot:
        async def send_message(self, chat_id: int, text: str, parse_mode: str = "", reply_markup: Any = None):
            sent_messages.append((text, reply_markup))

    fake_ctx = SimpleNamespace(bot=_FakeBot())

    db = MagicMock()
    db.activity_exists.return_value = True
    db.get_active_block.return_value = None
    db.get_baseline_metrics.return_value = {"avg_ef": 1.0, "avg_rhr": 52}
    # Run 1 is cached (Opsi A), Run 2 is uncached
    db.get_activity_by_garmin_id.side_effect = [
        {"garmin_activity_id": "r1", "ai_evaluation": "🟢 Easy Run | Cached Eval"},
        None,
    ]

    garmin = MagicMock()
    garmin.get_runs_by_date.return_value = [
        {"activityId": "r1", "startTimeLocal": "2026-12-20 06:00:00", "distance": 5000, "duration": 1800, "averageHR": 140},
        {"activityId": "r2", "startTimeLocal": "2026-12-20 17:00:00", "distance": 4000, "duration": 1400, "averageHR": 145},
    ]
    garmin.get_strength_for_window.return_value = []
    garmin.get_daily_wellness.return_value = {"log_date": "2026-12-20", "sleep_minutes": 440, "rhr": 51}
    garmin.get_activity_details.return_value = {"splits": {}, "typed_splits": {}, "hr_zones": []}

    coach = MagicMock()
    coach.evaluate_run.return_value = "🟢 **Easy Run Sore** | 4.0 km\nVonis: Sesi sore mulus."

    bot = PaceLabBot(db=db, cipher=MagicMock(), coach=coach)
    await bot.evaluate_runs_for_date(
        user={"chat_id": 99},
        garmin=garmin,
        target_date=date(2026, 12, 20),
        context=fake_ctx,
    )

    # Both runs evaluated sequentially: 1st from cache with [Evaluasi Ulang], 2nd fresh without buttons
    assert len(sent_messages) == 2
    assert "Cached Eval" in sent_messages[0][0]
    assert sent_messages[0][1] is not None
    assert sent_messages[0][1].inline_keyboard[0][0].callback_data == "reeval_r1"
    assert "Sesi sore mulus" in sent_messages[1][0]
    assert sent_messages[1][1] is None
    assert coach.evaluate_run.call_count == 1
    assert db.upsert_activity_log.call_count == 1
    print("[PASS] 4. Multi-Session Date Sync + Opsi A Cache + [Evaluasi Ulang] Button")


def test_autolap_active_easy_and_long_not_cruise_intervals() -> None:
    # Regression test: 8.77 km Easy Run with 9 Garmin auto-laps tagged ACTIVE (0 RECOVERY laps)
    easy_9laps = {
        "activityId": "easy_auto_9",
        "startTimeLocal": "2026-12-21 06:00:00",
        "activityName": "Running",
        "distance": 8770.0,
        "duration": 3630.0,  # ~6:54/km
        "averageHR": 146,
        "averageRunningCadenceInStepsPerMinute": 173,
    }
    auto_laps = [
        {"type": "ACTIVE", "intensityType": "ACTIVE", "distance": 1000, "duration": 414, "averageHR": 146, "averageRunCadence": 173}
        for _ in range(8)
    ] + [
        {"type": "ACTIVE", "intensityType": "ACTIVE", "distance": 770, "duration": 318, "averageHR": 148, "averageRunCadence": 173}
    ]
    res_easy = analyze_run(
        easy_9laps,
        {"typed_splits": {"splits": auto_laps}, "splits": {"lapDTOs": auto_laps}, "hr_zones": [{"zoneNumber": 2, "secsInZone": 3400}]},
    )
    assert res_easy.is_interval_workout is False
    assert res_easy.session_category == "easy"
    assert res_easy.activity_name == "Easy Run"

    # Regression test: 14 km Long Run with 14 ACTIVE auto-laps
    long_14laps = {
        "activityId": "long_auto_14",
        "startTimeLocal": "2026-12-20 06:00:00",
        "activityName": "Running",
        "distance": 14000.0,
        "duration": 5880.0,
        "averageHR": 148,
        "averageRunningCadenceInStepsPerMinute": 172,
    }
    long_laps = [
        {"type": "ACTIVE", "intensityType": "ACTIVE", "distance": 1000, "duration": 420, "averageHR": 148, "averageRunCadence": 172}
        for _ in range(14)
    ]
    res_long = analyze_run(
        long_14laps,
        {"typed_splits": {"splits": long_laps}, "splits": {"lapDTOs": long_laps}, "hr_zones": [{"zoneNumber": 2, "secsInZone": 5400}]},
    )
    assert res_long.is_interval_workout is False
    assert res_long.session_category == "long_run"
    assert res_long.activity_name == "Long Run"
    print("[PASS] 5. Regression: Garmin ACTIVE Auto-Laps Classify as Easy/Long Run (Not Cruise Intervals)")


if __name__ == "__main__":
    test_vdot_paces_and_hr_zones()
    test_parse_sync_date_arg()
    test_chronological_baseline_excludes_future()
    asyncio.run(_run_date_sync_scenarios())
    test_autolap_active_easy_and_long_not_cruise_intervals()
    print("=== ALL VDOT & DATE SYNC TESTS PASSED ===")
