"""CLI smoke tests using Typer's CliRunner against a live API in-process."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from typer.testing import CliRunner

from chompute.api.app import create_app, reset_registry_cache
from chompute.cli.main import app as cli_app


@contextmanager
def _running_api(port: int) -> Iterator[None]:
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        try:
            httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1.0)
            break
        except httpx.HTTPError:
            time.sleep(0.05)
    try:
        yield
    finally:
        server.should_exit = True
        thread.join(timeout=2)


@pytest.fixture
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    config_path = tmp_path / "config.toml"
    state_path = tmp_path / "state.json"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("chompute.cli.config.DEFAULT_CONFIG_PATH", config_path)
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "ci-token")
    port = 28765
    reset_registry_cache()
    with _running_api(port):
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
        timeout=2.0,
    ).raise_for_status()

    create = runner.invoke(cli_app, ["workspace", "create", "demo", "--region", "local"])
    assert create.exit_code == 0, create.output
    assert "demo" in create.output

    listing = runner.invoke(cli_app, ["workspace", "list"])
    assert listing.exit_code == 0
    assert "demo" in listing.output

    start = runner.invoke(cli_app, ["workspace", "start", "demo"])
    assert start.exit_code == 0
    assert "starting" in start.output

    inspect = runner.invoke(cli_app, ["inspect", "demo"])
    assert inspect.exit_code == 0
    assert "mm-local-01" in inspect.output

    destroy = runner.invoke(cli_app, ["workspace", "destroy", "demo", "--yes"])
    assert destroy.exit_code == 0


def test_version_prints_value() -> None:
    runner = CliRunner()
    result = runner.invoke(cli_app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip()
