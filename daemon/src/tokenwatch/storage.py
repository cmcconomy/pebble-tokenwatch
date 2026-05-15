"""SQLite-backed persistence for tokenwatch.

Two tables:

* `turns`     — one row per assistant turn ingested from a transcript.
                Granular event log; lets you re-aggregate at any bucket.
* `snapshots` — one row per `UsageSnapshot` produced by a provider.
                Lower granularity but pre-aggregated; convenient for
                line-charts of usage over time.

Both tables use `INTEGER` epoch milliseconds for timestamps (SQLite has
no native datetime; ms is plenty precise and trivially queryable from
DuckDB / pandas / sqlite3). The file is intentionally a single sqlite
db so external analyst tools can open it directly:

    duckdb ~/.local/share/tokenwatch/usage.db
    > select * from snapshots where captured_at_ms > ... ;

Thread safety: a single internal threading.Lock serializes all writes;
the sqlite3 connection is opened with check_same_thread=False so the
watchdog observer thread and the asyncio loop can both write.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from pathlib import Path
from typing import Iterable

from .models import UsageSnapshot
from .providers.claude_code.transcript import TurnEvent

logger = logging.getLogger(__name__)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    provider_id        TEXT    NOT NULL,
    session_id         TEXT    NOT NULL,
    timestamp_ms       INTEGER NOT NULL,
    model              TEXT    NOT NULL,
    total_tokens       INTEGER NOT NULL,
    PRIMARY KEY (provider_id, session_id, timestamp_ms)
);
CREATE INDEX IF NOT EXISTS idx_turns_provider_time
    ON turns(provider_id, timestamp_ms);

CREATE TABLE IF NOT EXISTS snapshots (
    captured_at_ms                INTEGER NOT NULL,
    provider_id                   TEXT    NOT NULL,
    window_start_ms               INTEGER NOT NULL,
    window_end_ms                 INTEGER NOT NULL,
    tokens_used                   INTEGER NOT NULL,
    tokens_limit                  INTEGER,
    limit_source                  TEXT    NOT NULL,
    burn_rate_tokens_per_min      REAL    NOT NULL,
    session_pct                   INTEGER,
    weekly_all_pct                INTEGER,
    weekly_sonnet_pct             INTEGER,
    PRIMARY KEY (provider_id, captured_at_ms)
);
CREATE INDEX IF NOT EXISTS idx_snapshots_provider_time
    ON snapshots(provider_id, captured_at_ms);
"""


def _to_ms(dt) -> int:
    """Convert a datetime to epoch milliseconds (UTC-anchored)."""
    return int(dt.timestamp() * 1000)


class UsageStore:
    def __init__(self, db_path: Path) -> None:
        self._path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(db_path), check_same_thread=False, isolation_level=None,  # autocommit
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._path

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def add_turns(self, provider_id: str, events: Iterable[TurnEvent]) -> int:
        """Insert turn events; returns the number actually persisted (dup-skipping)."""
        rows = [
            (provider_id, e.session_id, _to_ms(e.timestamp), e.model, e.total_tokens)
            for e in events
        ]
        if not rows:
            return 0
        with self._lock:
            cur = self._conn.executemany(
                """
                INSERT OR IGNORE INTO turns
                  (provider_id, session_id, timestamp_ms, model, total_tokens)
                VALUES (?, ?, ?, ?, ?)
                """,
                rows,
            )
            return cur.rowcount

    def add_snapshot(
        self,
        snapshot: UsageSnapshot,
        *,
        session_pct: int | None = None,
        weekly_all_pct: int | None = None,
        weekly_sonnet_pct: int | None = None,
    ) -> None:
        """Persist one UsageSnapshot row. Idempotent on (provider_id, captured_at_ms)."""
        row = (
            _to_ms(snapshot.captured_at),
            snapshot.provider_id,
            _to_ms(snapshot.window_start),
            _to_ms(snapshot.window_end),
            int(snapshot.tokens_used),
            int(snapshot.tokens_limit) if snapshot.tokens_limit is not None else None,
            str(snapshot.limit_source),
            float(snapshot.burn_rate_tokens_per_min),
            session_pct,
            weekly_all_pct,
            weekly_sonnet_pct,
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO snapshots
                  (captured_at_ms, provider_id, window_start_ms, window_end_ms,
                   tokens_used, tokens_limit, limit_source, burn_rate_tokens_per_min,
                   session_pct, weekly_all_pct, weekly_sonnet_pct)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )

    def query_snapshots(
        self,
        *,
        provider_id: str | None = None,
        start_ms: int | None = None,
        end_ms: int | None = None,
        limit: int = 1000,
    ) -> list[dict]:
        """Read snapshot rows. Newest first."""
        where = []
        params: list = []
        if provider_id is not None:
            where.append("provider_id = ?")
            params.append(provider_id)
        if start_ms is not None:
            where.append("captured_at_ms >= ?")
            params.append(start_ms)
        if end_ms is not None:
            where.append("captured_at_ms <= ?")
            params.append(end_ms)
        sql = "SELECT * FROM snapshots"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY captured_at_ms DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            cur = self._conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def query_turns(
        self,
        *,
        provider_id: str | None = None,
        start_ms: int | None = None,
        end_ms: int | None = None,
        limit: int = 10000,
    ) -> list[dict]:
        where = []
        params: list = []
        if provider_id is not None:
            where.append("provider_id = ?")
            params.append(provider_id)
        if start_ms is not None:
            where.append("timestamp_ms >= ?")
            params.append(start_ms)
        if end_ms is not None:
            where.append("timestamp_ms <= ?")
            params.append(end_ms)
        sql = "SELECT * FROM turns"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY timestamp_ms DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            cur = self._conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
