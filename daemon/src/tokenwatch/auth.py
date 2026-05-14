"""Bearer-token dependency for FastAPI."""
from __future__ import annotations

import hmac

from fastapi import HTTPException, Request, status


async def require_bearer(request: Request, *, expected_token: str) -> None:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    provided = auth.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(provided.encode(), expected_token.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
