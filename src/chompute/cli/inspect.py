"""`chompute inspect <name>` — pretty-print workspace state + projected cost."""

from __future__ import annotations

from datetime import datetime

import typer
from rich import box
from rich.panel import Panel

from chompute.api.models import Workspace, utcnow
from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import console, error
from chompute.cli.theme import status_badge

HOURS_PER_MONTH = 24 * 30


def inspect_workspace(name: str) -> None:
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run [chompute.brand]chompute auth login[/chompute.brand]")
        raise typer.Exit(code=1)
    try:
        workspace = ApiClient(cfg).get_workspace(name)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    _render(workspace)


def _render(workspace: Workspace) -> None:
    pricing = workspace.pricing
    projected = pricing.idle_rate_per_hour_usd * HOURS_PER_MONTH
    age_hours = (utcnow() - workspace.created_at).total_seconds() / 3600.0
    idle_cost = age_hours * pricing.idle_rate_per_hour_usd

    egress_value = (
        "[chompute.warn]unrestricted[/chompute.warn] [chompute.dim](default)[/chompute.dim]"
        if workspace.egress_allowlist is None
        else (
            ", ".join(workspace.egress_allowlist)
            if workspace.egress_allowlist
            else "[chompute.error]deny all[/chompute.error]"
        )
    )

    lines = [
        f"[chompute.dim]id[/chompute.dim]            {workspace.id}",
        f"[chompute.dim]status[/chompute.dim]        {status_badge(workspace.status.value)}",
        f"[chompute.dim]node[/chompute.dim]          [chompute.metric]{workspace.node_id}[/chompute.metric]",
        f"[chompute.dim]region[/chompute.dim]        {workspace.region}",
        f"[chompute.dim]mcp endpoint[/chompute.dim]  [chompute.path]{workspace.mcp_endpoint}[/chompute.path]",
        f"[chompute.dim]tools[/chompute.dim]         {' · '.join(workspace.tools)}",
        (
            f"[chompute.dim]pricing[/chompute.dim]       "
            f"[chompute.cost]${pricing.idle_rate_per_hour_usd:.2f}/hr[/chompute.cost] idle · "
            f"[chompute.cost]${pricing.active_rate_per_hour_usd:.2f}/hr[/chompute.cost] active"
        ),
        (
            f"[chompute.dim]idle cost[/chompute.dim]     "
            f"[chompute.cost]${idle_cost:.2f}[/chompute.cost] so far · "
            f"projected [chompute.cost]${projected:.2f}/mo[/chompute.cost]"
        ),
        f"[chompute.dim]egress[/chompute.dim]        {egress_value}",
        f"[chompute.dim]created[/chompute.dim]       {_format_ts(workspace.created_at)}",
    ]
    if workspace.last_active_at:
        lines.append(
            f"[chompute.dim]last active[/chompute.dim]   {_format_ts(workspace.last_active_at)}"
        )

    panel = Panel(
        "\n".join(lines),
        title=f"[chompute.brand]✦ inspect[/chompute.brand] [bold]{workspace.name}[/bold]",
        title_align="left",
        border_style="chompute.brand",
        box=box.ROUNDED,
        padding=(0, 1),
    )
    console.print(panel)


def _format_ts(value: datetime) -> str:
    return value.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
