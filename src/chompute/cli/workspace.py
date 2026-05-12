"""`chompute workspace ...` subcommands."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import typer

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import (
    console,
    error,
    info,
    render_workspace_summary,
    render_workspace_table,
    success,
)
from chompute.cli.theme import status_badge

workspace_app = typer.Typer(help="Manage agent workspaces.", no_args_is_help=True)


def _default_workspaces_root() -> Path:
    """Mirror the API's default — used by ``--purge`` to find the on-disk dir."""
    env = os.environ.get("CHOMPUTE_API_WORKSPACES_ROOT")
    if env:
        return Path(env)
    return Path.home() / ".chompute" / "workspaces"


def _client() -> ApiClient:
    cfg = cli_config.load()
    if not cfg.is_authenticated:
        error("not authenticated — run [chompute.brand]chompute auth login[/chompute.brand]")
        raise typer.Exit(code=1)
    return ApiClient(cfg)


@workspace_app.command("create")
def create(
    name: str = typer.Argument(..., help="Workspace name (kebab-case)."),
    region: str | None = typer.Option(None, "--region", help="Override the default region."),
    allow: list[str] = typer.Option(
        [],
        "--allow",
        help="Host (or '*.example.com') the workspace may reach. Repeat to add more. "
        "Empty list = unrestricted.",
    ),
) -> None:
    """Provision a new workspace on the next available node."""
    client = _client()
    with console.status(
        f"[chompute.brand]allocating workspace[/chompute.brand] [bold]{name}[/bold]",
        spinner="dots",
    ):
        try:
            workspace = client.create_workspace(
                name=name, region=region, egress_allowlist=list(allow) if allow else None
            )
        except ApiError as exc:
            error(str(exc))
            raise typer.Exit(code=1) from exc
    success(f"workspace [bold]{workspace.name}[/bold] created")
    render_workspace_summary(workspace)


@workspace_app.command("list")
def list_workspaces() -> None:
    """List every workspace under this account."""
    client = _client()
    try:
        workspaces = client.list_workspaces()
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    render_workspace_table(workspaces)


@workspace_app.command("start")
def start(name: str) -> None:
    """Start a stopped workspace (spawns the MCP subprocess)."""
    client = _client()
    with console.status(
        f"[chompute.brand]starting workspace[/chompute.brand] [bold]{name}[/bold]",
        spinner="dots",
    ):
        try:
            workspace = client.start_workspace(name)
        except ApiError as exc:
            error(str(exc))
            raise typer.Exit(code=1) from exc
    success(f"workspace [bold]{name}[/bold] is now {status_badge(workspace.status.value)}")


@workspace_app.command("stop")
def stop(name: str) -> None:
    """Stop a running workspace (terminates the MCP subprocess)."""
    client = _client()
    with console.status(
        f"[chompute.brand]stopping workspace[/chompute.brand] [bold]{name}[/bold]",
        spinner="dots",
    ):
        try:
            workspace = client.stop_workspace(name)
        except ApiError as exc:
            error(str(exc))
            raise typer.Exit(code=1) from exc
    success(f"workspace [bold]{name}[/bold] is now {status_badge(workspace.status.value)}")


@workspace_app.command("snapshot")
def snapshot(
    name: str = typer.Argument(..., help="Workspace name."),
    tag: str = typer.Argument(..., help="Snapshot tag (kebab-case)."),
) -> None:
    """Snapshot a stopped workspace's disk + memory.db."""
    client = _client()
    with console.status(
        f"[chompute.brand]snapshotting[/chompute.brand] [bold]{name}[/bold] → "
        f"[chompute.path]{tag}[/chompute.path]",
        spinner="dots",
    ):
        try:
            snap = client.snapshot_workspace(name, tag)
        except ApiError as exc:
            error(str(exc))
            raise typer.Exit(code=1) from exc
    success(
        f"snapshot [bold]{tag}[/bold] of {snap.workspace_name} — "
        f"[chompute.metric]{snap.size_bytes / 1024:.1f} KB[/chompute.metric] "
        f"[chompute.dim](sha256={snap.sha256[:12]}…)[/chompute.dim]"
    )


@workspace_app.command("snapshots")
def list_snapshots_cmd(name: str = typer.Argument(..., help="Workspace name.")) -> None:
    """List snapshot tags for a workspace."""
    client = _client()
    try:
        tags = client.list_snapshots(name)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    if not tags:
        info(f"no snapshots yet for [bold]{name}[/bold]")
        return
    for tag in tags:
        console.print(f"  [chompute.path]{tag}[/chompute.path]")


@workspace_app.command("restore")
def restore(
    name: str = typer.Argument(..., help="Workspace name."),
    tag: str = typer.Argument(..., help="Snapshot tag."),
) -> None:
    """Restore a snapshot over the workspace's disk + memory.db."""
    client = _client()
    with console.status(
        f"[chompute.brand]restoring[/chompute.brand] [bold]{name}[/bold] from "
        f"[chompute.path]{tag}[/chompute.path]",
        spinner="dots",
    ):
        try:
            client.restore_workspace(name, tag)
        except ApiError as exc:
            error(str(exc))
            raise typer.Exit(code=1) from exc
    success(f"restored [bold]{name}[/bold] from snapshot [chompute.path]{tag}[/chompute.path]")


@workspace_app.command("destroy")
def destroy(
    name: str,
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    purge: bool = typer.Option(
        False,
        "--purge",
        help="Also remove the workspace's on-disk directory (irreversible).",
    ),
) -> None:
    """Tear down a workspace. ``--purge`` also removes its on-disk state."""
    if not yes and not typer.confirm(f"destroy workspace '{name}'?"):
        raise typer.Exit(code=1)
    if (
        purge
        and not yes
        and not typer.confirm(f"--purge will rm -rf the on-disk dir for '{name}'. continue?")
    ):
        raise typer.Exit(code=1)

    client = _client()
    try:
        client.destroy_workspace(name)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc

    workspace_dir = _default_workspaces_root() / name
    if purge:
        if workspace_dir.exists():
            shutil.rmtree(workspace_dir)
            success(
                f"destroyed [bold]{name}[/bold] and purged "
                f"[chompute.path]{workspace_dir}[/chompute.path]"
            )
        else:
            success(f"destroyed [bold]{name}[/bold] [chompute.dim](no on-disk dir)[/chompute.dim]")
        return

    success(f"destroyed [bold]{name}[/bold]")
    if workspace_dir.exists():
        info(
            f"on-disk state remains at [chompute.path]{workspace_dir}[/chompute.path] — "
            f"rerun with [chompute.brand]--purge[/chompute.brand] or rm -rf it"
        )
