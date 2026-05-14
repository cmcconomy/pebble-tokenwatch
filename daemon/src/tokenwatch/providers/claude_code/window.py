"""Pure 5-hour-session window math for ClaudeCodeProvider."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .transcript import TurnEvent

WINDOW_DURATION = timedelta(hours=5)
BURN_RATE_WINDOW = timedelta(minutes=5)


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    tokens_used: int


def _window_start_indices(events: list[TurnEvent]) -> list[int]:
    """Indices of events that begin a new 5h window. Once an event falls
    outside the current window, it becomes the new anchor."""
    if not events:
        return []
    starts = [0]
    anchor = events[0].timestamp
    for i in range(1, len(events)):
        if events[i].timestamp >= anchor + WINDOW_DURATION:
            starts.append(i)
            anchor = events[i].timestamp
    return starts


def current_window(events: list[TurnEvent], now: datetime) -> Window | None:
    """The window containing `now`, or None if no active window."""
    if not events:
        return None
    events = sorted(events, key=lambda e: e.timestamp)
    starts = _window_start_indices(events)
    last_start_idx = starts[-1]
    window_start = events[last_start_idx].timestamp
    window_end = window_start + WINDOW_DURATION
    if not (window_start <= now < window_end):
        return None
    total = sum(
        e.total_tokens
        for e in events[last_start_idx:]
        if e.timestamp < window_end
    )
    return Window(start=window_start, end=window_end, tokens_used=total)


def completed_window_totals(events: list[TurnEvent], now: datetime) -> list[int]:
    """Totals for every window whose end is <= now, in chronological order."""
    if not events:
        return []
    events = sorted(events, key=lambda e: e.timestamp)
    starts = _window_start_indices(events)
    totals: list[int] = []
    for i, start_idx in enumerate(starts):
        window_start = events[start_idx].timestamp
        window_end = window_start + WINDOW_DURATION
        if window_end > now:
            break
        end_idx = starts[i + 1] if i + 1 < len(starts) else len(events)
        total = sum(
            e.total_tokens
            for e in events[start_idx:end_idx]
            if e.timestamp < window_end
        )
        totals.append(total)
    return totals


def burn_rate_tokens_per_min(events: list[TurnEvent], now: datetime) -> float:
    """Tokens summed over the last 5 minutes / 5."""
    if not events:
        return 0.0
    cutoff = now - BURN_RATE_WINDOW
    recent = sum(e.total_tokens for e in events if cutoff < e.timestamp <= now)
    return recent / (BURN_RATE_WINDOW.total_seconds() / 60.0)
