from datetime import datetime, timezone
from pathlib import Path

import pytest

from tokenwatch.providers.claude_code.transcript import TurnEvent, parse_turn

FIXTURES = Path(__file__).parent / "fixtures"


def _lines(path: Path) -> list[str]:
    return path.read_text().splitlines()


def test_parses_assistant_turn_with_all_token_fields():
    line = _lines(FIXTURES / "assistant_turn.jsonl")[0]
    evt = parse_turn(line)
    assert isinstance(evt, TurnEvent)
    assert evt.timestamp == datetime(2026, 5, 14, 16, 12, 24, 82_000, tzinfo=timezone.utc)
    assert evt.total_tokens == 6 + 71 + 10995 + 15177
    assert evt.model == "claude-opus-4-7"
    assert evt.session_id == "sess-A"


def test_ignores_non_assistant_rows():
    line = _lines(FIXTURES / "assistant_turn.jsonl")[1]  # user row
    assert parse_turn(line) is None


def test_ignores_zero_token_assistant_rows():
    line = _lines(FIXTURES / "assistant_turn.jsonl")[2]
    assert parse_turn(line) is None


def test_handles_missing_cache_fields():
    line = _lines(FIXTURES / "assistant_turn.jsonl")[3]
    evt = parse_turn(line)
    assert evt is not None
    assert evt.total_tokens == 150
    assert evt.model == "claude-sonnet-4-6"


@pytest.mark.parametrize("idx", [0, 1, 2, 3])
def test_malformed_returns_none(idx: int):
    line = _lines(FIXTURES / "malformed.jsonl")[idx]
    assert parse_turn(line) is None
