"""`chompute mcp ...` — config helpers and the stdio↔WSS bridge for Claude Code."""

from __future__ import annotations

import json
import os
import subprocess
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
    """Claude Code 2.x reads project-scoped MCP servers from ``~/.claude.json``.

    The legacy ``~/.config/claude-code/mcp-servers.json`` path this previously
    used isn't read by any released Claude Code version — entries written
    there silently no-op'd. Confirmed against 2.1.87.
    """
    return Path.home() / ".claude.json"


@mcp_app.command("config")
def write_mcp_config(
    name: str = typer.Argument(..., help="Workspace name to configure."),
    client: str = typer.Option("claude-code", "--client", help="Client to target."),
    config_path: Path | None = typer.Option(
        None,
        "--config-path",
        help="Override the destination Claude Code config file (default: ~/.claude.json).",
    ),
    project_dir: Path | None = typer.Option(
        None,
        "--project-dir",
        help="Project directory to scope the MCP server under (default: current working directory).",
    ),
) -> None:
    """Register the workspace as a Claude Code stdio MCP server.

    Writes a project-scoped entry under
    ``~/.claude.json::projects.<project_dir>.mcpServers["chompute-<name>"]``
    — the same shape ``claude mcp add`` produces with the default ``local``
    scope. The Python interpreter is sanity-checked so a command run from a
    shell whose ``python`` is outside the chompute venv refuses to write a
    broken entry that would crash the bridge on launch.
    """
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

    interpreter = _validate_interpreter()
    target = _coerce_path(config_path) or _claude_code_default_config_path()
    project_override = _coerce_path(project_dir)
    project = (project_override or Path.cwd()).resolve()

    server_name = f"chompute-{workspace.name}"
    entry = {
        "type": "stdio",
        "command": str(interpreter),
        "args": ["-m", "chompute.cli.main", "mcp", "connect", workspace.name],
        "env": {},
    }

    existing = _load_claude_config(target)
    projects = _require_dict_branch(existing, "projects", target)
    project_block = _require_dict_branch(projects, str(project), target)
    servers = _require_dict_branch(project_block, "mcpServers", target)
    servers[server_name] = entry

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(existing, indent=2))

    console.print(
        f"✓ wrote MCP server [bold]{server_name}[/bold] for project "
        f"[chompute.path]{project}[/chompute.path]"
    )
    console.print(f"  destination: [chompute.path]{target}[/chompute.path]")
    console.print("  verify with: [chompute.brand]claude --mcp-debug mcp list[/chompute.brand]")


def _load_claude_config(path: Path) -> dict[str, Any]:
    """Read an existing Claude Code config; refuse to overwrite invalid JSON.

    Returns an empty dict when ``path`` doesn't exist. When the file exists
    but isn't valid JSON or isn't a JSON object, errors out rather than
    silently replacing whatever the user already had — losing other
    projects' MCP servers because we accidentally JSON-decoded their config
    would be a much worse outcome than asking the user to fix it.
    """
    if not path.exists():
        return {}
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        error(
            f"{path} is not valid UTF-8 — refusing to overwrite. "
            f"Fix the file by hand and re-run. ({exc})"
        )
        raise typer.Exit(code=1) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        error(
            f"{path} contains invalid JSON — refusing to overwrite. "
            f"Fix the file by hand and re-run. ({exc})"
        )
        raise typer.Exit(code=1) from exc
    if not isinstance(data, dict):
        error(f"{path} is not a JSON object — refusing to overwrite.")
        raise typer.Exit(code=1)
    return data


def _require_dict_branch(parent: dict[str, Any], key: str, target: Path) -> dict[str, Any]:
    """Return ``parent[key]`` ensuring it is a dict, materialising one if absent.

    Mutates ``parent`` in place so the caller's enclosing structure picks up
    the new branch automatically (matches the previous ``setdefault`` shape).
    Refuses to clobber an existing non-dict value — e.g. an unexpected list
    at ``projects`` — so a single typo by the user doesn't take out their
    other MCP servers.
    """
    value = parent.get(key)
    if value is None:
        fresh: dict[str, Any] = {}
        parent[key] = fresh
        return fresh
    if not isinstance(value, dict):
        error(
            f"unexpected shape at {key!r} in {target} (got {type(value).__name__}) "
            "— refusing to overwrite. Fix the file by hand and re-run."
        )
        raise typer.Exit(code=1)
    return value


def _coerce_path(value: Any) -> Path | None:
    """Normalise a Typer-supplied path option.

    When ``write_mcp_config`` is invoked through Typer's CLI dispatch, the
    ``--config-path`` / ``--project-dir`` arguments come in as ``Path``
    (or ``None``). When the function is called programmatically — e.g. from
    a test using ``runner.invoke`` without overriding the option, or from a
    future shortcut command — the defaults are still the raw
    ``typer.OptionInfo`` objects, which would crash ``.resolve()`` later.
    Treat anything that isn't a ``Path`` as "unset" so the fallback to
    ``cwd()`` / the default config location kicks in.
    """
    return value if isinstance(value, Path) else None


def _validate_interpreter() -> Path:
    """Return ``sys.executable`` after confirming it can ``import chompute``.

    Running ``chompute mcp config`` from a shell where ``python`` resolves
    to an interpreter without the chompute package installed used to
    silently produce an entry pointing at that broken Python — the bridge
    subprocess would crash on launch and Claude Code would just see
    "Failed to connect" with no useful detail. Refusing here is cheaper.
    """
    try:
        subprocess.run(
            [sys.executable, "-c", "import chompute"],
            capture_output=True,
            check=True,
            timeout=10,
        )
    except subprocess.CalledProcessError as exc:
        error(
            f"interpreter {sys.executable} cannot import chompute "
            "— activate the chompute venv (or invoke chompute via the "
            "venv's binary) and retry."
        )
        raise typer.Exit(code=1) from exc
    except subprocess.TimeoutExpired as exc:  # pragma: no cover - defensive
        error(f"interpreter sanity-check timed out for {sys.executable}")
        raise typer.Exit(code=1) from exc
    return Path(sys.executable)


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
