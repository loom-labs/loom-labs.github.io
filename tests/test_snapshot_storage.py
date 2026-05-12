"""Unit tests for the LocalDirStorage snapshot backend."""

from __future__ import annotations

from pathlib import Path

import pytest

from chompute.api.snapshot_storage import LocalDirStorage


def test_put_then_get_roundtrip(tmp_path: Path) -> None:
    storage = LocalDirStorage(tmp_path)
    storage.put("ws/demo.tar.gz", b"hello")
    assert storage.get("ws/demo.tar.gz") == b"hello"


def test_exists_reflects_presence(tmp_path: Path) -> None:
    storage = LocalDirStorage(tmp_path)
    assert storage.exists("ghost") is False
    storage.put("present", b"x")
    assert storage.exists("present") is True


def test_get_missing_raises(tmp_path: Path) -> None:
    storage = LocalDirStorage(tmp_path)
    with pytest.raises(FileNotFoundError):
        storage.get("ghost")


def test_list_with_prefix(tmp_path: Path) -> None:
    storage = LocalDirStorage(tmp_path)
    storage.put("ws-a/snap1.tar.gz", b"a")
    storage.put("ws-a/snap2.tar.gz", b"b")
    storage.put("ws-b/snap1.tar.gz", b"c")
    assert storage.list("ws-a/") == ["ws-a/snap1.tar.gz", "ws-a/snap2.tar.gz"]


def test_delete_removes_key(tmp_path: Path) -> None:
    storage = LocalDirStorage(tmp_path)
    storage.put("k", b"x")
    storage.delete("k")
    assert storage.exists("k") is False


def test_path_traversal_blocked(tmp_path: Path) -> None:
    storage = LocalDirStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.put("../escape", b"nope")
