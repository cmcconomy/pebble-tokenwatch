"""ClaudeCodeProvider — owns the in-memory event log and produces UsageSnapshots."""
from __future__ import annotations

import logging
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from tokenwatch.models import LimitSource, OverrideRequest, UsageSnapshot, WindowKind

from .limits import resolve_limit
from .scanner import scan_directory
from .transcript import TurnEvent
from .watcher import TranscriptObserver
from .window import burn_rate_tokens_per_min, completed_window_totals, current_window

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClaudeCodeSettings:
    claude_dir: Path
    plan_tier_override_tokens: int = 0
    retention: timedelta = field(default_factory=lambda: timedelta(days=30))


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


class ClaudeCodeProvider:
    provider_id = "claude-code"
    display_name = "Claude Code"

    def __init__(
        self,
        *,
        settings: ClaudeCodeSettings,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._settings = settings
        self._clock = clock
        self._events: deque[TurnEvent] = deque()
        self._user_override: int | None = None
        # threading.Lock protects mutable state from watchdog's background thread.
        self._lock = threading.Lock()
        self._observer: TranscriptObserver | None = None

    async def start(self) -> None:
        # Warm start from disk — single-threaded at this point, no lock needed.
        for evt in scan_directory(self._settings.claude_dir):
            self._events.append(evt)
        self._prune()
        # Start observer — _ingest_sync will be called from watchdog's thread.
        observer = TranscriptObserver(
            claude_dir=self._settings.claude_dir,
            on_events=self._ingest_sync,
        )
        observer.start()
        self._observer = observer

    async def stop(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer = None

    async def snapshot(self) -> UsageSnapshot:
        with self._lock:
            return self._build_snapshot()

    async def apply_override(self, override: OverrideRequest) -> None:
        with self._lock:
            self._user_override = override.tokens_limit

    # --- internals ---

    def _ingest_sync(self, events: list[TurnEvent]) -> None:
        """Called from watchdog's background thread; protected by threading.Lock."""
        with self._lock:
            for evt in events:
                self._events.append(evt)
            self._prune()

    def _prune(self) -> None:
        """Must be called under self._lock (or before observer starts)."""
        cutoff = self._clock() - self._settings.retention
        while self._events and self._events[0].timestamp < cutoff:
            self._events.popleft()

    def _build_snapshot(self) -> UsageSnapshot:
        """Must be called under self._lock."""
        now = self._clock()
        events = list(self._events)
        window = current_window(events, now)
        totals = completed_window_totals(events, now)
        resolution = resolve_limit(
            completed_totals=totals,
            user_override=self._user_override,
            configured_minimum=self._settings.plan_tier_override_tokens,
        )
        if window is None:
            window_start = now
            window_end = now
            tokens_used = 0
        else:
            window_start = window.start
            window_end = window.end
            tokens_used = window.tokens_used
        return UsageSnapshot(
            provider_id=self.provider_id,
            display_name=self.display_name,
            window_kind=WindowKind.ROLLING_SESSION,
            window_start=window_start,
            window_end=window_end,
            tokens_used=tokens_used,
            tokens_limit=resolution.tokens_limit,
            limit_source=resolution.source,
            cost_used_usd=None,
            cost_limit_usd=None,
            burn_rate_tokens_per_min=burn_rate_tokens_per_min(events, now),
            captured_at=now,
        )
