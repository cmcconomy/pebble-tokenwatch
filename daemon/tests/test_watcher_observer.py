import asyncio
import time
from pathlib import Path

import pytest

from tokenwatch.providers.claude_code.transcript import TurnEvent
from tokenwatch.providers.claude_code.watcher import TranscriptObserver


@pytest.mark.asyncio
async def test_observer_emits_events_on_append(tmp_path: Path):
    projects = tmp_path / "projects" / "x"
    projects.mkdir(parents=True)

    received: list[TurnEvent] = []

    obs = TranscriptObserver(
        claude_dir=tmp_path,
        on_events=received.extend,
    )
    obs.start()
    try:
        path = projects / "s.jsonl"
        line = '{"type":"assistant","timestamp":"2026-05-14T12:00:00Z","sessionId":"s","message":{"model":"m","usage":{"input_tokens":100,"output_tokens":50}}}\n'
        path.write_text(line)
        # Allow watchdog + debounce.
        for _ in range(50):
            if received:
                break
            await asyncio.sleep(0.05)
        assert len(received) == 1
        assert received[0].total_tokens == 150
    finally:
        obs.stop()
