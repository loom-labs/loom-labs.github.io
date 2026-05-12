"""Chompute Workspaces — hosted persistent AI agent runtime on Apple Silicon."""

from importlib import metadata as _metadata

__all__ = ["__version__"]

try:
    __version__ = _metadata.version("chompute")
except _metadata.PackageNotFoundError:  # pragma: no cover - dev fallback when not installed
    __version__ = "0.0.0+dev"
