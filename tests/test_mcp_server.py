"""Integration tests for the MCP server protocol surface."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


def _rpc(
    process: subprocess.Popen[str], request_id: int, method: str, params: dict[str, Any]
) -> dict[str, Any]:
    payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    assert process.stdin is not None
    process.stdin.write(json.dumps(payload) + "\n")
    process.stdin.flush()
    assert process.stdout is not None
    line = process.stdout.readline()
    assert line, "no response from server"
    return json.loads(line)


def _start_server(workspace_dir: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "chompute.mcp.server",
            "--workspace",
            "test",
            "--workspace-dir",
            str(workspace_dir),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def test_initialize_returns_server_info(tmp_path: Path) -> None:
    proc = _start_server(tmp_path)
    try:
        response = _rpc(proc, 1, "initialize", {})
        assert response["id"] == 1
        assert response["result"]["serverInfo"]["name"] == "chompute:test"
        assert "capabilities" in response["result"]
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_tools_list_includes_shell_and_fs(tmp_path: Path) -> None:
    proc = _start_server(tmp_path)
    try:
        response = _rpc(proc, 2, "tools/list", {})
        names = {t["name"] for t in response["result"]["tools"]}
        assert {"shell.exec", "filesystem.read", "filesystem.write"}.issubset(names)
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_filesystem_write_then_read_round_trip(tmp_path: Path) -> None:
    proc = _start_server(tmp_path)
    try:
        write = _rpc(
            proc,
            3,
            "tools/call",
            {"name": "filesystem.write", "arguments": {"path": "notes.md", "content": "hello"}},
        )
        assert write["result"]["content"] == {"ok": True}

        read = _rpc(
            proc,
            4,
            "tools/call",
            {"name": "filesystem.read", "arguments": {"path": "notes.md"}},
        )
        assert read["result"]["content"] == "hello"
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_shell_exec_runs_inside_workspace(tmp_path: Path) -> None:
    proc = _start_server(tmp_path)
    try:
        response = _rpc(
            proc,
            5,
            "tools/call",
            {"name": "shell.exec", "arguments": {"cmd": "pwd"}},
        )
        content = response["result"]["content"]
        assert content["exit_code"] == 0
        assert str(tmp_path) in content["stdout"]
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_unknown_tool_returns_method_not_found(tmp_path: Path) -> None:
    proc = _start_server(tmp_path)
    try:
        response = _rpc(proc, 6, "tools/call", {"name": "shell.nope", "arguments": {}})
        assert "error" in response
        assert response["error"]["code"] == -32601
    finally:
        proc.terminate()
        proc.wait(timeout=3)
