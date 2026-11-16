
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from jose import jwt

from backend.config import get_settings


# Compatibility exports for existing tests and integrations.
# Runtime token operations use get_settings() directly.
_settings = get_settings()
SECRET_KEY = _settings.jwt_secret_key
ALGORITHM = _settings.jwt_algorithm


def create_access_token(data: dict) -> str:
    """Create a JWT using the application's configured security settings."""

    settings = get_settings()

    payload = data.copy()
    payload["exp"] = datetime.now(UTC) + timedelta(
        minutes=settings.access_token_expire_minutes
    )

    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )