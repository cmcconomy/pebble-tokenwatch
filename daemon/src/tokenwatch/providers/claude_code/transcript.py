"""Pure parser for `~/.claude/projects/**/*.jsonl` assistant turns."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TurnEvent:
    timestamp: datetime
    total_tokens: int
    model: str
    session_id: str


_TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)


def parse_turn(line: str) -> TurnEvent | None:
    """Parse one JSONL line into a TurnEvent, or None if it's not a usable assistant turn."""
    try:
        obj = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(obj, dict) or obj.get("type") != "assistant":
        return None
    ts_raw = obj.get("timestamp")
    if not isinstance(ts_raw, str):
        return None
    try:
        ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    msg = obj.get("message") or {}
    usage = msg.get("usage") or {}
    try:
        total = sum(int(usage.get(f) or 0) for f in _TOKEN_FIELDS)
    except (TypeError, ValueError):
        return None
    if total <= 0:
        return None
    return TurnEvent(
        timestamp=ts,
        total_tokens=total,
        model=str(msg.get("model") or "unknown"),
        session_id=str(obj.get("sessionId") or ""),
    )
