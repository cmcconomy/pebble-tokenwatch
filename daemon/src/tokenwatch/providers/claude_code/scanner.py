"""One-shot scan of `~/.claude/projects/**/*.jsonl` for warm-start."""
from __future__ import annotations

import logging
from pathlib import Path

from .transcript import TurnEvent, parse_turn

logger = logging.getLogger(__name__)


def scan_directory(claude_dir: Path) -> list[TurnEvent]:
    """Walk `claude_dir/projects/**/*.jsonl` and return all parseable TurnEvents, time-sorted."""
    projects = claude_dir / "projects"
    if not projects.is_dir():
        return []
    events: list[TurnEvent] = []
    for path in projects.rglob("*.jsonl"):
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    evt = parse_turn(line)
                    if evt is not None:
                        events.append(evt)
        except OSError:
            logger.warning("could not read transcript %s", path, exc_info=True)
    events.sort(key=lambda e: e.timestamp)
    return events
