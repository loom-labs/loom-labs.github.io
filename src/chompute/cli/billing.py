"""`chompute billing` — current-period usage + projected cost per workspace."""

from __future__ import annotations

import httpx
import typer
from rich.table import Table

from chompute.api.models import BillingPeriodResponse
from chompute.cli import config as cli_config
from chompute.cli.client import ApiError
from chompute.cli.render import console, error


def show_billing() -> None:
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run `chompute auth login`")
        raise typer.Exit(code=1)

    url = f"{cfg.api_url.rstrip('/')}/v1/billing"
    try:
        response = httpx.get(
            url,
            headers={"Authorization": f"Bearer {cfg.token}"},
            timeout=10.0,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ApiError(getattr(exc.response, "status_code", 0), str(exc)) from exc

    period = BillingPeriodResponse.model_validate(response.json())

    if not period.workspaces:
        console.print("[dim]no workspaces — nothing to bill yet[/dim]")
        return

    table = Table(show_header=True, header_style="bold", title="current period")
    table.add_column("workspace")
    table.add_column("status")
    table.add_column("idle hr", justify="right")
    table.add_column("active hr", justify="right")
    table.add_column("idle $", justify="right")
    table.add_column("active $", justify="right")
    table.add_column("total $", justify="right")
    table.add_column("projected /mo", justify="right")
    for u in period.workspaces:
        table.add_row(
            u.name,
            u.status.value,
            f"{u.idle_seconds / 3600.0:.2f}",
            f"{u.active_seconds / 3600.0:.2f}",
            f"${u.idle_cost_usd:.2f}",
            f"${u.active_cost_usd:.2f}",
            f"${u.total_cost_usd:.2f}",
            f"${u.projected_monthly_cost_usd:.2f}",
        )
    console.print(table)
    console.print(f"grand total: [bold]${period.grand_total_usd:.2f}[/bold]")
