"""PTY-scrape Claude Code's interactive `/usage` slash command.

Returns the authoritative percentages Anthropic computes for the user's
subscription rate-limit windows — same numbers `claude /usage` shows in
the TUI. Zero tokens consumed (the /usage slash command does not trigger
LLM inference).

Tradeoffs:
- Requires `claude` on PATH.
- ~7 seconds wall-clock per probe (spawn + render + scrape + exit).
- Brittle to TUI layout changes — Anthropic hasn't committed to keeping
  the rendered output stable across Claude Code versions. parse_usage_output
  returns None on any unexpected shape so we can degrade to inferred.
- Synchronous / blocking. Callers in async contexts must invoke via
  `asyncio.to_thread(probe_usage)`.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProbeResult:
    """All three percentages shown by `/usage`. Each is 0-100 inclusive."""
    session_pct: int          # "Current session" (5h rolling window)
    weekly_all_pct: int       # "Current week (all models)"
    weekly_sonnet_pct: int    # "Current week (Sonnet only)"
    captured_at: float        # unix epoch seconds


def parse_usage_output(raw: str) -> ProbeResult | None:
    """Extract the three percentages from raw PTY output of `claude /usage`.

    The rendered TUI places each "N% used" string at a precise terminal
    column via ANSI cursor codes; a simple regex over the raw stream still
    works because the literal "N%" tokens appear in chronological order
    (session, weekly-all, weekly-sonnet) with no other "N%" decorations
    in between.

    Returns None if fewer than 3 distinct percentages are found, or any
    fail bounds checks.
    """
    # The pattern that matters: "<digits>%" immediately followed by either
    # an ANSI escape, or whitespace+used, or end-of-context. Restrict to
    # 1-3 digit values to avoid spurious matches from color codes (which
    # have shapes like "38;5;174m" — not directly matched here since '%'
    # isn't in those).
    candidates = re.findall(r"(?<!\d)(\d{1,3})%(?!\d)", raw)
    if len(candidates) < 3:
        return None
    try:
        s, w_all, w_son = (int(candidates[0]), int(candidates[1]), int(candidates[2]))
    except ValueError:
        return None
    for v in (s, w_all, w_son):
        if v < 0 or v > 100:
            return None
    return ProbeResult(
        session_pct=s,
        weekly_all_pct=w_all,
        weekly_sonnet_pct=w_son,
        captured_at=time.time(),
    )


def probe_usage(
    *,
    claude_bin: str = "claude",
    boot_wait_s: float = 3.0,
    render_wait_s: float = 3.0,
    overall_timeout_s: float = 20.0,
) -> ProbeResult | None:
    """Spawn `claude_bin`, send /usage, scrape rendered percentages.

    Returns None on any failure (claude not on PATH, parse error, timeout).
    Caller should fall back to inferred limit on None.
    """
    try:
        import pexpect  # imported lazily so unit tests of parse_usage_output don't need it
    except ImportError:
        logger.warning("pexpect not available; cli_probe disabled")
        return None

    child = None
    try:
        child = pexpect.spawn(
            claude_bin,
            encoding="utf-8",
            timeout=overall_timeout_s,
            dimensions=(40, 100),
            echo=False,
        )
        # Wait for the initial Ink-rendered prompt to draw fully.
        time.sleep(boot_wait_s)
        child.send("/usage")
        time.sleep(0.4)
        child.send("\r")
        time.sleep(render_wait_s)

        raw = ""
        try:
            while True:
                raw += child.read_nonblocking(size=8192, timeout=0.5)
        except (pexpect.TIMEOUT, pexpect.EOF):
            pass

        # Polite exit (Esc dismisses /usage, /exit quits claude).
        try:
            child.send(chr(27))
            time.sleep(0.2)
            child.send(chr(27))
            time.sleep(0.2)
            child.send("/exit\r")
            time.sleep(0.3)
        except Exception:
            pass
        return parse_usage_output(raw)

    except Exception:
        logger.exception("claude /usage probe failed")
        return None
    finally:
        if child is not None:
            try:
                child.terminate(force=True)
            except Exception:
                pass
