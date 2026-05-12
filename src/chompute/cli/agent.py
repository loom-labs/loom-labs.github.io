"""`chompute agent run <workspace> <prompt>` — first-party agent loop.

Drives an Anthropic-compatible LLM (Chompute LLM by default) against a
workspace's MCP tools over WebSocket — bypassing Claude Code as a client.

The loop is intentionally minimal:

1. WS-connect to ``ws://<api>/v1/workspaces/<name>/mcp`` and call
   ``tools/list`` so the LLM sees the same surface every Anthropic-compatible
   client does.
2. Translate MCP tool names (``shell.exec``) to Anthropic-compatible names
   (``shell_exec``) since the dot is not allowed in tool names.
3. Run the standard Anthropic Messages tool-use loop: model emits
   ``tool_use`` blocks, we round-trip them through MCP, feed back
   ``tool_result``, repeat until ``stop_reason == "end_turn"`` or we hit
   ``--max-turns``.

``anthropic`` is an optional dependency — install with ``pip install
chompute[agent]``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import typer
from websockets.sync.client import connect as ws_connect

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError, workspace_mcp_url
from chompute.cli.render import console, error, info, success

__all__ = [
    "AgentConfig",
    "_mcp_to_provider_name",
    "_run_agent",
    "_to_tool_result",
    "agent_app",
]

agent_app = typer.Typer(help="Run an agent against a workspace.", no_args_is_help=True)

DEFAULT_MODEL = "chompute-advanced"
DEFAULT_MAX_TURNS = 20
MESSAGE_MAX_TOKENS = 4096
ANTHROPIC_INSTALL_HINT = (
    "anthropic package missing — install agent extra: "
    "[chompute.brand]pip install 'chompute[agent]'[/chompute.brand]"
)


@dataclass(frozen=True)
class AgentConfig:
    """Immutable per-run configuration plumbed into :func:`_run_agent`."""

    workspace_name: str
    workspace_mcp_url: str
    api_token: str | None
    prompt: str
    api_key: str
    model: str
    max_turns: int


@agent_app.command("run")
def run(
    workspace: str = typer.Argument(..., help="Workspace name."),
    prompt: str = typer.Argument(..., help="The instruction sent to the model."),
    model: str = typer.Option(DEFAULT_MODEL, "--model", help="Model id to call."),
    max_turns: int = typer.Option(
        DEFAULT_MAX_TURNS,
        "--max-turns",
        help="Maximum tool-use turns before the loop hard-stops.",
    ),
) -> None:
    """Drive ``workspace`` with ``model`` until the model emits ``end_turn``."""
    api_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
    if not api_key:
        error(
            "ANTHROPIC_API_KEY (or ANTHROPIC_AUTH_TOKEN) is not set — "
            "export the Chompute LLM key before running the agent."
        )
        raise typer.Exit(code=1)

    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run [chompute.brand]chompute auth login[/chompute.brand]")
        raise typer.Exit(code=1)

    try:
        workspace_obj = ApiClient(cfg).get_workspace(workspace)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc

    if workspace_obj.status.value != "running":
        error(
            f"workspace [bold]{workspace_obj.name}[/bold] is "
            f"[chompute.status.{workspace_obj.status.value}]"
            f"{workspace_obj.status.value}[/chompute.status.{workspace_obj.status.value}] — "
            "start it with [chompute.brand]chompute workspace start "
            f"{workspace_obj.name}[/chompute.brand]"
        )
        raise typer.Exit(code=1)

    agent_config = AgentConfig(
        workspace_name=workspace_obj.name,
        workspace_mcp_url=workspace_mcp_url(cfg.api_url, workspace_obj.name),
        api_token=cfg.token,
        prompt=prompt,
        api_key=api_key,
        model=model,
        max_turns=max_turns,
    )
    _render_header(agent_config)
    _run_agent(agent_config)


def _render_header(config: AgentConfig) -> None:
    """Render a brand-styled panel matching ``chompute inspect``'s look."""
    from rich import box
    from rich.panel import Panel

    body = "\n".join(
        [
            f"[chompute.dim]workspace[/chompute.dim]   [bold]{config.workspace_name}[/bold]",
            f"[chompute.dim]model[/chompute.dim]       [chompute.metric]{config.model}[/chompute.metric]",
            f"[chompute.dim]max turns[/chompute.dim]   {config.max_turns}",
            f"[chompute.dim]prompt[/chompute.dim]      {config.prompt}",
        ]
    )
    console.print(
        Panel(
            body,
            title="[chompute.brand]✦ agent run[/chompute.brand]",
            title_align="left",
            border_style="chompute.brand",
            box=box.ROUNDED,
            padding=(0, 1),
        )
    )


