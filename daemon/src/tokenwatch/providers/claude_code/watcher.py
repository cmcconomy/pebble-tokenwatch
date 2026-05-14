"""Tail-reader and watchdog observer for transcript files."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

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


class _Handler(FileSystemEventHandler):
    def __init__(self, projects_dir: Path, reader: TailReader, callback: Callable[[list[TurnEvent]], None]):
        self._projects_dir = projects_dir
        self._reader = reader
        self._callback = callback

    def _maybe_emit(self, path_str: str) -> None:
        path = Path(path_str)
        if path.suffix != ".jsonl":
            return
        try:
            path.relative_to(self._projects_dir)
        except ValueError:
            return
        events = self._reader.read_new(path)
        if events:
            self._callback(events)

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._maybe_emit(event.src_path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._maybe_emit(event.src_path)


class TranscriptObserver:
    """Watches `<claude_dir>/projects/` recursively; calls back with new TurnEvents."""

    def __init__(self, claude_dir: Path, on_events: Callable[[list[TurnEvent]], None]):
        self._projects = claude_dir / "projects"
        self._projects.mkdir(parents=True, exist_ok=True)
        self._reader = TailReader()
        self._callback = on_events
        self._observer: Observer | None = None

    def start(self) -> None:
        if self._observer is not None:
            return
        handler = _Handler(self._projects, self._reader, self._callback)
        observer = Observer()
        observer.schedule(handler, str(self._projects), recursive=True)
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        if self._observer is None:
            return
        self._observer.stop()
        self._observer.join(timeout=2.0)
        self._observer = None
