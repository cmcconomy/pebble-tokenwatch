"""ClaudeCodeProvider — owns the in-memory event log and produces UsageSnapshots."""
from __future__ import annotations

import asyncio
import logging
import math
import threading
import time as _time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from tokenwatch.models import LimitSource, OverrideRequest, UsageSnapshot, WindowKind

from .limits import resolve_limit
from .scanner import scan_directory
from .transcript import TurnEvent
from .usage_probe import ProbeResult, probe_usage
from .watcher import TranscriptObserver
from .window import burn_rate_tokens_per_min, completed_window_totals, current_window

# UsageStore is imported lazily inside __init__ to avoid a circular import
# (storage.py imports the TurnEvent type from this package).

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClaudeCodeSettings:
    claude_dir: Path
    plan_tier_override_tokens: int = 0
    retention: timedelta = field(default_factory=lambda: timedelta(days=30))
    enable_cli_probe: bool = True
    cli_probe_ttl_sec: float = 60.0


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
        probe_fn: Callable[[], ProbeResult | None] = probe_usage,
        store: "UsageStore | None" = None,  # noqa: F821 — forward reference
    ) -> None:
        self._settings = settings
        self._clock = clock
        self._probe_fn = probe_fn
        self._store = store
        self._events: deque[TurnEvent] = deque()
        self._user_override: int | None = None
        # threading.Lock protects mutable state from watchdog's background thread.
        self._lock = threading.Lock()
        self._observer: TranscriptObserver | None = None
        # cli_probe cache (TTL-gated)
        self._probe_cache: ProbeResult | None = None
        self._probe_inflight: asyncio.Lock | None = None  # lazy: tied to running loop

    async def start(self) -> None:
        events = scan_directory(self._settings.claude_dir)
        for evt in events:
            self._events.append(evt)
        self._prune()
        # Backfill the store with whatever the warm-start scan found.
        if self._store is not None and events:
            try:
                self._store.add_turns(self.provider_id, events)
            except Exception:
                logger.exception("storage backfill failed")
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
        probe = await self._get_probe() if self._settings.enable_cli_probe else None
        with self._lock:
            snap = self._build_snapshot(probe=probe)
        if self._store is not None:
            try:
                self._store.add_snapshot(
                    snap,
                    session_pct=probe.session_pct if probe else None,
                    weekly_all_pct=probe.weekly_all_pct if probe else None,
                    weekly_sonnet_pct=probe.weekly_sonnet_pct if probe else None,
                )
            except Exception:
                logger.exception("storage write failed (snapshot)")
        return snap

    async def apply_override(self, override: OverrideRequest) -> None:
        with self._lock:
            self._user_override = override.tokens_limit

    # --- internals ---

    def _ingest_sync(self, events: list[TurnEvent]) -> None:
        with self._lock:
            for evt in events:
                self._events.append(evt)
            self._prune()
        if self._store is not None:
            try:
                self._store.add_turns(self.provider_id, events)
            except Exception:
                logger.exception("storage write failed (turns)")

    def _prune(self) -> None:
        cutoff = self._clock() - self._settings.retention
        while self._events and self._events[0].timestamp < cutoff:
            self._events.popleft()

    async def _get_probe(self) -> ProbeResult | None:
        """Return a cached probe if fresh, else run a new one off the event loop.

        Failures are swallowed; caller falls back to inferred resolution.
        """
        now = _time.time()
        cached = self._probe_cache
        if cached is not None and (now - cached.captured_at) < self._settings.cli_probe_ttl_sec:
            return cached
        # Coalesce concurrent callers so we only spawn one claude at a time.
        if self._probe_inflight is None:
            self._probe_inflight = asyncio.Lock()
        async with self._probe_inflight:
            # Another caller may have refreshed while we waited.
            cached = self._probe_cache
            if cached is not None and (_time.time() - cached.captured_at) < self._settings.cli_probe_ttl_sec:
                return cached
            try:
                result = await asyncio.to_thread(self._probe_fn)
            except Exception:
                logger.exception("cli_probe spawn failed")
                result = None
            if result is not None:
                self._probe_cache = result
            return result

    def _build_snapshot(self, *, probe: ProbeResult | None = None) -> UsageSnapshot:
        """Must be called under self._lock."""
        now = self._clock()
        events = list(self._events)
        window = current_window(events, now)
        totals = completed_window_totals(events, now)

        if window is None:
            window_start = now
            window_end = now
            tokens_used = 0
        else:
            window_start = window.start
            window_end = window.end
            tokens_used = window.tokens_used

        # Limit resolution chain: user_override > cli_probe > inferred.
        if self._user_override is not None and self._user_override > 0:
            tokens_limit: int | None = self._user_override
            limit_source = LimitSource.USER
        elif (
            probe is not None
            and probe.session_pct > 0
            and tokens_used > 0
        ):
            # Back-calculate the implied limit from the live percentage so
            # tokens_used / tokens_limit = probe.session_pct/100 on the watch.
            tokens_limit = math.ceil(tokens_used * 100 / probe.session_pct)
            limit_source = LimitSource.CLI_PROBE
        else:
            resolution = resolve_limit(
                completed_totals=totals,
                user_override=None,
                configured_minimum=self._settings.plan_tier_override_tokens,
            )
            tokens_limit = resolution.tokens_limit
            limit_source = resolution.source

        return UsageSnapshot(
            provider_id=self.provider_id,
            display_name=self.display_name,
            window_kind=WindowKind.ROLLING_SESSION,
            window_start=window_start,
            window_end=window_end,
            tokens_used=tokens_used,
            tokens_limit=tokens_limit,
            limit_source=limit_source,
            cost_used_usd=None,
            cost_limit_usd=None,
            burn_rate_tokens_per_min=burn_rate_tokens_per_min(events, now),
            captured_at=now,
        )
