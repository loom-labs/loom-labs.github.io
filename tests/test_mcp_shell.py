"""Tests for the `shell.exec` MCP tool."""

from __future__ import annotations

from pathlib import Path

from chompute.mcp.tools.shell import ShellTool


def test_exec_captures_stdout(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    result = tool.exec("echo hello")
    assert result.exit_code == 0
    assert result.stdout.strip() == "hello"
    assert result.stderr == ""


def test_exec_non_zero_exit(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    result = tool.exec("false")
    assert result.exit_code != 0


def test_exec_runs_in_workspace_dir(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    result = tool.exec("pwd")
    assert result.stdout.strip() == str(tmp_path)


def test_exec_unknown_binary(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    result = tool.exec("definitely-not-a-real-program-xyz")
    assert result.exit_code == 127
    assert "definitely-not-a-real-program-xyz" in result.stderr


def test_exec_timeout(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    result = tool.exec("sleep 5", timeout=0.1)
    assert result.timed_out is True
    assert result.exit_code == 124


def test_exec_empty_command(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    result = tool.exec("")
    assert result.exit_code == 2
    assert "empty" in result.stderr
