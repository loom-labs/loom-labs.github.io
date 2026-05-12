"""`chompute auth ...` subcommands."""

from __future__ import annotations

import typer

from chompute.cli import config as cli_config
from chompute.cli.client import ApiClient, ApiError
from chompute.cli.render import console, error, info, success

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
    with console.status(
        f"[chompute.brand]authenticating to[/chompute.brand] [chompute.path]{api_url}[/chompute.path]",
        spinner="dots",
    ):
        try:
            response = client.login(token=token)
        except ApiError as exc:
            error(str(exc))
            raise typer.Exit(code=1) from exc

    final = cli_config.CliConfig(api_url=api_url, token=response.token)
    cli_config.save(final)
    success(f"logged in to [chompute.path]{final.api_url}[/chompute.path]")
    if existing.token:
        info("replaced previous token")


@auth_app.command("status")
def status() -> None:
    """Show whether the CLI has stored credentials."""
    cfg = cli_config.load()
    if cfg.is_authenticated:
        success(f"authenticated at [chompute.path]{cfg.api_url}[/chompute.path]")
    else:
        console.print(
            f"[chompute.warn]not logged in[/chompute.warn] "
            f"[chompute.dim](api: {cfg.api_url})[/chompute.dim]"
        )


@auth_app.command("logout")
def logout() -> None:
    """Remove the stored token from the local config."""
    cli_config.clear()
    success("logged out")
