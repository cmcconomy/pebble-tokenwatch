"""Tail-reader and (later) watchdog observer for transcript files."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .transcript import TurnEvent, parse_turn

logger = logging.getLogger(__name__)


@dataclass
class TailReader:
    """Reads only newly-appended complete lines from a set of files.

    Tracks per-file byte offset. On truncation (file size < last offset) the
    offset is reset to 0 and the whole file is re-read.
    """
    _offsets: dict[Path, int] = field(default_factory=dict)

    def read_new(self, path: Path) -> list[TurnEvent]:
        try:
            size = path.stat().st_size
        except OSError:
            return []
        last = self._offsets.get(path, 0)
        if size < last:
            last = 0  # truncation / rotation
        if size == last:
            return []
        try:
            with path.open("rb") as fh:
                fh.seek(last)
                chunk = fh.read(size - last)
        except OSError:
            logger.warning("tail read failed for %s", path, exc_info=True)
            return []

        # Only consume complete lines (terminated by \n). Track how many bytes we used.
        if b"\n" not in chunk:
            return []
        last_nl = chunk.rfind(b"\n")
        consumed = last_nl + 1
        text = chunk[:consumed].decode("utf-8", errors="replace")
        self._offsets[path] = last + consumed

        events: list[TurnEvent] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            evt = parse_turn(line)
            if evt is not None:
                events.append(evt)
        return events
