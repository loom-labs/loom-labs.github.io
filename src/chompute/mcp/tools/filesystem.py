"""``filesystem.*`` — scoped read/write/list inside ``/workspace``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class FileEntry:
    name: str
    is_dir: bool
    size: int
    modified_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "is_dir": self.is_dir,
            "size": self.size,
            "modified_at": self.modified_at,
        }


class PathTraversalError(ValueError):
    """Raised when a request resolves to a path outside the workspace root."""


class FileTooLargeError(ValueError):
    """Raised when an attempted read or write exceeds :data:`MAX_FILE_BYTES`."""


class FilesystemTool:
    """Bounded filesystem rooted at ``workspace_dir``."""

    def __init__(self, workspace_dir: Path) -> None:
        self._root = workspace_dir.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, path: str) -> Path:
        # Treat all incoming paths as workspace-relative even when they begin with ``/``.
        rel = path.lstrip("/")
        absolute = (self._root / rel).resolve()
        if self._root not in absolute.parents and absolute != self._root:
            raise PathTraversalError(f"path '{path}' escapes workspace root")
        return absolute

    def read(self, path: str) -> str:
        target = self._resolve(path)
        if not target.exists():
            raise FileNotFoundError(path)
        size = target.stat().st_size
        if size > MAX_FILE_BYTES:
            raise FileTooLargeError(f"{path}: {size} bytes exceeds {MAX_FILE_BYTES}")
        return target.read_text()

    def write(self, path: str, content: str) -> None:
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise FileTooLargeError(f"{path}: content exceeds {MAX_FILE_BYTES} bytes")
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    def append(self, path: str, content: str) -> None:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        existing = target.read_text() if target.exists() else ""
        if len((existing + content).encode("utf-8")) > MAX_FILE_BYTES:
            raise FileTooLargeError(f"{path}: append would exceed {MAX_FILE_BYTES} bytes")
        with target.open("a") as f:
            f.write(content)

    def list(self, path: str = "/") -> list[FileEntry]:
        target = self._resolve(path)
        if not target.exists() or not target.is_dir():
            raise FileNotFoundError(path)
        entries: list[FileEntry] = []
        for child in sorted(target.iterdir()):
            stat = child.stat()
            entries.append(
                FileEntry(
                    name=child.name,
                    is_dir=child.is_dir(),
                    size=stat.st_size,
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                )
            )
        return entries

    def delete(self, path: str) -> None:
        target = self._resolve(path)
        if target == self._root:
            raise PathTraversalError("refusing to delete workspace root")
        if not target.exists():
            raise FileNotFoundError(path)
        if target.is_dir():
            for child in target.iterdir():
                if child.is_dir():
                    raise IsADirectoryError(f"{path} contains subdirectories; remove them first")
            for child in target.iterdir():
                child.unlink()
            target.rmdir()
        else:
            target.unlink()

    def exists(self, path: str) -> bool:
        try:
            return self._resolve(path).exists()
        except PathTraversalError:
            return False
