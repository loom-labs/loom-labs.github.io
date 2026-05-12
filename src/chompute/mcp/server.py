"""MCP-compatible server exposing per-workspace tools over JSON-RPC stdio.

Run as a subprocess of the node agent:

    chompute-mcp-server --workspace research-agent --workspace-dir /path/to/disk

PR4 wraps this in WebSocket transport via the API gateway. The protocol
surface intentionally mirrors the methods documented in ``docs/mcp-tools.md``.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from chompute import __version__
from chompute.mcp import jsonrpc
from chompute.mcp.tools.filesystem import (
    FilesystemTool,
    FileTooLargeError,
    PathTraversalError,
)
from chompute.mcp.tools.shell import ShellTool

ToolHandler = Callable[[dict[str, Any]], Any]


def build_handlers(workspace_dir: Path) -> dict[str, ToolHandler]:
    shell = ShellTool(workspace_dir)
    fs = FilesystemTool(workspace_dir)

    def shell_exec(p: dict[str, Any]) -> Any:
        cmd = _require_str(p, "cmd")
        return shell.exec(
            cmd=cmd,
            cwd=p.get("cwd"),
            env=p.get("env"),
            timeout=float(p.get("timeout", 30.0)),
        ).to_dict()

    def fs_read(p: dict[str, Any]) -> Any:
        return fs.read(_require_str(p, "path"))

    def fs_write(p: dict[str, Any]) -> Any:
        fs.write(_require_str(p, "path"), _require_str(p, "content"))
        return {"ok": True}

    def fs_append(p: dict[str, Any]) -> Any:
        fs.append(_require_str(p, "path"), _require_str(p, "content"))
        return {"ok": True}

    def fs_list(p: dict[str, Any]) -> Any:
        entries = fs.list(p.get("path", "/"))
        return [e.to_dict() for e in entries]

    def fs_delete(p: dict[str, Any]) -> Any:
        fs.delete(_require_str(p, "path"))
        return {"ok": True}

    def fs_exists(p: dict[str, Any]) -> Any:
        return fs.exists(_require_str(p, "path"))

    return {
        "shell.exec": shell_exec,
        "filesystem.read": fs_read,
        "filesystem.write": fs_write,
        "filesystem.append": fs_append,
        "filesystem.list": fs_list,
        "filesystem.delete": fs_delete,
        "filesystem.exists": fs_exists,
    }


def server_info(workspace_name: str) -> dict[str, Any]:
    return {
        "protocolVersion": "0.1.0",
        "serverInfo": {
            "name": f"chompute:{workspace_name}",
            "version": __version__,
        },
        "capabilities": {"tools": {"listChanged": False}},
    }


def tools_list() -> dict[str, Any]:
    return {
        "tools": [
            {"name": "shell.exec", "description": "Run a shell command in the workspace."},
            {"name": "filesystem.read", "description": "Read a file from /workspace."},
            {"name": "filesystem.write", "description": "Write a file under /workspace."},
            {"name": "filesystem.append", "description": "Append to a file under /workspace."},
            {"name": "filesystem.list", "description": "List a directory under /workspace."},
            {"name": "filesystem.delete", "description": "Delete a file or empty directory."},
            {"name": "filesystem.exists", "description": "Check whether a path exists."},
        ]
    }


def dispatch(
    method: str, params: dict[str, Any], handlers: dict[str, ToolHandler], workspace_name: str
) -> Any:
    """Route a JSON-RPC method to either a protocol method or a tool handler."""
    if method == "initialize":
        return server_info(workspace_name)
    if method == "tools/list":
        return tools_list()
    if method == "tools/call":
        name = _require_str(params, "name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise jsonrpc.JsonRpcError(jsonrpc.INVALID_PARAMS, "arguments must be an object")
        if name not in handlers:
            raise jsonrpc.JsonRpcError(jsonrpc.METHOD_NOT_FOUND, f"unknown tool: {name}")
        try:
            return {"content": handlers[name](arguments), "isError": False}
        except (PathTraversalError, FileTooLargeError, FileNotFoundError, IsADirectoryError) as exc:
            raise jsonrpc.JsonRpcError(jsonrpc.INVALID_PARAMS, str(exc)) from exc
        except jsonrpc.JsonRpcError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            raise jsonrpc.JsonRpcError(jsonrpc.INTERNAL_ERROR, str(exc)) from exc
    raise jsonrpc.JsonRpcError(jsonrpc.METHOD_NOT_FOUND, f"unknown method: {method}")


def serve(workspace_name: str, workspace_dir: Path) -> None:
    handlers = build_handlers(workspace_dir)
    for request in jsonrpc.read_requests():
        try:
            result = dispatch(request.method, request.params, handlers, workspace_name)
        except jsonrpc.JsonRpcError as err:
            jsonrpc.write_error(request.id, err.code, err.message, err.data)
            continue
        jsonrpc.write_result(request.id, result)


def _require_str(params: dict[str, Any], key: str) -> str:
    value = params.get(key)
    if not isinstance(value, str):
        raise jsonrpc.JsonRpcError(jsonrpc.INVALID_PARAMS, f"'{key}' must be a string")
    return value


def run() -> None:
    """Console entry point for ``chompute-mcp-server``."""
    parser = argparse.ArgumentParser(description="Chompute per-workspace MCP server (stdio).")
    parser.add_argument("--workspace", required=True, help="Workspace name.")
    parser.add_argument(
        "--workspace-dir", required=True, type=Path, help="Workspace filesystem root."
    )
    args = parser.parse_args()
    serve(args.workspace, args.workspace_dir)


if __name__ == "__main__":
    run()
