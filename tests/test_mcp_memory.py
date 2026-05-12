"""Tests for the memory MCP tool."""

from __future__ import annotations

from pathlib import Path

import pytest

from chompute.mcp.tools.memory import MemoryTool


@pytest.fixture
def memory(tmp_path: Path) -> MemoryTool:
    return MemoryTool(tmp_path / "memory.db")


def test_set_then_get(memory: MemoryTool) -> None:
    memory.set("paper-1", "Title: Agent Runtimes")
    assert memory.get("paper-1") == "Title: Agent Runtimes"


def test_get_missing_returns_none(memory: MemoryTool) -> None:
    assert memory.get("nope") is None


def test_set_upserts(memory: MemoryTool) -> None:
    memory.set("k", "v1")
    memory.set("k", "v2")
    assert memory.get("k") == "v2"


def test_delete(memory: MemoryTool) -> None:
    memory.set("k", "v")
    memory.delete("k")
    assert memory.get("k") is None


def test_delete_missing_is_silent(memory: MemoryTool) -> None:
    memory.delete("nope")  # should not raise


def test_keys_returns_sorted(memory: MemoryTool) -> None:
    memory.set("b", "...")
    memory.set("a", "...")
    memory.set("c", "...")
    assert memory.keys() == ["a", "b", "c"]


def test_keys_with_prefix(memory: MemoryTool) -> None:
    memory.set("paper:1", "x")
    memory.set("paper:2", "y")
    memory.set("note:1", "z")
    assert memory.keys("paper:") == ["paper:1", "paper:2"]


def test_search_fts_finds_value_match(memory: MemoryTool) -> None:
    memory.set("a", "agent runtimes are interesting")
    memory.set("b", "language models think")
    memory.set("c", "browsers are agents too")
    hits = memory.search("agent")
    keys = [h.key for h in hits]
    assert "a" in keys
    assert "c" in keys
    assert "b" not in keys


def test_search_respects_limit(memory: MemoryTool) -> None:
    for i in range(5):
        memory.set(f"k{i}", "agent")
    hits = memory.search("agent", limit=2)
    assert len(hits) == 2


def test_search_empty_query_returns_empty(memory: MemoryTool) -> None:
    memory.set("a", "value")
    assert memory.search("   ") == []


def test_persists_across_instances(tmp_path: Path) -> None:
    db = tmp_path / "memory.db"
    MemoryTool(db).set("persist", "yes")
    assert MemoryTool(db).get("persist") == "yes"
