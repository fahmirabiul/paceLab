"""Novice / Non-Technical User UX Test Suite for paceLab."""

import html.parser
from src.bot import HELP_GUIDE_TEXT, _format_sessions_preview
from src.periodization import estimate_vdot_from_run, parse_distance_km, parse_flexible_race_date


class _TagValidator(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack and self.stack[-1] == tag, f"Mismatched HTML tag </{tag}>"
        self.stack.pop()


def assert_valid_tg_html(text: str) -> None:
    p = _TagValidator()
    p.feed(text)
    assert not p.stack, f"Unclosed HTML tags: {p.stack}"


def test_novice_inputs() -> None:
    assert parse_distance_km("10") == 10.0
    assert parse_distance_km("10km") == 10.0
    assert parse_distance_km("21,1 km") == 21.1
    assert parse_distance_km("5k") == 5.0
    assert parse_flexible_race_date("2027-05") == ("2027-05-15", True)
    assert parse_flexible_race_date("2027-05-23") == ("2027-05-23", False)
    print("[PASS] 1. Novice Distance & Date Inputs (10km, 21,1 km, YYYY-MM)")


def test_vdot_estimation() -> None:
    # 5K in 26:29 (1589s) should be ~35.9 - 36.1 VDOT
    v = estimate_vdot_from_run(5.0, 1589)
    assert v is not None and 35.0 <= v <= 37.0, f"Unexpected VDOT: {v}"
    assert estimate_vdot_from_run(1.5, 400) is None  # too short for VDOT estimate
    print(f"[PASS] 2. Auto-VDOT Estimation from Garmin (5K 26:29 -> VDOT {v})")


def test_html_views() -> None:
    assert_valid_tg_html(HELP_GUIDE_TEXT)
    assert "`" not in HELP_GUIDE_TEXT
    preview = _format_sessions_preview(
        [
            {
                "block_name": "Fase II & Speed <Test>",
                "start_date": "2026-12-01",
                "end_date": "2027-01-31",
                "weekly_volume_target": "36-42 km",
                "sessions": [
                    {"category": "easy", "label": "Easy 45-60m", "count": 2, "day": None},
                    {"category": "long_run", "label": "Long Run (Q1)", "count": 1, "day": "sabtu"},
                    {"category": "quality", "label": "Repetition 200m/400m (Q2)", "count": 1, "day": None},
                    {"category": "strength", "label": "S&C Performance", "count": 1, "day": None},
                ],
            }
        ]
    )
    assert_valid_tg_html(preview)
    assert "[long_run]" not in preview and "[quality]" not in preview
    assert "🛣️" in preview and "⚡" in preview and "🏋️" in preview
    print("[PASS] 3. Novice HTML Views & Clean Icons (Help + Plan Preview)")


if __name__ == "__main__":
    test_novice_inputs()
    test_vdot_estimation()
    test_html_views()
    print("=== ALL NOVICE UX TESTS PASSED ===")
