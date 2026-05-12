"""Tests for the browser MCP tool.

The optional ``playwright`` dependency is gated behind the ``[browser]`` extra,
so most tests run without it. A small e2e test runs against a ``data:`` URL
when Playwright is importable — skipped otherwise.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from chompute.mcp.egress import EgressPolicy
from chompute.mcp.tools.browser import BrowserNotInstalledError, BrowserTool

playwright_available = pytest.importorskip.module_or_skip = None  # type: ignore[assignment]
try:
    import playwright  # noqa: F401

    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False


def test_goto_blocked_by_egress_policy(tmp_path: Path) -> None:
    tool = BrowserTool(tmp_path, egress_policy=EgressPolicy(allowlist=["arxiv.org"]))
    with pytest.raises(PermissionError) as exc_info:
        tool.goto("https://evil.example.com/x")
    assert "evil.example.com" in str(exc_info.value)


def test_goto_without_playwright_raises_clear_error(tmp_path: Path) -> None:
    if HAVE_PLAYWRIGHT:
        pytest.skip("playwright is installed; this test covers the missing-dep path")
    tool = BrowserTool(tmp_path)
    with pytest.raises(BrowserNotInstalledError):
        tool.goto("https://arxiv.org")


@pytest.mark.slow
def test_goto_and_text_roundtrip(tmp_path: Path) -> None:
    if not HAVE_PLAYWRIGHT:
        pytest.skip("playwright not installed")
    tool = BrowserTool(tmp_path)
    try:
        result = tool.goto("data:text/html,<html><body><h1>hello</h1></body></html>")
        assert "hello" in tool.text("h1")
        assert "data:text/html" in result.url
    finally:
        tool.close()


def test_persistent_user_data_dir(tmp_path: Path) -> None:
    """Sanity check: BrowserTool exposes a workspace-local user_data_dir."""
    tool = BrowserTool(tmp_path)
    assert tool._user_data_dir.parent == tmp_path
    assert tool._user_data_dir.name == ".chompute-browser"
