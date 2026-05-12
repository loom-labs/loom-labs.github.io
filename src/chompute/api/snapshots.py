"""Snapshot service — tar a workspace's disk + memory.db, push to storage.

Restore reverses the flow and can target the same or a different node-local
workspace directory. The workspace must be stopped for snapshot/restore to
avoid mid-write corruption; the prototype enforces this at the API layer.
"""

from __future__ import annotations

import hashlib
import io
import tarfile
from pathlib import Path

from chompute.api.models import Snapshot, utcnow
from chompute.api.snapshot_storage import SnapshotStorage


class SnapshotNotFoundError(LookupError):
    """Raised when a snapshot key is missing in the backing store."""


def _snapshot_key(workspace_name: str, tag: str) -> str:
    return f"{workspace_name}/{tag}.tar.gz"


def snapshot_workspace(
    *,
    workspace_name: str,
    tag: str,
    workspace_root: Path,
    storage: SnapshotStorage,
) -> Snapshot:
    """Tar ``<root>/<name>/disk`` + ``memory.db`` and put it in ``storage``."""
    workspace_dir = workspace_root / workspace_name
    if not workspace_dir.exists():
        raise FileNotFoundError(f"workspace dir {workspace_dir} not found")

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        disk = workspace_dir / "disk"
        if disk.exists():
            # memory.db now lives inside disk/.chompute-memory.db so a single
            # tar.add captures both filesystem state and keyed memory.
            tar.add(disk, arcname="disk")
        legacy_memory_db = workspace_dir / "memory.db"
        if legacy_memory_db.exists():
            # Pre-migration snapshots still get the parent-level memory.db.
            tar.add(legacy_memory_db, arcname="memory.db")
    payload = buf.getvalue()
    key = _snapshot_key(workspace_name, tag)
    storage.put(key, payload)
    return Snapshot(
        workspace_name=workspace_name,
        tag=tag,
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        created_at=utcnow(),
    )


def restore_workspace(
    *,
    workspace_name: str,
    tag: str,
    workspace_root: Path,
    storage: SnapshotStorage,
) -> None:
    """Replace ``<root>/<name>/disk`` + ``memory.db`` with the snapshot contents."""
    key = _snapshot_key(workspace_name, tag)
    if not storage.exists(key):
        raise SnapshotNotFoundError(tag)
    payload = storage.get(key)
    workspace_dir = workspace_root / workspace_name
    workspace_dir.mkdir(parents=True, exist_ok=True)

    # Wipe the existing disk + memory.db before extracting so deleted files
    # don't ghost back into the workspace.
    disk = workspace_dir / "disk"
    if disk.exists():
        _rmtree(disk)
    memory_db = workspace_dir / "memory.db"
    if memory_db.exists():
        memory_db.unlink()

    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        # filter='data' (Python 3.12+) blocks path traversal during extract.
        tar.extractall(workspace_dir, filter="data")


def list_snapshots(*, workspace_name: str, storage: SnapshotStorage) -> list[str]:
    """Return the human tags stored for ``workspace_name``."""
    prefix = f"{workspace_name}/"
    keys = storage.list(prefix)
    return sorted(
        key[len(prefix) :].removesuffix(".tar.gz") for key in keys if key.endswith(".tar.gz")
    )


def _rmtree(path: Path) -> None:
    for child in path.iterdir():
        if child.is_dir():
            _rmtree(child)
        else:
            child.unlink()
    path.rmdir()
