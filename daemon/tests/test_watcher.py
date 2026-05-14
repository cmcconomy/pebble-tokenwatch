from pathlib import Path

from tokenwatch.providers.claude_code.watcher import TailReader


def test_tail_reader_returns_new_events_on_each_call(tmp_path: Path):
    path = tmp_path / "log.jsonl"
    line1 = '{"type":"assistant","timestamp":"2026-05-14T12:00:00Z","sessionId":"s","message":{"model":"m","usage":{"input_tokens":100,"output_tokens":50}}}\n'
    line2 = '{"type":"assistant","timestamp":"2026-05-14T12:01:00Z","sessionId":"s","message":{"model":"m","usage":{"input_tokens":10,"output_tokens":5}}}\n'

    path.write_text(line1)
    tr = TailReader()
    first = tr.read_new(path)
    assert len(first) == 1
    assert first[0].total_tokens == 150

    # No new bytes: no new events.
    assert tr.read_new(path) == []

    # Append a second line.
    with path.open("a") as fh:
        fh.write(line2)
    second = tr.read_new(path)
    assert len(second) == 1
    assert second[0].total_tokens == 15


def test_tail_reader_handles_truncation(tmp_path: Path):
    path = tmp_path / "log.jsonl"
    line = '{"type":"assistant","timestamp":"2026-05-14T12:00:00Z","sessionId":"s","message":{"model":"m","usage":{"input_tokens":100,"output_tokens":50}}}\n'
    path.write_text(line + line + line)
    tr = TailReader()
    assert len(tr.read_new(path)) == 3
    # Rewrite shorter — offset must reset.
    path.write_text(line)
    assert len(tr.read_new(path)) == 1


def test_tail_reader_ignores_partial_trailing_line(tmp_path: Path):
    path = tmp_path / "log.jsonl"
    full = '{"type":"assistant","timestamp":"2026-05-14T12:00:00Z","sessionId":"s","message":{"model":"m","usage":{"input_tokens":100,"output_tokens":50}}}\n'
    partial = '{"type":"assist'
    path.write_text(full + partial)
    tr = TailReader()
    events = tr.read_new(path)
    assert len(events) == 1
    # Complete the partial line.
    with path.open("a") as fh:
        fh.write('ant","timestamp":"2026-05-14T12:01:00Z","sessionId":"s","message":{"model":"m","usage":{"input_tokens":10,"output_tokens":5}}}\n')
    more = tr.read_new(path)
    assert len(more) == 1
