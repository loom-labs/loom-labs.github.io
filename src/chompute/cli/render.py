"""Shared rich rendering helpers for CLI output."""

from __future__ import annotations

from rich.console import Console
from rich.table import Table

from chompute.api.models import Workspace

console = Console()


def render_workspace_summary(workspace: Workspace) -> None:
    """Pretty-print a single workspace in the README/PRD demo format."""
    pricing = workspace.pricing
    console.print(
        f"✓ Workspace '[bold]{workspace.name}[/bold]' "
        f"({workspace.status.value}, id: [dim]{workspace.id}[/dim])"
    )
    console.print(f"  Node:         {workspace.node_id}")
    console.print(f"  Region:       {workspace.region}")
    console.print(f"  MCP endpoint: {workspace.mcp_endpoint}")
    console.print(f"  Tools:        {' · '.join(workspace.tools)}")
    console.print(
        f"  Pricing:      ${pricing.idle_rate_per_hour_usd:.2f}/hr idle · "
        f"${pricing.active_rate_per_hour_usd:.2f}/hr active"
    )


def render_workspace_table(workspaces: list[Workspace]) -> None:
    if not workspaces:
        console.print("[dim]no workspaces yet — run `chompute workspace create <name>`[/dim]")
        return
    table = Table(show_header=True, header_style="bold")
    table.add_column("name")
    table.add_column("status")
    table.add_column("node")
    table.add_column("region")
    table.add_column("id", style="dim")
    for ws in workspaces:
        table.add_row(ws.name, ws.status.value, ws.node_id, ws.region, ws.id)
    console.print(table)


def error(message: str) -> None:
    console.print(f"[red]error:[/red] {message}")
