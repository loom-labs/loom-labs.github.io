"""`chompute billing` — current-period usage + projected cost per workspace."""

from __future__ import annotations

import typer
from rich import box
from rich.table import Table

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import console, error, info
from chompute.cli.theme import status_badge


def show_billing() -> None:
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run [chompute.brand]chompute auth login[/chompute.brand]")
        raise typer.Exit(code=1)

    try:
        period = ApiClient(cfg).get_billing()
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc

    if not period.workspaces:
        info("no workspaces — nothing to bill yet")
        return

    table = Table(
        show_header=True,
        header_style="chompute.brand",
        title="[chompute.brand]✦ current billing period[/chompute.brand]",
        title_justify="left",
        box=box.SIMPLE,
        pad_edge=False,
    )
    table.add_column("workspace")
    table.add_column("status")
    table.add_column("idle hr", justify="right")
    table.add_column("active hr", justify="right")
    table.add_column("idle $", justify="right", style="chompute.cost")
    table.add_column("active $", justify="right", style="chompute.cost")
    table.add_column("total $", justify="right", style="chompute.cost")
    table.add_column("projected /mo", justify="right", style="chompute.cost")
    for u in period.workspaces:
        table.add_row(
            u.name,
            status_badge(u.status.value),
            f"{u.idle_seconds / 3600.0:.2f}",
            f"{u.active_seconds / 3600.0:.2f}",
            f"${u.idle_cost_usd:.2f}",
            f"${u.active_cost_usd:.2f}",
            f"${u.total_cost_usd:.2f}",
            f"${u.projected_monthly_cost_usd:.2f}",
        )
    console.print(table)
    console.print(f"grand total: [chompute.cost]${period.grand_total_usd:.2f}[/chompute.cost]")
