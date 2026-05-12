"""Tests for ``chompute workspace destroy --purge``."""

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
def purge_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[int, Path]]:
    config_path = tmp_path / "config.toml"
    state_path = tmp_path / "state.json"
    workspaces_root = tmp_path / "workspaces"
    monkeypatch.setattr("chompute.cli.config.DEFAULT_CONFIG_PATH", config_path)
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "purge-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    port = 29000
    reset_registry_cache()
    with _running_api(port):
        yield port, workspaces_root


def _bootstrap(runner: CliRunner, port: int, name: str) -> None:
    api_url = f"http://127.0.0.1:{port}"
    runner.invoke(cli_app, ["auth", "login", "--api-url", api_url, "--token", "purge-token"])
    httpx.post(
        f"{api_url}/v1/nodes/register",
        json={"id": "mm-local-01", "region": "local"},
        headers={"Authorization": "Bearer purge-token"},
    ).raise_for_status()
    runner.invoke(cli_app, ["workspace", "create", name, "--region", "local"])
    runner.invoke(cli_app, ["workspace", "start", name])


@pytest.mark.e2e
def test_destroy_without_purge_leaves_dir(purge_env: tuple[int, Path]) -> None:
    port, root = purge_env
    runner = CliRunner()
    _bootstrap(runner, port, "kept")

    workspace_dir = root / "kept"
    assert workspace_dir.exists()

    result = runner.invoke(cli_app, ["workspace", "destroy", "kept", "--yes"])
    assert result.exit_code == 0
    assert "destroyed" in result.output
    assert "on-disk state remains" in result.output
    assert workspace_dir.exists()


@pytest.mark.e2e
def test_destroy_with_purge_removes_dir(purge_env: tuple[int, Path]) -> None:
    port, root = purge_env
    runner = CliRunner()
    _bootstrap(runner, port, "purged")

    workspace_dir = root / "purged"
    assert workspace_dir.exists()

    result = runner.invoke(cli_app, ["workspace", "destroy", "purged", "--yes", "--purge"])
    assert result.exit_code == 0
    assert "purged" in result.output
    assert not workspace_dir.exists()
