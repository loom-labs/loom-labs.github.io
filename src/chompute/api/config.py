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

    # Public address surfaced to clients in workspace.mcp_endpoint. Defaults to
    # ``host``/``port`` (fine for local dev with 127.0.0.1) but the hosted
    # product binds to 0.0.0.0 and needs an externally-resolvable address here.
    public_host: str | None = None
    public_port: int | None = None
    public_scheme: str = "ws"  # "wss" for production TLS deployments

    # Dev auth: any login attempt returns this token. Real auth comes later.
    dev_token: str = "dev-local-token"

    # Persistent state. ``None`` keeps the registry in memory (dev default).
    state_path: Path | None = None

    # Default region tag for the local prototype.
    default_region: str = "local"

    # Pricing surfaced via the API for the inspect/billing UX.
    idle_rate_per_hour_usd: float = 0.03
    active_rate_per_hour_usd: float = 0.08

    # In local mode the API gateway owns workspace subprocesses directly so the
    # WebSocket proxy can bridge to their stdio in-process. The hosted product
    # turns this off and routes through the node-agent reconciler.
    owns_workspaces: bool = True

    # Filesystem root used by the in-process workspace manager.
    workspaces_root: Path = Path.home() / ".chompute" / "workspaces"

    # Where the local-dir snapshot backend writes tarballs. The hosted product
    # swaps in an S3-compatible :class:`SnapshotStorage` implementation.
    snapshots_root: Path = Path.home() / ".chompute" / "snapshots"

    def public_address(self) -> tuple[str, int, str]:
        """Resolve (host, port, scheme) for client-facing workspace URLs."""
        host = self.public_host or ("127.0.0.1" if self.host in ("0.0.0.0", "::") else self.host)
        port = self.public_port if self.public_port is not None else self.port
        return host, port, self.public_scheme


def get_settings() -> ApiSettings:
    """Return a fresh settings instance."""
    return ApiSettings()
