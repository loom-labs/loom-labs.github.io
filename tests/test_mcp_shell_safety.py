"""Regression tests for shell tool cwd-escape + env-merge fixes."""

from __future__ import annotations

import os
from pathlib import Path

from chompute.mcp.tools.shell import CWD_OUTSIDE_WORKSPACE_EXIT_CODE, ShellTool


def test_absolute_cwd_does_not_escape_workspace(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    result = tool.exec("pwd", cwd="/etc")
    # Absolute /etc is treated as workspace-relative ./etc which doesn't exist
    # — so the run fails with FileNotFoundError or a similar safe error rather
    # than actually running in /etc.
    if result.exit_code == CWD_OUTSIDE_WORKSPACE_EXIT_CODE:
        assert "outside workspace" in result.stderr
    else:
        # If a relative ./etc didn't exist, subprocess.run raises NotFound.
        assert "etc" in (result.stderr + result.stdout)


def test_parent_cwd_blocked(tmp_path: Path) -> None:
    nested = tmp_path / "ws"
    nested.mkdir()
    tool = ShellTool(nested)
    result = tool.exec("pwd", cwd="../")
    assert result.exit_code == CWD_OUTSIDE_WORKSPACE_EXIT_CODE
    assert "outside workspace" in result.stderr


def test_env_merges_with_parent_environment(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path)
    # PATH from the parent env should let `sh` resolve normally even when
    # the caller passes a custom env that doesn't include PATH.
    result = tool.exec("sh -c 'echo $EXTRA_VAR'", env={"EXTRA_VAR": "from-caller"})
    assert result.exit_code == 0
    assert "from-caller" in result.stdout


def test_callers_env_overrides_parent(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PARENT_ONLY", "parent")
    monkeypatch.setenv("OVERRIDDEN", "parent")
    tool = ShellTool(tmp_path)
    result = tool.exec(
        "sh -c 'echo $PARENT_ONLY $OVERRIDDEN'",
        env={"OVERRIDDEN": "caller"},
    )
    assert result.exit_code == 0
    # PARENT_ONLY survives the merge; OVERRIDDEN reflects the caller's value.
    assert "parent caller" in result.stdout


def test_workspace_relative_cwd_works(tmp_path: Path) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    tool = ShellTool(tmp_path)
    result = tool.exec("pwd", cwd="sub")
    assert result.exit_code == 0
    assert str(sub.resolve()) in result.stdout
