"""Tests for `chompute mcp config`."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from chompute.api.app import create_app, reset_registry_cache
from chompute.cli.main import app as cli_app
from tests.conftest import HTTPX_TEST_TIMEOUT_SECONDS, running_api


@pytest.fixture
def mcp_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[int, Path]]:
    config_path = tmp_path / "config.toml"
    state_path = tmp_path / "state.json"
    workspaces_root = tmp_path / "workspaces"
    monkeypatch.setattr("chompute.cli.config.DEFAULT_CONFIG_PATH", config_path)
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "mcp-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    reset_registry_cache()
    with running_api(create_app()) as port:
        yield port, tmp_path


@pytest.mark.e2e
def test_mcp_config_writes_claude_code_entry(mcp_env: tuple[int, Path]) -> None:
    port, tmp_path = mcp_env
    api_url = f"http://127.0.0.1:{port}"
    runner = CliRunner()

    login = runner.invoke(cli_app, ["auth", "login", "--api-url", api_url, "--token", "mcp-token"])
    assert login.exit_code == 0, login.output

    httpx.post(
        f"{api_url}/v1/nodes/register",
        json={"id": "mm-local-01", "region": "local"},
        headers={"Authorization": "Bearer mcp-token"},
        timeout=HTTPX_TEST_TIMEOUT_SECONDS,
    ).raise_for_status()

    create = runner.invoke(cli_app, ["workspace", "create", "demo", "--region", "local"])
    assert create.exit_code == 0, create.output

    target = tmp_path / "claude-code-config.json"
    result = runner.invoke(
        cli_app,
        ["mcp", "config", "demo", "--client", "claude-code", "--config-path", str(target)],
    )
    assert result.exit_code == 0, result.output

    payload = json.loads(target.read_text())
    entry = payload["mcpServers"]["chompute:demo"]
    assert entry["type"] == "stdio"
    assert "chompute.cli.main" in entry["args"]
    assert "demo" in entry["args"]


@pytest.mark.e2e
def test_mcp_config_unsupported_client(mcp_env: tuple[int, Path]) -> None:
    port, _ = mcp_env
    api_url = f"http://127.0.0.1:{port}"
    runner = CliRunner()

    login = runner.invoke(cli_app, ["auth", "login", "--api-url", api_url, "--token", "mcp-token"])
    assert login.exit_code == 0, login.output

    result = runner.invoke(cli_app, ["mcp", "config", "demo", "--client", "cursor"])
    assert result.exit_code == 1
    assert "unsupported" in result.output
