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
    render_workspace_summary,
    render_workspace_table,
)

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
        error("not authenticated — run `chompute auth login`")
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
    client = _client()
    try:
        workspace = client.create_workspace(
            name=name, region=region, egress_allowlist=list(allow) if allow else None
        )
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


@workspace_app.command("snapshot")
def snapshot(
    name: str = typer.Argument(..., help="Workspace name."),
    tag: str = typer.Argument(..., help="Snapshot tag (kebab-case)."),
) -> None:
    """Snapshot a stopped workspace's disk + memory.db."""
    client = _client()
    try:
        snap = client.snapshot_workspace(name, tag)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    console.print(
        f"✓ snapshot [bold]{tag}[/bold] of {snap.workspace_name} "
        f"({snap.size_bytes / 1024:.1f} KB, sha256={snap.sha256[:12]}...)"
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
        console.print(f"[dim]no snapshots yet for {name}[/dim]")
        return
    for tag in tags:
        console.print(tag)


@workspace_app.command("restore")
def restore(
    name: str = typer.Argument(..., help="Workspace name."),
    tag: str = typer.Argument(..., help="Snapshot tag."),
) -> None:
    """Restore a snapshot over the workspace's disk + memory.db."""
    client = _client()
    try:
        client.restore_workspace(name, tag)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc
    console.print(f"✓ restored [bold]{name}[/bold] from snapshot '{tag}'")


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
            console.print(f"✓ destroyed [bold]{name}[/bold] and purged {workspace_dir}")
        else:
            console.print(f"✓ destroyed [bold]{name}[/bold] (no on-disk dir to purge)")
        return

    console.print(f"✓ destroyed [bold]{name}[/bold]")
    if workspace_dir.exists():
        console.print(
            f"  [dim]on-disk state remains at {workspace_dir} "
            f"— rerun with --purge or `rm -rf` it manually[/dim]"
        )
