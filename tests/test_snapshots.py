"""Unit tests for snapshot/restore service against a real workspace dir."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from chompute.api.snapshot_storage import LocalDirStorage
from chompute.api.snapshots import (
    SnapshotNotFoundError,
    list_snapshots,
    restore_workspace,
    snapshot_workspace,
)


def _make_workspace(workspace_root: Path, name: str) -> Path:
    workspace_dir = workspace_root / name
    disk = workspace_dir / "disk"
    disk.mkdir(parents=True, exist_ok=True)
    (disk / "notes.md").write_text("hello world")
    (disk / "papers").mkdir()
    (disk / "papers" / "a.pdf").write_bytes(b"pdf-bytes")

    memory_db = workspace_dir / "memory.db"
    conn = sqlite3.connect(memory_db)
    conn.executescript("CREATE TABLE kv(k TEXT, v TEXT); INSERT INTO kv VALUES ('seed', '42');")
    conn.close()
    return workspace_dir


def test_snapshot_then_list(tmp_path: Path) -> None:
    workspace_root = tmp_path / "workspaces"
    _make_workspace(workspace_root, "demo")
    storage = LocalDirStorage(tmp_path / "snapshots")

    snap = snapshot_workspace(
        workspace_name="demo", tag="v1", workspace_root=workspace_root, storage=storage
    )
    assert snap.tag == "v1"
    assert snap.size_bytes > 0
    assert len(snap.sha256) == 64

    assert list_snapshots(workspace_name="demo", storage=storage) == ["v1"]


def test_restore_round_trip(tmp_path: Path) -> None:
    workspace_root = tmp_path / "workspaces"
    workspace_dir = _make_workspace(workspace_root, "demo")
    storage = LocalDirStorage(tmp_path / "snapshots")

    snapshot_workspace(
        workspace_name="demo", tag="v1", workspace_root=workspace_root, storage=storage
    )

    # Mutate workspace state then restore it.
    (workspace_dir / "disk" / "notes.md").write_text("CHANGED")
    (workspace_dir / "disk" / "papers" / "a.pdf").unlink()
    (workspace_dir / "disk" / "new-file.txt").write_text("new")

    restore_workspace(
        workspace_name="demo", tag="v1", workspace_root=workspace_root, storage=storage
    )

    assert (workspace_dir / "disk" / "notes.md").read_text() == "hello world"
    assert (workspace_dir / "disk" / "papers" / "a.pdf").read_bytes() == b"pdf-bytes"
    # Files that didn't exist at snapshot time are removed on restore.
    assert not (workspace_dir / "disk" / "new-file.txt").exists()


def test_restore_unknown_tag_raises(tmp_path: Path) -> None:
    workspace_root = tmp_path / "workspaces"
    _make_workspace(workspace_root, "demo")
    storage = LocalDirStorage(tmp_path / "snapshots")
    with pytest.raises(SnapshotNotFoundError):
        restore_workspace(
            workspace_name="demo",
            tag="ghost",
            workspace_root=workspace_root,
            storage=storage,
        )


def test_list_only_returns_this_workspace(tmp_path: Path) -> None:
    workspace_root = tmp_path / "workspaces"
    _make_workspace(workspace_root, "alpha")
    _make_workspace(workspace_root, "beta")
    storage = LocalDirStorage(tmp_path / "snapshots")
    for ws_name, tag in [("alpha", "t1"), ("alpha", "t2"), ("beta", "t1")]:
        snapshot_workspace(
            workspace_name=ws_name, tag=tag, workspace_root=workspace_root, storage=storage
        )
    assert list_snapshots(workspace_name="alpha", storage=storage) == ["t1", "t2"]
    assert list_snapshots(workspace_name="beta", storage=storage) == ["t1"]
