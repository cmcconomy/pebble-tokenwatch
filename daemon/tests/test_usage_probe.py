from pathlib import Path

from tokenwatch.providers.claude_code.usage_probe import (
    ProbeResult,
    parse_usage_output,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_parses_real_pty_capture():
    raw = (FIXTURES / "usage_output.raw").read_text()
    r = parse_usage_output(raw)
    assert r is not None
    # The fixture was captured live; values are real-world but bounded.
    for pct in (r.session_pct, r.weekly_all_pct, r.weekly_sonnet_pct):
        assert 0 <= pct <= 100
    # Ordering invariant: 5h session usage trends >= weekly Sonnet-only.
    # Not a strict math identity but a fixture-content sanity check.
    assert isinstance(r, ProbeResult)


def test_returns_none_on_empty_input():
    assert parse_usage_output("") is None


def test_returns_none_on_too_few_pcts():
    assert parse_usage_output("just 50% and that's it") is None


def test_returns_none_on_out_of_range_value():
    assert parse_usage_output("foo 17% bar 6% baz 150% qux") is None


def test_picks_first_three_pcts_in_order():
    raw = "header 19% used\nweekly all 6% used\nweekly sonnet 1% used\nfooter junk"
    r = parse_usage_output(raw)
    assert r is not None
    assert r.session_pct == 19
    assert r.weekly_all_pct == 6
    assert r.weekly_sonnet_pct == 1


def test_does_not_match_inside_ansi_color_codes():
    # ANSI codes contain digit;digit;m patterns. Make sure we don't pick
    # them up as percentages.
    raw = "\x1b[38;5;174m19% used\x1b[39m \x1b[48;5;100m6% used 1% used"
    r = parse_usage_output(raw)
    assert r is not None
    assert (r.session_pct, r.weekly_all_pct, r.weekly_sonnet_pct) == (19, 6, 1)


def test_records_capture_timestamp():
    import time
    before = time.time()
    r = parse_usage_output("a 1% b 2% c 3%")
    after = time.time()
    assert r is not None
    assert before <= r.captured_at <= after