def _run_agent(
    config: AgentConfig,
    anthropic_factory: Callable[[str], Any] | None = None,
) -> None:
    """Run the tool-use loop.

    ``anthropic_factory`` exists so tests can inject a fake client. The
    default lazy-imports ``anthropic`` to keep the dep optional.
    """
    client = _build_anthropic_client(config.api_key, anthropic_factory)

    headers = {"Authorization": f"Bearer {config.api_token}"} if config.api_token else {}
    with ws_connect(config.workspace_mcp_url, additional_headers=headers) as ws:
        _ws_call(ws, 1, "initialize", {})
        tools_response = _ws_call(ws, 2, "tools/list", {})
        mcp_tools = tools_response.get("result", {}).get("tools", [])
        provider_tools, mcp_name_by_provider = _to_provider_tools(mcp_tools)

        messages: list[dict[str, Any]] = [
            {"role": "user", "content": config.prompt},
        ]

        next_id = 3
        for turn in range(1, config.max_turns + 1):
            with console.status(
                f"[chompute.dim]turn {turn} · thinking[/chompute.dim]",
                spinner="dots",
            ):
                response = client.messages.create(
                    model=config.model,
                    max_tokens=MESSAGE_MAX_TOKENS,
                    tools=provider_tools,
                    messages=messages,
                )

            messages.append({"role": "assistant", "content": response.content})

            stop_reason = getattr(response, "stop_reason", None)
            if stop_reason == "end_turn":
                _print_final_text(response.content)
                return

            if stop_reason != "tool_use":
                info(f"model stopped with reason '{stop_reason}' — exiting loop")
                _print_final_text(response.content)
                return

            tool_results: list[dict[str, Any]] = []
            for block in response.content:
                if getattr(block, "type", None) != "tool_use":
                    continue
                provider_name = block.name
                mcp_name = mcp_name_by_provider.get(provider_name, provider_name)
                arguments = block.input or {}
                _print_tool_call(mcp_name, arguments)
                rpc_response = _ws_call(
                    ws,
                    next_id,
                    "tools/call",
                    {"name": mcp_name, "arguments": arguments},
                    raise_on_error=False,
                )
                next_id += 1
                tool_results.append(_to_tool_result(block.id, rpc_response))

            messages.append({"role": "user", "content": tool_results})

        error(
            f"agent loop exhausted [chompute.metric]{config.max_turns}[/chompute.metric] "
            "turns without ``end_turn`` — exiting"
        )
        raise typer.Exit(code=2)


def _build_anthropic_client(
    api_key: str,
    anthropic_factory: Callable[[str], Any] | None,
) -> Any:
    if anthropic_factory is not None:
        return anthropic_factory(api_key)
    try:
        import anthropic  # type: ignore[import-not-found]
    except ImportError as exc:
        error(ANTHROPIC_INSTALL_HINT)
        raise typer.Exit(code=1) from exc
    return anthropic.Anthropic(api_key=api_key)


def _print_tool_call(mcp_name: str, arguments: dict[str, Any]) -> None:
    """One-line tool-call summary in the chompute palette."""
    preview = json.dumps(arguments, ensure_ascii=False)
    if len(preview) > 120:
        preview = preview[:117] + "..."
    console.print(
        f"[chompute.dim]→[/chompute.dim] [chompute.metric]{mcp_name}[/chompute.metric] "
        f"[chompute.dim]{preview}[/chompute.dim]"
    )


def _print_final_text(blocks: list[Any]) -> None:
    for block in blocks:
        if getattr(block, "type", None) == "text":
            text = getattr(block, "text", "")
            if text.strip():
                console.print(text)
    success("agent finished")


