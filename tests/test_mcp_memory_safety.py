"""Regression tests for memory tool input validation (LIKE escape + limit)."""

from __future__ import annotations

from pathlib import Path

from chompute.mcp.tools.memory import DEFAULT_LIMIT, MAX_LIMIT, MemoryTool


def test_keys_prefix_with_percent_is_literal(tmp_path: Path) -> None:
    memory = MemoryTool(tmp_path / "memory.db")
    memory.set("100%-done", "x")
    memory.set("other", "y")
    # Without LIKE escaping, prefix '100%' would match everything starting with
    # '100' (anything). With escaping it matches only '100%-done'.
    assert memory.keys("100%") == ["100%-done"]


def test_keys_prefix_with_underscore_is_literal(tmp_path: Path) -> None:
    memory = MemoryTool(tmp_path / "memory.db")
    memory.set("a_b", "x")
    memory.set("axb", "y")
    # Without escaping, the underscore would match the 'x' in 'axb' too.
    assert memory.keys("a_") == ["a_b"]


def test_search_limit_clamped_to_max(tmp_path: Path) -> None:
    memory = MemoryTool(tmp_path / "memory.db")
    for i in range(MAX_LIMIT + 50):
        memory.set(f"k{i}", "agent")
    hits = memory.search("agent", limit=MAX_LIMIT * 5)
    assert len(hits) == MAX_LIMIT


def test_search_negative_limit_falls_back_to_default(tmp_path: Path) -> None:
    memory = MemoryTool(tmp_path / "memory.db")
    for i in range(DEFAULT_LIMIT + 10):
        memory.set(f"k{i}", "agent")
    hits = memory.search("agent", limit=-1)
    assert len(hits) == DEFAULT_LIMIT


def test_search_fallback_uses_escaped_like(tmp_path: Path) -> None:
    memory = MemoryTool(tmp_path / "memory.db")
    memory.set("a", "100% complete")
    memory.set("b", "anything")
    # '%' in the query — FTS5 may parse this oddly so we hit the LIKE fallback;
    # the escape prevents the % from matching everything.
    hits = memory.search("100%")
    keys = [h.key for h in hits]
    assert "a" in keys
    assert "b" not in keys
