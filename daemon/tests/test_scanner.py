from pathlib import Path

from tokenwatch.providers.claude_code.scanner import scan_directory

FIXTURES = Path(__file__).parent / "fixtures"


def test_scan_directory_loads_all_jsonl_events(tmp_path: Path):
    proj = tmp_path / "projects" / "-Users-me-repo"
    proj.mkdir(parents=True)
    (proj / "session.jsonl").write_text(
        (FIXTURES / "multi_session.jsonl").read_text()
    )

    events = scan_directory(tmp_path)

    assert len(events) == 3
    assert events[0].total_tokens == 1500
    assert events[-1].total_tokens == 4500
    # Events are returned sorted by timestamp.
    assert all(events[i].timestamp <= events[i + 1].timestamp for i in range(len(events) - 1))


def test_scan_directory_skips_non_jsonl(tmp_path: Path):
    proj = tmp_path / "projects" / "x"
    proj.mkdir(parents=True)
    (proj / "note.txt").write_text("ignore me")
    (proj / "session.jsonl").write_text(
        (FIXTURES / "multi_session.jsonl").read_text()
    )
    events = scan_directory(tmp_path)
    assert len(events) == 3


def test_scan_directory_missing_returns_empty(tmp_path: Path):
    assert scan_directory(tmp_path / "does-not-exist") == []
