from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import pytest

from tokenwatch.models import LimitSource, OverrideRequest, WindowKind
from tokenwatch.providers.claude_code.provider import (
    ClaudeCodeProvider,
    ClaudeCodeSettings,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def claude_dir(tmp_path: Path) -> Iterator[Path]:
    proj = tmp_path / "projects" / "demo"
    proj.mkdir(parents=True)
    (proj / "session.jsonl").write_text(
        (FIXTURES / "multi_session.jsonl").read_text()
    )
    yield tmp_path


@pytest.mark.asyncio
async def test_snapshot_inside_active_window(claude_dir: Path):
    settings = ClaudeCodeSettings(
        claude_dir=claude_dir,
        plan_tier_override_tokens=0,
        enable_cli_probe=False,
    )
    # Last event in fixture is 2026-05-14T14:00:00Z. Window: 14:00–19:00.
    now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
    provider = ClaudeCodeProvider(settings=settings, clock=lambda: now)
    await provider.start()
    try:
        snap = await provider.snapshot()
    finally:
        await provider.stop()

    assert snap.provider_id == "claude-code"
    assert snap.window_kind is WindowKind.ROLLING_SESSION
    assert snap.window_start == datetime(2026, 5, 14, 14, 0, tzinfo=timezone.utc)
    assert snap.window_end == datetime(2026, 5, 14, 19, 0, tzinfo=timezone.utc)
    assert snap.tokens_used == 4500
    # First completed window total: 1500 + 3000 = 4500. inferred = ceil(4500*1.05) = 4725.
    assert snap.tokens_limit == 4725
    assert snap.limit_source is LimitSource.INFERRED


@pytest.mark.asyncio
async def test_snapshot_outside_active_window(claude_dir: Path):
    settings = ClaudeCodeSettings(claude_dir=claude_dir, plan_tier_override_tokens=0, enable_cli_probe=False)
    now = datetime(2026, 5, 14, 23, 0, tzinfo=timezone.utc)  # past window_end 19:00
    provider = ClaudeCodeProvider(settings=settings, clock=lambda: now)
    await provider.start()
    try:
        snap = await provider.snapshot()
    finally:
        await provider.stop()

    assert snap.tokens_used == 0
    # Inactive: window_end == window_start == now (a "next window will start on your next turn" sentinel).
    assert snap.window_start == now
    assert snap.window_end == now


@pytest.mark.asyncio
async def test_apply_override(claude_dir: Path):
    settings = ClaudeCodeSettings(claude_dir=claude_dir, plan_tier_override_tokens=0, enable_cli_probe=False)
    now = datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc)
    provider = ClaudeCodeProvider(settings=settings, clock=lambda: now)
    await provider.start()
    try:
        await provider.apply_override(OverrideRequest(tokens_limit=1_000_000))
        snap = await provider.snapshot()
    finally:
        await provider.stop()

    assert snap.tokens_limit == 1_000_000
    assert snap.limit_source is LimitSource.USER