def _ws_call(
    ws: Any,
    request_id: int,
    method: str,
    params: dict[str, Any],
    *,
    raise_on_error: bool = True,
) -> dict[str, Any]:
    """Send a JSON-RPC request and return the parsed response.

    Always asserts the response id matches the request id so an out-of-order
    or misrouted frame fails loudly instead of cascading into a ``KeyError``
    on a missing ``result`` field. ``raise_on_error`` raises on protocol
    errors for protocol-level calls (``initialize``, ``tools/list``); tool
    calls disable it so server-side tool failures can be passed back to the
    model as ``is_error: True`` results rather than killing the loop.
    """
    payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    ws.send(json.dumps(payload))
    raw = ws.recv()
    text = raw if isinstance(raw, str) else raw.decode("utf-8")
    result: dict[str, Any] = json.loads(text)
    response_id = result.get("id")
    if response_id != request_id:
        raise RuntimeError(
            f"workspace MCP returned response id {response_id!r} for request "
            f"id {request_id!r} ({method}) — out-of-order or wrong client"
        )
    if raise_on_error and "error" in result:
        err = result["error"]
        raise RuntimeError(
            f"workspace MCP returned error on {method}: "
            f"{err.get('message', err)} (code={err.get('code')})"
        )
    return result


def _to_provider_tools(
    mcp_tools: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Translate MCP tool defs into Anthropic tool defs + reverse map."""
    provider_tools: list[dict[str, Any]] = []
    name_map: dict[str, str] = {}
    for tool in mcp_tools:
        mcp_name = tool["name"]
        provider_name = _mcp_to_provider_name(mcp_name)
        name_map[provider_name] = mcp_name
        provider_tools.append(
            {
                "name": provider_name,
                "description": tool.get("description", ""),
                "input_schema": tool.get(
                    "input_schema",
                    {"type": "object", "properties": {}, "required": []},
                ),
            }
        )
    return provider_tools, name_map


def _mcp_to_provider_name(mcp_name: str) -> str:
    """``shell.exec`` → ``shell_exec`` — Anthropic disallows dots in tool names."""
    return mcp_name.replace(".", "_")


def _to_tool_result(tool_use_id: str, rpc_response: dict[str, Any]) -> dict[str, Any]:
    """Build an Anthropic ``tool_result`` block from a JSON-RPC response.

    Two error surfaces collapse onto ``is_error: True``:

    - JSON-RPC errors (``{"error": {"code": ..., "message": ...}}``).
    - Server-side tool errors where ``result.isError`` is set.

    When the MCP server returns a list of typed content blocks (per the MCP
    ``ImageContent`` / ``TextContent`` spec — e.g. ``vision.sample_strip``
    returns a list of ``image`` blocks) the blocks are translated into
    Anthropic's matching ``tool_result.content`` shape so the model sees the
    images on its next turn. Other shapes fall through to a JSON-stringified
    payload, which is what every text-only tool returned before.
    """
    if "error" in rpc_response:
        return {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": json.dumps(rpc_response["error"]),
            "is_error": True,
        }
    result = rpc_response.get("result") or {}
    is_error = bool(result.get("isError", False))
    payload = result.get("content", result)
    blocks = _to_anthropic_content_blocks(payload)
    if blocks is not None:
        return {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": blocks,
            "is_error": is_error,
        }
    return {
        "type": "tool_result",
        "tool_use_id": tool_use_id,
        "content": json.dumps(payload),
        "is_error": is_error,
    }


def _to_anthropic_content_blocks(payload: Any) -> list[dict[str, Any]] | None:
    """Translate an MCP content-block list to Anthropic ``tool_result.content``.

    Returns ``None`` when ``payload`` isn't a recognised list-of-blocks shape;
    the caller then falls back to ``json.dumps(payload)``. MCP image blocks
    carry ``{"type":"image","data":...,"mimeType":...}``; Anthropic wants
    ``{"type":"image","source":{"type":"base64","media_type":...,"data":...}}``.
    """
    if not isinstance(payload, list) or not payload:
        return None
    if not all(isinstance(b, dict) and "type" in b for b in payload):
        return None
    translated: list[dict[str, Any]] = []
    for block in payload:
        kind = block.get("type")
        if kind == "image":
            data = block.get("data")
            mime = block.get("mimeType") or block.get("media_type") or "image/png"
            if not isinstance(data, str):
                return None
            translated.append(
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": mime, "data": data},
                }
            )
        elif kind == "text":
            text = block.get("text")
            if not isinstance(text, str):
                return None
            translated.append({"type": "text", "text": text})
        else:
            # Unknown block kind — bail out so JSON-stringify keeps the payload
            # debuggable rather than losing fields silently.
            return None
    return translated
