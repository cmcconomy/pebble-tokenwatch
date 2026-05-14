"""Limit resolution chain for ClaudeCodeProvider. v1 chain: [inferred, user]."""
from __future__ import annotations

import math
from dataclasses import dataclass

from tokenwatch.models import LimitSource


@dataclass(frozen=True)
class LimitResolution:
    tokens_limit: int | None
    source: LimitSource


_HEADROOM = 1.05


def resolve_limit(
    *,
    completed_totals: list[int],
    user_override: int | None,
    configured_minimum: int,
) -> LimitResolution:
    if user_override is not None and user_override > 0:
        return LimitResolution(tokens_limit=user_override, source=LimitSource.USER)
    observed_max = max(completed_totals) if completed_totals else 0
    floor = max(observed_max, configured_minimum)
    if floor <= 0:
        return LimitResolution(tokens_limit=None, source=LimitSource.UNKNOWN)
    return LimitResolution(
        tokens_limit=math.ceil(floor * _HEADROOM),
        source=LimitSource.INFERRED,
    )
