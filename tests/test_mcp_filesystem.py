"""Tests for the filesystem MCP tool."""

from __future__ import annotations

from pathlib import Path

import pytest

from chompute.mcp.tools.filesystem import (
    FilesystemTool,
    FileTooLargeError,
    PathTraversalError,
)


@pytest.fixture
def fs(tmp_path: Path) -> FilesystemTool:
    return FilesystemTool(tmp_path)


def test_write_then_read(fs: FilesystemTool) -> None:
    fs.write("notes.md", "hello")
    assert fs.read("notes.md") == "hello"


def test_write_creates_parents(fs: FilesystemTool) -> None:
    fs.write("papers/2026/agent-runtime.md", "abstract")
    assert fs.exists("papers/2026/agent-runtime.md")


def test_append(fs: FilesystemTool) -> None:
    fs.write("log.txt", "a\n")
    fs.append("log.txt", "b\n")
    assert fs.read("log.txt") == "a\nb\n"


def test_list_returns_entries(fs: FilesystemTool) -> None:
    fs.write("a.txt", "x")
    fs.write("b.txt", "yy")
    entries = fs.list("/")
    names = {e.name for e in entries}
    assert {"a.txt", "b.txt"}.issubset(names)


def test_path_traversal_blocked(fs: FilesystemTool) -> None:
    with pytest.raises(PathTraversalError):
        fs.read("../../../etc/passwd")


def test_delete_file(fs: FilesystemTool) -> None:
    fs.write("a.txt", "x")
    fs.delete("a.txt")
    assert not fs.exists("a.txt")


def test_delete_missing(fs: FilesystemTool) -> None:
    with pytest.raises(FileNotFoundError):
        fs.delete("ghost.txt")


def test_oversized_write_rejected(fs: FilesystemTool) -> None:
    huge = "x" * (4 * 1024 * 1024 + 1)
    with pytest.raises(FileTooLargeError):
        fs.write("big.bin", huge)


def test_exists_returns_false_for_outside_paths(fs: FilesystemTool) -> None:
    assert fs.exists("../../passwd") is False
