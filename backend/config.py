from __future__ import annotations

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = "Finance Utility Suite"
    app_version: str = "1.8.1"
    environment: str = "development"
    debug: bool = True
    upload_dir: str = Field(default="uploads", alias="UPLOAD_DIR")

    database_url: str = Field(
        default="sqlite:///./finance_utility_suite.db",
        alias="DATABASE_URL",
    )
    jwt_secret_key: str = Field(
        default="change-this-secret-in-production",
        alias="JWT_SECRET_KEY",
    )
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(
        default=60,
        alias="ACCESS_TOKEN_EXPIRE_MINUTES",
    )
    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:5174",
        alias="CORS_ORIGINS",
    )

    market_data_gateway_url: str = Field(
        default="http://127.0.0.1:8001",
        alias="MARKET_DATA_GATEWAY_URL",
    )
    market_data_gateway_key: str = Field(
        default="",
        alias="MARKET_DATA_GATEWAY_KEY",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.environment.lower() == "production":
            secret = self.jwt_secret_key.strip()

            if (
                len(secret) < 32
                or secret.lower() in {
                    "change-this-secret-in-production",
                    "replace-with-a-strong-random-secret",
                    "change_me_in_production",
                }
                or "replace-with" in secret.lower()
            ):
                raise ValueError(
                    "Production requires a strong JWT_SECRET_KEY "
                    "of at least 32 characters."
                )

            if not self.market_data_gateway_key.strip():
                raise ValueError(
                    "Production requires MARKET_DATA_GATEWAY_KEY."
                )

        return self

@lru_cache
def get_settings() -> Settings:
    return Settings()
