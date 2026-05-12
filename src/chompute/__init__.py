"""Chompute Workspaces — hosted persistent AI agent runtime on Apple Silicon."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version

try:
    __version__ = _version("chompute")
except PackageNotFoundError:  # pragma: no cover - dev fallback when not installed
    __version__ = "0.0.0+dev"
