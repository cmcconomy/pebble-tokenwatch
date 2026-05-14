"""Provider Protocol shared by all UsageProvider implementations."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from tokenwatch.models import OverrideRequest, UsageSnapshot


@runtime_checkable
class UsageProvider(Protocol):
    provider_id: str
    display_name: str

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def snapshot(self) -> UsageSnapshot: ...
    async def apply_override(self, override: OverrideRequest) -> None: ...
