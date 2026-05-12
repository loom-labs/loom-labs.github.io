"""Chompute Workspaces — hosted persistent AI agent runtime on Apple Silicon."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("chompute")
except PackageNotFoundError:  # pragma: no cover - editable install before metadata is built
    __version__ = "0.0.0+unknown"
