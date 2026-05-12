"""`chompute mcp ...` — config helpers and the stdio↔WSS bridge for Claude Code."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import typer
import websockets

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import console, error

mcp_app = typer.Typer(help="MCP transport + integration helpers.", no_args_is_help=True)


def _claude_code_default_config_path() -> Path:
    return Path.home() / ".config" / "claude-code" / "mcp-servers.json"


@mcp_app.command("config")
def write_mcp_config(
    name: str = typer.Argument(..., help="Workspace name to configure."),
    client: str = typer.Option("claude-code", "--client", help="Client to target."),
    config_path: Path | None = typer.Option(
        None, "--config-path", help="Override the destination config file."
    ),
) -> None:
    """Write an MCP server entry for ``name`` to the chosen client's config file."""
    if client != "claude-code":
        error(f"unsupported client '{client}' — only 'claude-code' for now")
        raise typer.Exit(code=1)

    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run `chompute auth login`")
        raise typer.Exit(code=1)

    try:
        workspace = ApiClient(cfg).get_workspace(name)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc

    target = config_path or _claude_code_default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    entry = {
        "command": sys.executable,
        "args": [
            "-m",
            "chompute.cli.main",
            "mcp",
            "connect",
            workspace.name,
        ],
        "type": "stdio",
    }
    existing: dict[str, Any] = {}
    if target.exists():
        try:
            existing = json.loads(target.read_text())
        except json.JSONDecodeError:
            existing = {}
    servers = existing.setdefault("mcpServers", {})
    servers[f"chompute:{workspace.name}"] = entry
    target.write_text(json.dumps(existing, indent=2))

    console.print(f"✓ wrote MCP config for [bold]{workspace.name}[/bold] to {target}")
    console.print(
        "  launches `chompute mcp connect` as the stdio MCP server — "
        "the bridge proxies to the hosted workspace over WebSocket."
    )


@mcp_app.command("connect")
def connect(
    name: str = typer.Argument(..., help="Workspace name."),
) -> None:
    """Bridge local stdio to the workspace's hosted MCP WebSocket endpoint."""
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run `chompute auth login`")
        raise typer.Exit(code=1)
    url = _ws_url_for(cfg.api_url, name)
    try:
        asyncio.run(_run_bridge(url, cfg.token or ""))
    except KeyboardInterrupt:  # pragma: no cover
        raise typer.Exit(code=0) from None


def _ws_url_for(api_url: str, name: str) -> str:
    base = api_url.rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://") :]
    return f"{base}/v1/workspaces/{name}/mcp"


# JSON-RPC internal error code used when the bridge cannot reach the API.
_INTERNAL_ERROR = -32603


def _emit_jsonrpc_error(message: str) -> None:
    """Write a JSON-RPC error response to stdout AND a human line to stderr.

    Background: MCP stdio clients (e.g. Claude Code) read responses from the
    bridge's stdout and surface them in their UI. If the bridge dies with a
    Python traceback on stderr (the old behavior), the client just sees
    "Failed to connect" with no useful detail. Emitting a structured error
    on stdout means the client can show the real reason — and the matching
    stderr line surfaces it under ``claude --mcp-debug mcp list`` even when
    the stdout path is dropped.

    The response carries ``id: null`` per JSON-RPC 2.0 because the bridge
    failed before it could associate the error with any client request id.
    """
    payload = {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": _INTERNAL_ERROR, "message": message},
    }
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()
    print(f"chompute mcp connect: {message}", file=sys.stderr)


async def _run_bridge(url: str, token: str) -> None:
    """Bridge stdio to the workspace MCP WebSocket.

    On connection failure (api down, workspace stopped, bad token) emit a
    structured JSON-RPC error rather than dying with a stderr-only traceback.
    """
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        async with websockets.connect(url, additional_headers=headers) as ws:
            await asyncio.gather(_stdin_to_ws(ws), _ws_to_stdout(ws))
    except (OSError, websockets.WebSocketException) as exc:
        _emit_jsonrpc_error(
            f"cannot reach workspace at {url}: {exc}. "
            f"Confirm `chompute-api` is running and the workspace is started."
        )


async def _stdin_to_ws(ws: Any) -> None:
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            await ws.close()
            return
        await ws.send(line.strip())


async def _ws_to_stdout(ws: Any) -> None:
    try:
        async for message in ws:
            sys.stdout.write(
                (message if isinstance(message, str) else message.decode("utf-8")) + "\n"
            )
            sys.stdout.flush()
    except websockets.ConnectionClosed:
        return
