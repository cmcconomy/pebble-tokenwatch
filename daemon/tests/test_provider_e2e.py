import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tokenwatch.providers.claude_code.provider import (
    ClaudeCodeProvider,
    ClaudeCodeSettings,
)


@pytest.mark.asyncio
async def test_watchdog_event_reaches_snapshot(tmp_path: Path):
    """Modifying a transcript file while the provider runs must change snapshot."""
    proj = tmp_path / "projects" / "demo"
    proj.mkdir(parents=True)
    log = proj / "session.jsonl"
    log.write_text("")  # start empty so warm-scan sees zero events

    now = datetime(2026, 5, 14, 14, 0, tzinfo=timezone.utc)
    provider = ClaudeCodeProvider(
        settings=ClaudeCodeSettings(claude_dir=tmp_path, plan_tier_override_tokens=0, enable_cli_probe=False),
        clock=lambda: now,
    )
    await provider.start()
    try:
        before = await provider.snapshot()
        assert before.tokens_used == 0

        # Append an assistant turn whose timestamp is within `now`'s 5h window.
        line = (
            '{"type":"assistant","timestamp":"2026-05-14T13:30:00Z",'
            '"sessionId":"s","message":{"model":"m",'
            '"usage":{"input_tokens":1000,"output_tokens":500}}}\n'
        )
        with log.open("a") as fh:
            fh.write(line)

        # Wait for the watchdog → tail-reader → ingest pipeline (up to 5s).
        for _ in range(100):
            snap = await provider.snapshot()
            if snap.tokens_used > 0:
                break
            await asyncio.sleep(0.05)

        snap = await provider.snapshot()
        assert snap.tokens_used == 1500
        assert snap.window_start == datetime(2026, 5, 14, 13, 30, tzinfo=timezone.utc)
    finally:
        await provider.stop()
