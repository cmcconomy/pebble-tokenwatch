from tokenwatch.models import LimitSource
from tokenwatch.providers.claude_code.limits import (
    LimitResolution,
    resolve_limit,
)


def test_user_override_wins():
    res = resolve_limit(
        completed_totals=[100_000, 200_000],
        user_override=500_000,
        configured_minimum=0,
    )
    assert res == LimitResolution(tokens_limit=500_000, source=LimitSource.USER)


def test_inferred_uses_rolling_max_plus_5pct():
    res = resolve_limit(
        completed_totals=[100_000, 200_000, 150_000],
        user_override=None,
        configured_minimum=0,
    )
    # 200_000 * 1.05 = 210_000
    assert res.source is LimitSource.INFERRED
    assert res.tokens_limit == 210_000


def test_inferred_respects_configured_minimum():
    res = resolve_limit(
        completed_totals=[50_000],
        user_override=None,
        configured_minimum=200_000,
    )
    # max(50_000, 200_000) * 1.05 = 210_000
    assert res.tokens_limit == 210_000
    assert res.source is LimitSource.INFERRED


def test_no_history_no_minimum_returns_unknown():
    res = resolve_limit(
        completed_totals=[],
        user_override=None,
        configured_minimum=0,
    )
    assert res == LimitResolution(tokens_limit=None, source=LimitSource.UNKNOWN)


def test_no_history_with_minimum_uses_minimum():
    res = resolve_limit(
        completed_totals=[],
        user_override=None,
        configured_minimum=100_000,
    )
    assert res.tokens_limit == 105_000
    assert res.source is LimitSource.INFERRED
