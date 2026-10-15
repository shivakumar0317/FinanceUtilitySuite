from __future__ import annotations

import secrets

from fastapi import Header, HTTPException

from app.config import settings


def require_gateway_key(
    x_gateway_key: str | None = Header(default=None),
) -> None:
    """Require the configured gateway API key."""

    if not settings.GATEWAY_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Gateway API key is not configured.",
        )

    if not x_gateway_key or not secrets.compare_digest(
        x_gateway_key,
        settings.GATEWAY_API_KEY,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing gateway API key.",
        )
