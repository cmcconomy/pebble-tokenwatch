from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from tokenwatch.config import (
    ClaudeCodeProviderConfig,
    Config,
    ProvidersConfig,
    ServerConfig,
    StorageConfig,
)
from tokenwatch.server import build_app


def _config_for(claude_dir: Path, token: str = "test-token") -> Config:
    return Config(
        server=ServerConfig(bind="127.0.0.1", port=0, bearer_token=token),
        providers=ProvidersConfig(
            claude_code=ClaudeCodeProviderConfig(
                enabled=True,
                claude_dir=claude_dir,
                plan_tier_override_tokens=0,
                enable_cli_probe=False,
            )
        ),
        storage=StorageConfig(enabled=False),
    )


@pytest.mark.asyncio
async def test_health_does_not_require_auth(claude_dir_with_fixture: Path):
    app = build_app(_config_for(claude_dir_with_fixture))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            r = await c.get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_usage_requires_auth(claude_dir_with_fixture: Path):
    app = build_app(_config_for(claude_dir_with_fixture))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            r = await c.get("/usage")
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_usage_returns_snapshots(claude_dir_with_fixture: Path):
    app = build_app(_config_for(claude_dir_with_fixture, token="t"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            r = await c.get("/usage", headers={"Authorization": "Bearer t"})
        assert r.status_code == 200
        body = r.json()
        assert isinstance(body, list)
        assert body[0]["provider_id"] == "claude-code"
        assert "tokens_used" in body[0]
        assert "window_end" in body[0]


@pytest.mark.asyncio
async def test_usage_by_provider(claude_dir_with_fixture: Path):
    app = build_app(_config_for(claude_dir_with_fixture, token="t"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            r = await c.get("/usage/claude-code", headers={"Authorization": "Bearer t"})
        assert r.status_code == 200
        assert r.json()["provider_id"] == "claude-code"


@pytest.mark.asyncio
async def test_usage_by_unknown_provider_404(claude_dir_with_fixture: Path):
    app = build_app(_config_for(claude_dir_with_fixture, token="t"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            r = await c.get("/usage/openai", headers={"Authorization": "Bearer t"})
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_put_override_unknown_provider_404(claude_dir_with_fixture: Path):
    app = build_app(_config_for(claude_dir_with_fixture, token="t"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            r = await c.put(
                "/config/providers/openai",
                headers={"Authorization": "Bearer t"},
                json={"tokens_limit": 100_000},
            )
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_put_override(claude_dir_with_fixture: Path):
    app = build_app(_config_for(claude_dir_with_fixture, token="t"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async with app.router.lifespan_context(app):
            r = await c.put(
                "/config/providers/claude-code",
                headers={"Authorization": "Bearer t"},
                json={"tokens_limit": 999_999},
            )
            assert r.status_code == 200
            r2 = await c.get("/usage/claude-code", headers={"Authorization": "Bearer t"})
            body = r2.json()
            assert body["tokens_limit"] == 999_999
            assert body["limit_source"] == "user"
