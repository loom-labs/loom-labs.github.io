"""Integration tests for the MCP server protocol surface."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from chompute.mcp import server as mcp_server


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


def test_tools_list_includes_input_schemas(tmp_path: Path) -> None:
    """Every tool advertises a JSON-schema so LLM clients don't hallucinate args."""
    proc = _start_server(tmp_path)
    try:
        response = _rpc(proc, 20, "tools/list", {})
        tools = response["result"]["tools"]
        assert tools, "tools/list returned no tools"
        for tool in tools:
            assert "input_schema" in tool, f"missing input_schema for {tool['name']}"
            schema = tool["input_schema"]
            assert schema["type"] == "object", f"{tool['name']} schema is not type=object"
            assert "properties" in schema, f"{tool['name']} schema missing properties"
            assert "required" in schema, f"{tool['name']} schema missing required"

        by_name = {tool["name"]: tool for tool in tools}
        assert by_name["shell.exec"]["input_schema"]["required"] == ["cmd"]
        assert by_name["filesystem.write"]["input_schema"]["required"] == ["path", "content"]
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


def test_memory_set_get_round_trip(tmp_path: Path) -> None:
    proc = _start_server(tmp_path)
    try:
        set_resp = _rpc(
            proc,
            7,
            "tools/call",
            {"name": "memory.set", "arguments": {"key": "paper:42", "value": "Title: Agents"}},
        )
        assert set_resp["result"]["content"] == {"ok": True}

        get_resp = _rpc(
            proc,
            8,
            "tools/call",
            {"name": "memory.get", "arguments": {"key": "paper:42"}},
        )
        assert get_resp["result"]["content"] == "Title: Agents"
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_memory_search_returns_hits(tmp_path: Path) -> None:
    proc = _start_server(tmp_path)
    try:
        for key, value in [
            ("a", "agent runtimes are interesting"),
            ("b", "language models think"),
            ("c", "browsers are agents too"),
        ]:
            _rpc(
                proc,
                100 + ord(key),
                "tools/call",
                {"name": "memory.set", "arguments": {"key": key, "value": value}},
            )
        search = _rpc(
            proc,
            200,
            "tools/call",
            {"name": "memory.search", "arguments": {"query": "agent", "limit": 5}},
        )
        hits = {item["key"] for item in search["result"]["content"]}
        assert {"a", "c"}.issubset(hits)
        assert "b" not in hits
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_tool_definitions_cover_every_handler(tmp_path: Path) -> None:
    """``_assert_tool_definitions_match_handlers`` catches handler/schema drift."""
    handlers = mcp_server.build_handlers(tmp_path)
    # No drift on main — the call should be a no-op.
    mcp_server._assert_tool_definitions_match_handlers(handlers)

    handlers_missing_schema = dict(handlers)
    handlers_missing_schema["new.invented.tool"] = lambda _: None
    with pytest.raises(RuntimeError, match="missing_schema"):
        mcp_server._assert_tool_definitions_match_handlers(handlers_missing_schema)

    handlers_missing_one = dict(handlers)
    handlers_missing_one.pop("shell.exec")
    with pytest.raises(RuntimeError, match="missing_handler"):
        mcp_server._assert_tool_definitions_match_handlers(handlers_missing_one)


def test_dispatch_maps_value_error_to_invalid_params(tmp_path: Path) -> None:
    """A handler raising ``ValueError`` surfaces as JSON-RPC ``INVALID_PARAMS``.

    Regression for PR #50 Copilot review: vision count-out-of-range raised
    plain ``ValueError`` and the dispatcher would have mapped it to
    ``INTERNAL_ERROR`` (—32603), turning a user-input bug into a server bug
    from the client's perspective.
    """
    handlers: dict[str, mcp_server.ToolHandler] = {
        "stub.bad_input": lambda _params: (_ for _ in ()).throw(ValueError("nope")),
    }
    with pytest.raises(mcp_server.jsonrpc.JsonRpcError) as exc_info:
        mcp_server.dispatch(
            "tools/call",
            {"name": "stub.bad_input", "arguments": {}},
            handlers,
            workspace_name="t",
        )
    assert exc_info.value.code == mcp_server.jsonrpc.INVALID_PARAMS
    assert "nope" in exc_info.value.message
