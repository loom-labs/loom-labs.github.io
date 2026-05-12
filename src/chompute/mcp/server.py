"""MCP-compatible server exposing per-workspace tools over JSON-RPC stdio.

Run as a subprocess of the node agent:

    chompute-mcp-server --workspace research-agent --workspace-dir /path/to/disk

PR4 wraps this in WebSocket transport via the API gateway. The protocol
surface intentionally mirrors the methods documented in ``docs/mcp-tools.md``.

Egress is allowlist-checked when ``CHOMPUTE_EGRESS_ALLOWLIST`` is set on the
subprocess environment (comma-separated hosts). Unset → unrestricted.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from chompute import __version__
from chompute.mcp import jsonrpc
from chompute.mcp.egress import EgressPolicy, parse_env
from chompute.mcp.tools.browser import BrowserNotInstalledError, BrowserTool
from chompute.mcp.tools.filesystem import (
    FilesystemTool,
    FileTooLargeError,
    PathTraversalError,
)
from chompute.mcp.tools.memory import MemoryTool
from chompute.mcp.tools.shell import ShellTool

ToolHandler = Callable[[dict[str, Any]], Any]


def _default_memory_path(workspace_dir: Path) -> Path:
    """``memory.db`` lives inside the workspace disk so snapshots capture it.

    Using a leading-dot filename keeps it out of normal ``filesystem.list("/")``
    results while still being a regular file the agent could enumerate if asked.
    """
    return workspace_dir / ".chompute-memory.db"


def build_handlers(
    workspace_dir: Path,
    memory_db: Path | None = None,
    egress_policy: EgressPolicy | None = None,
) -> dict[str, ToolHandler]:
    shell = ShellTool(workspace_dir, egress_policy=egress_policy)
    fs = FilesystemTool(workspace_dir)
    memory = MemoryTool(memory_db or _default_memory_path(workspace_dir))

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

    def memory_set(p: dict[str, Any]) -> Any:
        memory.set(_require_str(p, "key"), _require_str(p, "value"))
        return {"ok": True}

    def memory_get(p: dict[str, Any]) -> Any:
        return memory.get(_require_str(p, "key"))

    def memory_delete(p: dict[str, Any]) -> Any:
        memory.delete(_require_str(p, "key"))
        return {"ok": True}

    def memory_keys(p: dict[str, Any]) -> Any:
        prefix = p.get("prefix")
        if prefix is not None and not isinstance(prefix, str):
            raise jsonrpc.JsonRpcError(jsonrpc.INVALID_PARAMS, "'prefix' must be a string")
        return memory.keys(prefix)

    def memory_search(p: dict[str, Any]) -> Any:
        query = _require_str(p, "query")
        raw_limit = p.get("limit", 10)
        try:
            limit = int(raw_limit) if not isinstance(raw_limit, bool) else 10
        except (TypeError, ValueError) as exc:
            raise jsonrpc.JsonRpcError(
                jsonrpc.INVALID_PARAMS, f"'limit' must be an integer, got {raw_limit!r}"
            ) from exc
        return [h.to_dict() for h in memory.search(query, limit=limit)]

    browser = BrowserTool(workspace_dir, egress_policy=egress_policy)

    def browser_goto(p: dict[str, Any]) -> Any:
        return browser.goto(_require_str(p, "url")).to_dict()

    def browser_text(p: dict[str, Any]) -> Any:
        selector = p.get("selector")
        if selector is not None and not isinstance(selector, str):
            raise jsonrpc.JsonRpcError(jsonrpc.INVALID_PARAMS, "'selector' must be a string")
        return browser.text(selector)

    def browser_click(p: dict[str, Any]) -> Any:
        browser.click(_require_str(p, "selector"))
        return {"ok": True}

    def browser_fill(p: dict[str, Any]) -> Any:
        browser.fill(_require_str(p, "selector"), _require_str(p, "value"))
        return {"ok": True}

    def browser_screenshot(_p: dict[str, Any]) -> Any:
        return {"png_base64": browser.screenshot()}

    return {
        "shell.exec": shell_exec,
        "filesystem.read": fs_read,
        "filesystem.write": fs_write,
        "filesystem.append": fs_append,
        "filesystem.list": fs_list,
        "filesystem.delete": fs_delete,
        "filesystem.exists": fs_exists,
        "memory.set": memory_set,
        "memory.get": memory_get,
        "memory.delete": memory_delete,
        "memory.keys": memory_keys,
        "memory.search": memory_search,
        "browser.goto": browser_goto,
        "browser.text": browser_text,
        "browser.click": browser_click,
        "browser.fill": browser_fill,
        "browser.screenshot": browser_screenshot,
    }


def server_info(workspace_name: str) -> dict[str, Any]:
    return {
        # MCP uses date-based protocol versioning. The "0.1.0" we used before
        # was our package version misplaced into this slot; clients that
        # validate the field (Claude Code as of v2.1.87 advertises
        # ``2025-11-25`` in its initialize) would silently downgrade or
        # reject. ``2024-11-05`` is the first stable MCP revision and the
        # widest-compatible value to negotiate from.
        "protocolVersion": "2024-11-05",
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
            {"name": "memory.set", "description": "Upsert a keyed value."},
            {"name": "memory.get", "description": "Get a stored value by key."},
            {"name": "memory.delete", "description": "Delete a stored value."},
            {"name": "memory.keys", "description": "List keys (optional prefix filter)."},
            {"name": "memory.search", "description": "FTS5 search over stored values."},
            {"name": "browser.goto", "description": "Navigate the persistent Chromium context."},
            {"name": "browser.text", "description": "Read text content (optional CSS selector)."},
            {"name": "browser.click", "description": "Click a CSS selector."},
            {"name": "browser.fill", "description": "Fill an input by CSS selector."},
            {"name": "browser.screenshot", "description": "Capture a base64-encoded PNG."},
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
        except BrowserNotInstalledError as exc:
            raise jsonrpc.JsonRpcError(jsonrpc.INTERNAL_ERROR, str(exc)) from exc
        except PermissionError as exc:
            raise jsonrpc.JsonRpcError(jsonrpc.INVALID_PARAMS, str(exc)) from exc
        except jsonrpc.JsonRpcError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            raise jsonrpc.JsonRpcError(jsonrpc.INTERNAL_ERROR, str(exc)) from exc
    raise jsonrpc.JsonRpcError(jsonrpc.METHOD_NOT_FOUND, f"unknown method: {method}")


def serve(
    workspace_name: str,
    workspace_dir: Path,
    memory_db: Path | None = None,
    egress_policy: EgressPolicy | None = None,
) -> None:
    policy = egress_policy or parse_env(os.environ.get("CHOMPUTE_EGRESS_ALLOWLIST"))
    handlers = build_handlers(workspace_dir, memory_db=memory_db, egress_policy=policy)
    for request in jsonrpc.read_requests():
        try:
            result = dispatch(request.method, request.params, handlers, workspace_name)
        except jsonrpc.JsonRpcError as err:
            # Notifications (id is None) must not receive a response per spec.
            if not request.is_notification:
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
    parser.add_argument(
        "--memory-db",
        type=Path,
        default=None,
        help="Override the default memory.db location.",
    )
    args = parser.parse_args()
    serve(args.workspace, args.workspace_dir, memory_db=args.memory_db)


if __name__ == "__main__":
    run()
