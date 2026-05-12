"""`chompute workspace ...` subcommands."""

from __future__ import annotations

import typer

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import (
    console,
    error,
    render_workspace_summary,
    render_workspace_table,
)

workspace_app = typer.Typer(help="Manage agent workspaces.", no_args_is_help=True)


def _client() -> ApiClient:
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run `chompute auth login`")
        raise typer.Exit(code=1)
    return ApiClient(cfg)


@workspace_app.command("create")
def create(
    name: str = typer.Argument(..., help="Workspace name (kebab-case)."),
    region: str | None = typer.Option(None, "--region", help="Override the default region."),
) -> None:
    client = _client()
    try:
        workspace = client.create_workspace(name=name, region=region)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    render_workspace_summary(workspace)


@workspace_app.command("list")
def list_workspaces() -> None:
    client = _client()
    try:
        workspaces = client.list_workspaces()
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    render_workspace_table(workspaces)


@workspace_app.command("start")
def start(name: str) -> None:
    client = _client()
    try:
        workspace = client.start_workspace(name)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    console.print(f"✓ workspace [bold]{name}[/bold] is now {workspace.status.value}")


@workspace_app.command("stop")
def stop(name: str) -> None:
    client = _client()
    try:
        workspace = client.stop_workspace(name)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    console.print(f"✓ workspace [bold]{name}[/bold] is now {workspace.status.value}")


@workspace_app.command("destroy")
def destroy(
    name: str,
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
) -> None:
    if not yes and not typer.confirm(f"destroy workspace '{name}'?"):
        raise typer.Exit(code=1)
    client = _client()
    try:
        client.destroy_workspace(name)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    console.print(f"✓ destroyed [bold]{name}[/bold]")
