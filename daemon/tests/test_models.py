from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from tokenwatch.models import LimitSource, OverrideRequest, UsageSnapshot, WindowKind


def _snap(**overrides):
    base = dict(
        provider_id="claude-code",
        display_name="Claude Code",
        window_kind=WindowKind.ROLLING_SESSION,
        window_start=datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc),
        window_end=datetime(2026, 5, 14, 17, 0, tzinfo=timezone.utc),
        tokens_used=120_000,
        tokens_limit=200_000,
        limit_source=LimitSource.INFERRED,
        cost_used_usd=None,
        cost_limit_usd=None,
        burn_rate_tokens_per_min=480.0,
        captured_at=datetime(2026, 5, 14, 14, 30, tzinfo=timezone.utc),
    )
    base.update(overrides)
    return UsageSnapshot(**base)


def test_snapshot_round_trips_to_json():
    snap = _snap()
    blob = snap.model_dump(mode="json")
    assert blob["limit_source"] == "inferred"
    assert blob["window_kind"] == "rolling_session"
    assert blob["tokens_used"] == 120_000
    again = UsageSnapshot.model_validate(blob)
    assert again == snap


def test_snapshot_allows_unknown_limit():
    snap = _snap(tokens_limit=None, limit_source=LimitSource.UNKNOWN)
    assert snap.tokens_limit is None
    assert snap.limit_source is LimitSource.UNKNOWN


def test_override_request_accepts_positive_limit():
    assert OverrideRequest(tokens_limit=500_000).tokens_limit == 500_000


def test_override_request_accepts_none_limit():
    assert OverrideRequest(tokens_limit=None).tokens_limit is None


def test_override_request_rejects_zero():
    with pytest.raises(ValidationError):
        OverrideRequest(tokens_limit=0)


def test_override_request_rejects_negative():
    with pytest.raises(ValidationError):
        OverrideRequest(tokens_limit=-1)
