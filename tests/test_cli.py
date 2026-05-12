"""CLI smoke tests using Typer's CliRunner against a live API in-process."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from chompute.api.app import create_app, reset_registry_cache
from chompute.cli.main import app as cli_app
from tests.conftest import HTTPX_TEST_TIMEOUT_SECONDS, running_api


@pytest.fixture
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    config_path = tmp_path / "config.toml"
    state_path = tmp_path / "state.json"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("chompute.cli.config.DEFAULT_CONFIG_PATH", config_path)
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "ci-token")
    reset_registry_cache()
    with running_api(create_app()) as port:
        yield port


@pytest.mark.e2e
def test_full_workspace_flow(cli_env: int) -> None:
    runner = CliRunner()
    api_url = f"http://127.0.0.1:{cli_env}"

    login = runner.invoke(cli_app, ["auth", "login", "--api-url", api_url, "--token", "ci-token"])
    assert login.exit_code == 0, login.output
    assert "logged in" in login.output

    # Stand in for the node agent: register a node so workspace create has somewhere to land.
    httpx.post(
        f"{api_url}/v1/nodes/register",
        json={"id": "mm-local-01", "region": "local"},
        headers={"Authorization": "Bearer ci-token"},
        timeout=HTTPX_TEST_TIMEOUT_SECONDS,
    ).raise_for_status()

    create = runner.invoke(cli_app, ["workspace", "create", "demo", "--region", "local"])
    assert create.exit_code == 0, create.output
    assert "demo" in create.output

    listing = runner.invoke(cli_app, ["workspace", "list"])
    assert listing.exit_code == 0, listing.output
    assert "demo" in listing.output

    start = runner.invoke(cli_app, ["workspace", "start", "demo"])
    assert start.exit_code == 0, start.output
    assert "running" in start.output

    inspect = runner.invoke(cli_app, ["inspect", "demo"])
    assert inspect.exit_code == 0, inspect.output
    assert "mm-local-01" in inspect.output

    destroy = runner.invoke(cli_app, ["workspace", "destroy", "demo", "--yes"])
    assert destroy.exit_code == 0, destroy.output


def test_version_prints_value() -> None:
    runner = CliRunner()
    result = runner.invoke(cli_app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip()
