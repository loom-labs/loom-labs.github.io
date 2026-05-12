"""User-side CLI configuration persisted at ``~/.chompute/config.toml``."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

import tomli_w

DEFAULT_API_URL = "http://127.0.0.1:8000"
# Resolved lazily so tests can monkey-patch ``HOME`` or ``DEFAULT_CONFIG_PATH``.
DEFAULT_CONFIG_PATH = Path.home() / ".chompute" / "config.toml"


@dataclass(frozen=True)
class CliConfig:
    api_url: str = DEFAULT_API_URL
    token: str | None = None

    @property
    def is_authenticated(self) -> bool:
        return self.token is not None


def _resolve_path(path: Path | None) -> Path:
    # Looked up from the module attribute on every call so monkey-patching works.
    from chompute.cli import config as _self

    return path if path is not None else _self.DEFAULT_CONFIG_PATH


def load(path: Path | None = None) -> CliConfig:
    """Read config from disk; return defaults if the file is missing or corrupt.

    Corrupt TOML returns a fresh ``CliConfig()`` rather than crashing so the
    CLI stays usable — re-running ``chompute auth login`` will overwrite.
    """
    target = _resolve_path(path)
    if not target.exists():
        return CliConfig()
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return CliConfig()
    auth = data.get("auth", {}) if isinstance(data, dict) else {}
    return CliConfig(
        api_url=auth.get("api_url", DEFAULT_API_URL),
        token=auth.get("token"),
    )


def save(config: CliConfig, path: Path | None = None) -> None:
    """Persist config to disk, creating the parent directory if needed."""
    target = _resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, dict[str, str]] = {
        "auth": {"api_url": config.api_url},
    }
    if config.token is not None:
        payload["auth"]["token"] = config.token
    target.write_text(tomli_w.dumps(payload), encoding="utf-8")


def clear(path: Path | None = None) -> None:
    """Remove the stored token, keeping the API URL intact."""
    target = _resolve_path(path)
    current = load(target)
    save(CliConfig(api_url=current.api_url, token=None), target)
