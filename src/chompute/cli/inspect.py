"""`chompute inspect <name>` — pretty-print workspace state + projected cost."""

from __future__ import annotations

import typer

from chompute.api.models import Workspace, utcnow
from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import console, error

HOURS_PER_MONTH = 24 * 30


def inspect_workspace(name: str) -> None:
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run `chompute auth login`")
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

    console.print(f"[bold]{workspace.name}[/bold]  ({workspace.id})")
    console.print(f"  Status:       {workspace.status.value}")
    console.print(f"  Node:         {workspace.node_id}")
    console.print(f"  Region:       {workspace.region}")
    console.print(f"  MCP endpoint: {workspace.mcp_endpoint}")
    console.print(f"  Tools:        {' · '.join(workspace.tools)}")
    console.print(
        f"  Pricing:      ${pricing.idle_rate_per_hour_usd:.2f}/hr idle · "
        f"${pricing.active_rate_per_hour_usd:.2f}/hr active"
    )
    console.print(f"  Idle cost:    ${idle_cost:.2f} so far · projected ${projected:.2f}/mo")
    if workspace.egress_allowlist is None:
        console.print("  Egress:       [yellow]unrestricted[/yellow] (default)")
    else:
        allow = ", ".join(workspace.egress_allowlist) or "[red]deny all[/red]"
        console.print(f"  Egress:       allow {allow}")
    console.print(f"  Created:      {workspace.created_at.isoformat()}")
    if workspace.last_active_at:
        console.print(f"  Last active:  {workspace.last_active_at.isoformat()}")
