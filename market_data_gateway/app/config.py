from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Market Data Gateway configuration."""

    ANGELONE_API_KEY = os.getenv("ANGELONE_API_KEY", "")
    ANGELONE_CLIENT_CODE = os.getenv("ANGELONE_CLIENT_CODE", "")
    ANGELONE_PASSWORD = os.getenv("ANGELONE_PASSWORD", "")
    ANGELONE_TOTP_SECRET = os.getenv("ANGELONE_TOTP_SECRET", "")

    GATEWAY_API_KEY = os.getenv("GATEWAY_API_KEY", "")

    HOST = os.getenv("GATEWAY_HOST", "0.0.0.0")
    PORT = int(os.getenv("GATEWAY_PORT", "8000"))


settings = Settings()