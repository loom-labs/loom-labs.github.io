"""`chompute mcp ...` — config helpers and the stdio↔WSS bridge for Claude Code."""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

import typer
import websockets
from websockets.sync.client import connect as ws_connect

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError, workspace_mcp_url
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
    """Bridge local stdio to the workspace's hosted MCP WebSocket endpoint.

    Stdout is reserved for line-delimited JSON-RPC frames going back to the
    MCP client (e.g. Claude Code). Auth errors and debug traces must go to
    stderr — printing through ``console`` here would corrupt the stream.
    """
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        _emit_jsonrpc_error("not authenticated — run `chompute auth login`")
        raise typer.Exit(code=1)
    url = workspace_mcp_url(cfg.api_url, name)
    try:
        ok = _run_bridge(url, cfg.token or "")
    except KeyboardInterrupt:  # pragma: no cover
        raise typer.Exit(code=0) from None
    if not ok:
        raise typer.Exit(code=1)


# JSON-RPC internal error code used when the bridge cannot reach the API.
_INTERNAL_ERROR = -32603


def _debug_enabled() -> bool:
    """True iff ``CHOMPUTE_BRIDGE_DEBUG=1`` — gates per-hop stderr tracing."""
    return os.environ.get("CHOMPUTE_BRIDGE_DEBUG") == "1"


def _debug(message: str) -> None:
    if _debug_enabled():
        print(f"[bridge] {message}", file=sys.stderr, flush=True)


def _emit_jsonrpc_error(message: str) -> None:
    """Write a JSON-RPC error to stdout + the same line to stderr.

    The stdout copy lets the MCP client surface the real reason in its UI;
    the stderr copy shows up under ``claude --mcp-debug mcp list`` for cases
    where the stdout path is dropped. ``id: null`` because the bridge failed
    before it could associate the error with any client request id.
    """
    payload = {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": _INTERNAL_ERROR, "message": message},
    }
    _write_stdout_line(json.dumps(payload))
    print(f"chompute mcp connect: {message}", file=sys.stderr, flush=True)


def _write_stdout_line(line: str) -> None:
    """Write ``line`` + ``\\n`` to stdout, preferring binary to bypass TextIOWrapper.

    Falls back to ``sys.stdout.write`` when ``.buffer`` is absent (Typer's
    ``CliRunner`` captures stdout into an ``io.StringIO`` with no ``.buffer``
    attribute, so the binary path would raise ``AttributeError`` under tests
    that capture CLI output).
    """
    payload = line + "\n"
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is not None:
        buffer.write(payload.encode("utf-8"))
        buffer.flush()
    else:
        sys.stdout.write(payload)
        sys.stdout.flush()


def _run_bridge(url: str, token: str) -> bool:
    """Bridge stdio to the workspace MCP WebSocket using sync I/O.

    Returns ``True`` on a clean exit (WS closed naturally), ``False`` if the
    bridge couldn't reach the workspace. The caller maps the boolean to the
    process exit code so cron/CI callers can distinguish failed-to-start
    from healthy-then-disconnect.
    """
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    _debug(f"connecting to {url}")
    try:
        ws = ws_connect(url, additional_headers=headers, open_timeout=10)
    except (OSError, websockets.WebSocketException) as exc:
        _emit_jsonrpc_error(
            f"cannot reach workspace at {url}: {exc}. "
            f"Confirm `chompute-api` is running and the workspace is started."
        )
        return False

    _debug("ws open — starting pumps")
    stop_event = threading.Event()
    stdin_thread = threading.Thread(
        target=_pump_stdin_to_ws,
        args=(ws, stop_event),
        daemon=True,
        name="chompute-bridge-stdin",
    )
    stdin_thread.start()

    try:
        _pump_ws_to_stdout(ws, stop_event)
    finally:
        stop_event.set()
        try:
            ws.close()
        except Exception:  # pragma: no cover - close is best-effort
            pass
    return True


def _pump_stdin_to_ws(ws: Any, stop_event: threading.Event) -> None:
    """Forward binary stdin lines to ``ws`` until EOF or WS closure."""
    try:
        while not stop_event.is_set():
            raw = sys.stdin.buffer.readline()
            if not raw:
                _debug("stdin EOF")
                return
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line:
                continue
            _debug(f"stdin -> ws ({len(raw)} bytes)")
            ws.send(line)
    except (OSError, websockets.WebSocketException) as exc:
        _debug(f"stdin pump exiting: {exc}")
    finally:
        stop_event.set()
        try:
            ws.close()
        except Exception:  # pragma: no cover - close is best-effort
            pass


def _pump_ws_to_stdout(ws: Any, stop_event: threading.Event) -> None:
    """Forward ``ws`` frames to stdout (flushed per line) until closure."""
    try:
        for message in ws:
            if stop_event.is_set():
                return
            text = message if isinstance(message, str) else message.decode("utf-8")
            line = text.rstrip("\n")
            _debug(f"ws -> stdout ({len(line) + 1} bytes)")
            _write_stdout_line(line)
    except websockets.ConnectionClosed:
        _debug("ws closed by peer")
        return
