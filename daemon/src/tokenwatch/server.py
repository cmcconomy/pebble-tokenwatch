"""FastAPI app factory."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, status

from tokenwatch.auth import require_bearer
from tokenwatch.config import Config
from tokenwatch.models import OverrideRequest, UsageSnapshot
from tokenwatch.registry import ProviderRegistry

logger = logging.getLogger(__name__)


def build_app(config: Config) -> FastAPI:
    registry = ProviderRegistry(config)
    registry.build()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await registry.start_all()
        try:
            yield
        finally:
            await registry.stop_all()

    app = FastAPI(title="tokenwatch", lifespan=lifespan)

    async def auth(request: Request) -> None:
        await require_bearer(request, expected_token=config.server.bearer_token)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/usage", response_model=list[UsageSnapshot], dependencies=[Depends(auth)])
    async def list_usage() -> list[UsageSnapshot]:
        return [await p.snapshot() for p in registry.all()]

    @app.get("/usage/{provider_id}", response_model=UsageSnapshot, dependencies=[Depends(auth)])
    async def get_usage(provider_id: str) -> UsageSnapshot:
        p = registry.get(provider_id)
        if p is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown provider")
        return await p.snapshot()

    @app.put("/config/providers/{provider_id}", dependencies=[Depends(auth)])
    async def put_override(provider_id: str, body: OverrideRequest) -> dict[str, str]:
        p = registry.get(provider_id)
        if p is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown provider")
        await p.apply_override(body)
        return {"status": "ok"}

    return app
