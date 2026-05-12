"""Shared rich rendering helpers for CLI output.

Every command writes through :data:`console` (the single themed Console) so
the visual identity stays consistent. Workspace summaries render as Rich
panels and tables; status uses themed badges (``● running``, ``◐ starting``).
"""

from __future__ import annotations

from rich import box
from rich.panel import Panel
from rich.table import Table

from chompute.api.models import Workspace
from chompute.cli.theme import CONSOLE, status_badge

# Backwards-compatible alias so existing modules can keep importing ``console``.
console = CONSOLE


def _workspace_panel_body(workspace: Workspace) -> str:
    pricing = workspace.pricing
    pricing_line = (
        f"[chompute.cost]${pricing.idle_rate_per_hour_usd:.2f}/hr[/chompute.cost] idle · "
        f"[chompute.cost]${pricing.active_rate_per_hour_usd:.2f}/hr[/chompute.cost] active"
    )
    egress_line = (
        "[chompute.warn]unrestricted[/chompute.warn] (default)"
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
        f"[chompute.dim]pricing[/chompute.dim]       {pricing_line}",
        f"[chompute.dim]egress[/chompute.dim]        {egress_line}",
    ]
    return "\n".join(lines)


def render_workspace_summary(workspace: Workspace) -> None:
    """Render a workspace as a Rich panel — used after create / inspect."""
    panel = Panel(
        _workspace_panel_body(workspace),
        title=f"[chompute.brand]✦ workspace[/chompute.brand] [bold]{workspace.name}[/bold]",
        title_align="left",
        border_style="chompute.brand",
        box=box.ROUNDED,
        padding=(0, 1),
    )
    console.print(panel)


def render_workspace_table(workspaces: list[Workspace]) -> None:
    if not workspaces:
        console.print(
            "[chompute.dim]no workspaces yet — run "
            "[chompute.brand]chompute workspace create <name>[/chompute.brand][/chompute.dim]"
        )
        return
    table = Table(
        show_header=True,
        header_style="chompute.brand",
        box=box.SIMPLE,
        pad_edge=False,
    )
    table.add_column("name")
    table.add_column("status")
    table.add_column("node")
    table.add_column("region")
    table.add_column("id", style="chompute.dim")
    for ws in workspaces:
        table.add_row(
            ws.name,
            status_badge(ws.status.value),
            f"[chompute.metric]{ws.node_id}[/chompute.metric]",
            ws.region,
            ws.id,
        )
    console.print(table)


def success(message: str) -> None:
    """Render a `✓ ...` success line with the brand check mark colour."""
    console.print(f"[chompute.success]✓[/chompute.success] {message}")


def info(message: str) -> None:
    """Render an info/note line in the dim accent colour."""
    console.print(f"[chompute.dim]→[/chompute.dim] {message}")


def warn(message: str) -> None:
    console.print(f"[chompute.warn]![/chompute.warn] {message}")


def error(message: str) -> None:
    console.print(f"[chompute.error]✕ error:[/chompute.error] {message}")
