"""Snapshot storage backend protocol + a local-filesystem implementation.

The prototype writes tarballs to a local directory; the hosted product swaps
in an S3-compatible implementation of :class:`SnapshotStorage` without
touching the snapshot service.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class SnapshotStorage(Protocol):
    """Content-addressable blob storage scoped under a key prefix."""

    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def list(self, prefix: str) -> list[str]: ...
    def delete(self, key: str) -> None: ...


class LocalDirStorage:
    """File-backed implementation rooted at ``base_path``.

    Keys are slash-separated paths; the backend stores them as nested
    directories so ``put('a/b/c', b'')`` writes ``<base>/a/b/c``.
    """

    def __init__(self, base_path: Path) -> None:
        self._base = base_path
        self._base.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        target = (self._base / key).resolve()
        if self._base.resolve() not in target.parents and target != self._base.resolve():
            raise ValueError(f"key '{key}' escapes storage root")
        return target

    def put(self, key: str, data: bytes) -> None:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def get(self, key: str) -> bytes:
        target = self._resolve(key)
        if not target.exists():
            raise FileNotFoundError(key)
        return target.read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve(key).exists()

    def list(self, prefix: str) -> list[str]:
        prefix_path = self._resolve(prefix) if prefix else self._base
        if not prefix_path.exists():
            return []
        results: list[str] = []
        for child in prefix_path.rglob("*"):
            if child.is_file():
                results.append(str(child.relative_to(self._base)))
        return sorted(results)

    def delete(self, key: str) -> None:
        target = self._resolve(key)
        if target.exists():
            target.unlink()
