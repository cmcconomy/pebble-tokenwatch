from datetime import datetime, timedelta, timezone

from tokenwatch.providers.claude_code.transcript import TurnEvent
from tokenwatch.providers.claude_code.window import (
    WINDOW_DURATION,
    Window,
    burn_rate_tokens_per_min,
    completed_window_totals,
    current_window,
)

UTC = timezone.utc


def _evt(minute: int, tokens: int = 100) -> TurnEvent:
    base = datetime(2026, 5, 14, 12, 0, tzinfo=UTC)
    return TurnEvent(
        timestamp=base + timedelta(minutes=minute),
        total_tokens=tokens,
        model="claude-opus-4-7",
        session_id="s",
    )


def test_window_duration_is_5h():
    assert WINDOW_DURATION == timedelta(hours=5)


def test_no_events_returns_none():
    assert current_window([], datetime(2026, 5, 14, 12, tzinfo=UTC)) is None


def test_single_session_within_window():
    events = [_evt(0, 100), _evt(30, 200), _evt(60, 300)]
    w = current_window(events, datetime(2026, 5, 14, 13, tzinfo=UTC))
    assert w == Window(
        start=datetime(2026, 5, 14, 12, 0, tzinfo=UTC),
        end=datetime(2026, 5, 14, 17, 0, tzinfo=UTC),
        tokens_used=600,
    )


def test_gap_starts_new_window():
    # First event at 12:00, second at 18:00 (>5h gap) → second is a new window start.
    events = [
        _evt(0, 100),
        TurnEvent(
            timestamp=datetime(2026, 5, 14, 18, 0, tzinfo=UTC),
            total_tokens=500,
            model="m",
            session_id="s",
        ),
    ]
    w = current_window(events, datetime(2026, 5, 14, 19, tzinfo=UTC))
    assert w is not None
    assert w.start == datetime(2026, 5, 14, 18, 0, tzinfo=UTC)
    assert w.tokens_used == 500


def test_current_window_closed_returns_none():
    events = [_evt(0, 100)]
    # 6 hours later — past window_end of 17:00.
    later = datetime(2026, 5, 14, 18, tzinfo=UTC)
    assert current_window(events, later) is None


def test_completed_window_totals_excludes_active():
    # Two completed windows + one in-progress.
    events = [
        TurnEvent(datetime(2026, 5, 1, 12, tzinfo=UTC), 1000, "m", "s1"),
        TurnEvent(datetime(2026, 5, 1, 13, tzinfo=UTC), 1000, "m", "s1"),
        TurnEvent(datetime(2026, 5, 2, 12, tzinfo=UTC), 2000, "m", "s2"),
        TurnEvent(datetime(2026, 5, 2, 14, tzinfo=UTC), 2000, "m", "s2"),
        TurnEvent(datetime(2026, 5, 14, 12, tzinfo=UTC), 500, "m", "s3"),
    ]
    now = datetime(2026, 5, 14, 13, tzinfo=UTC)
    totals = completed_window_totals(events, now)
    assert totals == [2000, 4000]


def test_burn_rate_uses_last_5_minutes():
    now = datetime(2026, 5, 14, 12, 10, tzinfo=UTC)
    events = [
        _evt(0, 1000),   # outside 5-min window
        _evt(6, 500),    # inside
        _evt(8, 500),    # inside
        _evt(10, 1000),  # at `now`, inside
    ]
    rate = burn_rate_tokens_per_min(events, now)
    # (500 + 500 + 1000) / 5 = 400
    assert rate == 400.0


def test_burn_rate_empty_returns_zero():
    assert burn_rate_tokens_per_min([], datetime(2026, 5, 14, tzinfo=UTC)) == 0.0


def test_continuous_usage_spans_window_boundary():
    """Events every minute for 8 hours must span two windows (no >=5h gap exists)."""
    base = datetime(2026, 5, 14, 12, 0, tzinfo=UTC)
    events = [
        TurnEvent(
            timestamp=base + timedelta(minutes=m),
            total_tokens=10,
            model="m",
            session_id="s",
        )
        for m in range(0, 8 * 60 + 1)  # 0..480
    ]
    # Window 1: 12:00–17:00 → events at m=0..299 inclusive → 300 events × 10 = 3000.
    # Window 2: anchor at m=300 (17:00), end at 22:00. now=18:00 is inside.
    #   Events m=300..480 are all < window_end (22:00) → 181 events × 10 = 1810.
    now = datetime(2026, 5, 14, 18, 0, tzinfo=UTC)
    w = current_window(events, now)
    assert w is not None
    assert w.start == datetime(2026, 5, 14, 17, 0, tzinfo=UTC)
    assert w.tokens_used == 1810
    totals = completed_window_totals(events, now)
    assert totals == [3000]
