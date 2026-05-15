from datetime import datetime, timezone
from pathlib import Path

from tokenwatch.models import LimitSource, UsageSnapshot, WindowKind
from tokenwatch.providers.claude_code.transcript import TurnEvent
from tokenwatch.storage import UsageStore


def _snap(captured: datetime, used: int = 1000, limit: int | None = 10000) -> UsageSnapshot:
    return UsageSnapshot(
        provider_id="claude-code",
        display_name="Claude Code",
        window_kind=WindowKind.ROLLING_SESSION,
        window_start=datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc),
        window_end=datetime(2026, 5, 14, 17, 0, tzinfo=timezone.utc),
        tokens_used=used,
        tokens_limit=limit,
        limit_source=LimitSource.CLI_PROBE,
        burn_rate_tokens_per_min=120.0,
        captured_at=captured,
    )


def test_creates_db_file_and_tables(tmp_path: Path):
    db = tmp_path / "usage.db"
    store = UsageStore(db)
    assert db.exists()
    # Schema accepts queries even when empty.
    assert store.query_snapshots() == []
    assert store.query_turns() == []
    store.close()


def test_add_and_query_turns(tmp_path: Path):
    store = UsageStore(tmp_path / "usage.db")
    events = [
        TurnEvent(datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc), 100, "m", "s1"),
        TurnEvent(datetime(2026, 5, 14, 12, 5, tzinfo=timezone.utc), 200, "m", "s1"),
    ]
    n = store.add_turns("claude-code", events)
    assert n == 2
    rows = store.query_turns()
    assert len(rows) == 2
    assert rows[0]["total_tokens"] in (100, 200)
    assert rows[0]["provider_id"] == "claude-code"
    store.close()


def test_add_turns_is_idempotent(tmp_path: Path):
    store = UsageStore(tmp_path / "usage.db")
    e = TurnEvent(datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc), 100, "m", "s1")
    assert store.add_turns("claude-code", [e]) == 1
    assert store.add_turns("claude-code", [e]) == 0  # dup-skipped
    assert len(store.query_turns()) == 1
    store.close()


def test_add_and_query_snapshot_with_probe_pcts(tmp_path: Path):
    store = UsageStore(tmp_path / "usage.db")
    snap = _snap(datetime(2026, 5, 14, 13, 0, tzinfo=timezone.utc))
    store.add_snapshot(snap, session_pct=25, weekly_all_pct=6, weekly_sonnet_pct=1)
    rows = store.query_snapshots()
    assert len(rows) == 1
    row = rows[0]
    assert row["tokens_used"] == 1000
    assert row["tokens_limit"] == 10000
    assert row["limit_source"] == "cli_probe"
    assert row["session_pct"] == 25
    assert row["weekly_all_pct"] == 6
    assert row["weekly_sonnet_pct"] == 1
    store.close()


def test_snapshot_pct_columns_nullable(tmp_path: Path):
    store = UsageStore(tmp_path / "usage.db")
    snap = _snap(datetime(2026, 5, 14, 13, 0, tzinfo=timezone.utc))
    store.add_snapshot(snap)  # no probe pcts
    row = store.query_snapshots()[0]
    assert row["session_pct"] is None
    assert row["weekly_all_pct"] is None
    assert row["weekly_sonnet_pct"] is None
    store.close()


def test_snapshot_unknown_limit_persists_as_null(tmp_path: Path):
    store = UsageStore(tmp_path / "usage.db")
    snap = _snap(datetime(2026, 5, 14, 13, 0, tzinfo=timezone.utc), limit=None)
    store.add_snapshot(snap)
    assert store.query_snapshots()[0]["tokens_limit"] is None
    store.close()


def test_query_snapshots_filters_by_time_range(tmp_path: Path):
    store = UsageStore(tmp_path / "usage.db")
    t0 = datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 5, 14, 13, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 5, 14, 14, 0, tzinfo=timezone.utc)
    for t in (t0, t1, t2):
        store.add_snapshot(_snap(t))
    start_ms = int(t1.timestamp() * 1000)
    rows = store.query_snapshots(start_ms=start_ms)
    assert len(rows) == 2
    store.close()


def test_query_snapshots_filters_by_provider(tmp_path: Path):
    store = UsageStore(tmp_path / "usage.db")
    t = datetime(2026, 5, 14, 13, 0, tzinfo=timezone.utc)
    s1 = _snap(t)
    s2 = _snap(t).model_copy(update={"provider_id": "anthropic-api"})
    store.add_snapshot(s1)
    store.add_snapshot(s2)
    rows = store.query_snapshots(provider_id="anthropic-api")
    assert len(rows) == 1
    assert rows[0]["provider_id"] == "anthropic-api"
    store.close()


def test_snapshot_replace_on_duplicate_timestamp(tmp_path: Path):
    """If the same (provider, captured_at_ms) is written twice, the second wins.
    Idempotent under retry / restart scenarios."""
    store = UsageStore(tmp_path / "usage.db")
    t = datetime(2026, 5, 14, 13, 0, tzinfo=timezone.utc)
    store.add_snapshot(_snap(t, used=1000))
    store.add_snapshot(_snap(t, used=2000))
    rows = store.query_snapshots()
    assert len(rows) == 1
    assert rows[0]["tokens_used"] == 2000
    store.close()
