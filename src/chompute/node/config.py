"""Node-agent configuration."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class NodeSettings(BaseSettings):
    """Runtime configuration for ``chompute-node``.

    Override any value via ``CHOMPUTE_NODE_<NAME>`` environment variables.
    """

    model_config = SettingsConfigDict(
        env_prefix="CHOMPUTE_NODE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    id: str = "mm-local-01"
    region: str = "local"
    chip: str = "apple-silicon"

    api_url: str = "http://127.0.0.1:8000"
    api_token: str = "dev-local-token"

    workspaces_root: Path = Path.home() / ".chompute" / "workspaces"
    heartbeat_interval_seconds: float = 5.0
    reconcile_interval_seconds: float = 2.0


def get_settings() -> NodeSettings:
    return NodeSettings()
