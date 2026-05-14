import pytest
from fastapi import Depends, FastAPI, Request
from httpx import ASGITransport, AsyncClient

from tokenwatch.auth import require_bearer


def _build_app(token: str) -> FastAPI:
    app = FastAPI()

    async def auth_dep(request: Request) -> None:
        await require_bearer(request, expected_token=token)

    @app.get("/protected")
    async def protected(_: None = Depends(auth_dep)) -> dict[str, bool]:
        return {"ok": True}

    return app


@pytest.mark.asyncio
async def test_missing_header_rejected():
    app = _build_app("secret")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/protected")
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_wrong_token_rejected():
    app = _build_app("secret")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/protected", headers={"Authorization": "Bearer nope"})
        assert r.status_code == 401


@pytest.mark.asyncio
async def test_correct_token_accepted():
    app = _build_app("secret")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/protected", headers={"Authorization": "Bearer secret"})
        assert r.status_code == 200
        assert r.json() == {"ok": True}
