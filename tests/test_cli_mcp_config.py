"""Tests for `chompute mcp config`."""

from __future__ import annotations

import json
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
def mcp_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[int, Path]]:
    config_path = tmp_path / "config.toml"
    state_path = tmp_path / "state.json"
    workspaces_root = tmp_path / "workspaces"
    monkeypatch.setattr("chompute.cli.config.DEFAULT_CONFIG_PATH", config_path)
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "mcp-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    port = 28900
    reset_registry_cache()
    with _running_api(port):
        yield port, tmp_path


@pytest.mark.e2e
def test_mcp_config_writes_claude_code_entry(mcp_env: tuple[int, Path]) -> None:
    port, tmp_path = mcp_env
    api_url = f"http://127.0.0.1:{port}"
    runner = CliRunner()

    runner.invoke(cli_app, ["auth", "login", "--api-url", api_url, "--token", "mcp-token"])
    httpx.post(
        f"{api_url}/v1/nodes/register",
        json={"id": "mm-local-01", "region": "local"},
        headers={"Authorization": "Bearer mcp-token"},
    ).raise_for_status()
    runner.invoke(cli_app, ["workspace", "create", "demo", "--region", "local"])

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

    runner.invoke(cli_app, ["auth", "login", "--api-url", api_url, "--token", "mcp-token"])
    result = runner.invoke(cli_app, ["mcp", "config", "demo", "--client", "cursor"])
    assert result.exit_code == 1
    assert "unsupported" in result.output
