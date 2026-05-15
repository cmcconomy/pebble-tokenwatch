"""Integration tests for the cli_probe path in ClaudeCodeProvider.

The probe function is injected so we never spawn a real `claude` subprocess.
"""
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator

import pytest

from tokenwatch.models import LimitSource, OverrideRequest
from tokenwatch.providers.claude_code.provider import (
    ClaudeCodeProvider,
    ClaudeCodeSettings,
)
from tokenwatch.providers.claude_code.usage_probe import ProbeResult

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def claude_dir(tmp_path: Path) -> Iterator[Path]:
    proj = tmp_path / "projects" / "demo"
    proj.mkdir(parents=True)
    (proj / "session.jsonl").write_text(
        (FIXTURES / "multi_session.jsonl").read_text()
    )
    yield tmp_path


def _fake_probe(session_pct: int = 20) -> Callable[[], ProbeResult | None]:
    """Return a probe_fn that yields a fixed ProbeResult with `captured_at=now`."""
    def fn() -> ProbeResult | None:
        return ProbeResult(
            session_pct=session_pct,
            weekly_all_pct=6,
            weekly_sonnet_pct=1,
            captured_at=time.time(),
        )
    return fn


@pytest.mark.asyncio
async def test_cli_probe_back_calculates_limit_from_percentage(claude_dir: Path):
    """Given probe pct=20% and tokens_used=4500, tokens_limit should be 22500."""
    settings = ClaudeCodeSettings(claude_dir=claude_dir, plan_tier_override_tokens=0,
                                  enable_cli_probe=True)
    now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
    provider = ClaudeCodeProvider(
        settings=settings,
        clock=lambda: now,
        probe_fn=_fake_probe(session_pct=20),
    )
    await provider.start()
    try:
        snap = await provider.snapshot()
    finally:
        await provider.stop()

    assert snap.tokens_used == 4500
    # ceil(4500 * 100 / 20) = 22500. With the real probe value, watch
    # renders 4500 / 22500 = 20%, matching what /usage showed.
    assert snap.tokens_limit == 22500
    assert snap.limit_source is LimitSource.CLI_PROBE


@pytest.mark.asyncio
async def test_falls_back_to_inferred_when_probe_returns_none(claude_dir: Path):
    settings = ClaudeCodeSettings(claude_dir=claude_dir, plan_tier_override_tokens=0,
                                  enable_cli_probe=True)
    now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
    provider = ClaudeCodeProvider(
        settings=settings,
        clock=lambda: now,
        probe_fn=lambda: None,  # simulate parse/spawn failure
    )
    await provider.start()
    try:
        snap = await provider.snapshot()
    finally:
        await provider.stop()

    # Inferred = ceil(4500 * 1.05) = 4725 (rolling-max heuristic).
    assert snap.tokens_limit == 4725
    assert snap.limit_source is LimitSource.INFERRED


@pytest.mark.asyncio
async def test_user_override_wins_over_probe(claude_dir: Path):
    settings = ClaudeCodeSettings(claude_dir=claude_dir, enable_cli_probe=True)
    now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
    provider = ClaudeCodeProvider(
        settings=settings,
        clock=lambda: now,
        probe_fn=_fake_probe(session_pct=20),
    )
    await provider.start()
    try:
        await provider.apply_override(OverrideRequest(tokens_limit=999_000))
        snap = await provider.snapshot()
    finally:
        await provider.stop()

    assert snap.tokens_limit == 999_000
    assert snap.limit_source is LimitSource.USER


@pytest.mark.asyncio
async def test_probe_disabled_uses_inferred(claude_dir: Path):
    settings = ClaudeCodeSettings(claude_dir=claude_dir, enable_cli_probe=False)
    now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
    # probe_fn would fire if called — should be skipped entirely.
    call_count = {"n": 0}
    def counting_probe() -> ProbeResult | None:
        call_count["n"] += 1
        return _fake_probe(20)()
    provider = ClaudeCodeProvider(
        settings=settings,
        clock=lambda: now,
        probe_fn=counting_probe,
    )
    await provider.start()
    try:
        snap = await provider.snapshot()
    finally:
        await provider.stop()

    assert call_count["n"] == 0
    assert snap.limit_source is LimitSource.INFERRED


@pytest.mark.asyncio
async def test_provider_persists_turns_and_snapshot_to_store(claude_dir: Path, tmp_path: Path):
    """End-to-end: provider with a real UsageStore persists both turns
    (from warm-start scan) and a snapshot (from snapshot() call)."""
    from tokenwatch.storage import UsageStore
    store = UsageStore(tmp_path / "test.db")
    try:
        settings = ClaudeCodeSettings(claude_dir=claude_dir, enable_cli_probe=True)
        now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
        provider = ClaudeCodeProvider(
            settings=settings,
            clock=lambda: now,
            probe_fn=_fake_probe(20),
            store=store,
        )
        await provider.start()
        try:
            snap = await provider.snapshot()
        finally:
            await provider.stop()

        # Warm-start scanned the fixture (3 turns) → all in the store.
        turns = store.query_turns()
        assert len(turns) == 3
        assert all(t["provider_id"] == "claude-code" for t in turns)
        # Snapshot got persisted with probe pcts populated.
        snaps = store.query_snapshots()
        assert len(snaps) == 1
        row = snaps[0]
        assert row["limit_source"] == "cli_probe"
        assert row["session_pct"] == 20
        assert row["weekly_all_pct"] == 6
        assert row["tokens_used"] == snap.tokens_used
    finally:
        store.close()


@pytest.mark.asyncio
async def test_probe_result_is_cached(claude_dir: Path):
    """Two consecutive snapshots within the TTL should only invoke probe once."""
    settings = ClaudeCodeSettings(
        claude_dir=claude_dir, enable_cli_probe=True, cli_probe_ttl_sec=60.0,
    )
    now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
    call_count = {"n": 0}
    def counting_probe() -> ProbeResult | None:
        call_count["n"] += 1
        return _fake_probe(20)()
    provider = ClaudeCodeProvider(
        settings=settings,
        clock=lambda: now,
        probe_fn=counting_probe,
    )
    await provider.start()
    try:
        await provider.snapshot()
        await provider.snapshot()
        await provider.snapshot()
    finally:
        await provider.stop()

    assert call_count["n"] == 1
