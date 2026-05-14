from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class WindowKind(StrEnum):
    ROLLING_SESSION = "rolling_session"
    CALENDAR_MONTH = "calendar_month"
    RATE_LIMIT_MINUTE = "rate_limit_minute"


class LimitSource(StrEnum):
    LOCAL_STATE = "local_state"
    CLI_PROBE = "cli_probe"
    INFERRED = "inferred"
    USER = "user"
    UNKNOWN = "unknown"


class UsageSnapshot(BaseModel):
    provider_id: str
    display_name: str
    window_kind: WindowKind
    window_start: datetime
    window_end: datetime
    tokens_used: int
    tokens_limit: int | None
    limit_source: LimitSource
    cost_used_usd: float | None = None
    cost_limit_usd: float | None = None
    burn_rate_tokens_per_min: float = 0.0
    captured_at: datetime


class OverrideRequest(BaseModel):
    """Body for PUT /config/providers/{id}."""
    tokens_limit: int | None = Field(default=None, ge=1)
