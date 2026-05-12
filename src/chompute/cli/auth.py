"""`chompute auth ...` subcommands."""

from __future__ import annotations

import typer

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import console, error

auth_app = typer.Typer(help="Authenticate the CLI against a Chompute API.", no_args_is_help=True)


@auth_app.command("login")
def login(
    api_url: str = typer.Option(cli_config.DEFAULT_API_URL, "--api-url"),
    token: str | None = typer.Option(
        None,
        "--token",
        help="Use this token verbatim instead of calling the login endpoint.",
    ),
) -> None:
    """Store API URL + token in ``~/.chompute/config.toml``."""
    existing = cli_config.load()
    pending = cli_config.CliConfig(api_url=api_url, token=token)
    client = ApiClient(pending if token else cli_config.CliConfig(api_url=api_url))
    try:
        response = client.login(token=token)
    except ApiError as exc:
        error(str(exc))
        raise typer.Exit(code=1) from exc

    final = cli_config.CliConfig(api_url=api_url, token=response.token)
    cli_config.save(final)
    console.print(
        f"✓ logged in to [bold]{final.api_url}[/bold]"
        + (" (replaced previous token)" if existing.token else "")
    )


@auth_app.command("status")
def status() -> None:
    """Show whether the CLI has stored credentials."""
    cfg = cli_config.load()
    if cfg.is_authenticated:
        console.print(f"✓ authenticated at [bold]{cfg.api_url}[/bold]")
    else:
        console.print(f"[yellow]not logged in[/yellow] (api: {cfg.api_url})")


@auth_app.command("logout")
def logout() -> None:
    """Remove the stored token from the local config."""
    cli_config.clear()
    console.print("✓ logged out")
