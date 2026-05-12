"""Top-level Typer app — the ``chompute`` console entry point."""

from __future__ import annotations

import typer

from chompute import __version__
from chompute.cli.agent import agent_app
from chompute.cli.auth import auth_app
from chompute.cli.billing import show_billing
from chompute.cli.inspect import inspect_workspace
from chompute.cli.mcp import mcp_app
from chompute.cli.workspace import workspace_app

app = typer.Typer(
    help="Chompute — hosted persistent AI agent workspaces.",
    no_args_is_help=True,
    add_completion=False,
)
app.add_typer(auth_app, name="auth")
app.add_typer(workspace_app, name="workspace")
app.add_typer(mcp_app, name="mcp")
app.add_typer(agent_app, name="agent")


@app.command("mcp-config")
def mcp_config_shortcut(
    name: str = typer.Argument(..., help="Workspace name to configure."),
    client: str = typer.Option("claude-code", "--client", help="Client to target."),
) -> None:
    """Shortcut for ``chompute mcp config``."""
    from chompute.cli.mcp import write_mcp_config

    write_mcp_config(name=name, client=client, config_path=None)


@app.command("inspect")
def inspect(name: str = typer.Argument(..., help="Workspace name.")) -> None:
    """Show full workspace state and projected monthly cost."""
    inspect_workspace(name)


@app.command("billing")
def billing() -> None:
    """Show current-period usage and projected cost across all workspaces."""
    show_billing()


@app.command("version")
def version() -> None:
    """Print the chompute version."""
    typer.echo(__version__)


if __name__ == "__main__":
    app()
