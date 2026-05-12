"""API gateway configuration loaded from environment."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class ApiSettings(BaseSettings):
    """Runtime configuration for the API gateway.

    Override any value via ``CHOMPUTE_API_<NAME>`` environment variables.
    """

    model_config = SettingsConfigDict(
        env_prefix="CHOMPUTE_API_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "info"

    # Dev auth: any login attempt returns this token. Real auth comes later.
    dev_token: str = "dev-local-token"

    # Persistent state. ``None`` keeps the registry in memory (dev default).
    state_path: Path | None = None

    # Default region tag for the local prototype.
    default_region: str = "local"

    # Pricing surfaced via the API for the inspect/billing UX.
    idle_rate_per_hour_usd: float = 0.03
    active_rate_per_hour_usd: float = 0.08


def get_settings() -> ApiSettings:
    """Return a fresh settings instance."""
    return ApiSettings()
