"""Tests for `chompute mcp config`."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import typer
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


def _bootstrap(port: int) -> CliRunner:
    """Auth + register the local node + create the ``demo`` workspace."""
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
    return runner


@pytest.mark.e2e
def test_mcp_config_writes_project_scoped_entry_under_claude_json(
    mcp_env: tuple[int, Path],
) -> None:
    """Entry lands under ``projects.<dir>.mcpServers['chompute-<name>']`` — the
    same shape ``claude mcp add`` produces with default ``local`` scope."""
    port, tmp_path = mcp_env
    runner = _bootstrap(port)

    target = tmp_path / "claude.json"
    project = tmp_path / "myproject"
    project.mkdir()

    result = runner.invoke(
        cli_app,
        [
            "mcp",
            "config",
            "demo",
            "--client",
            "claude-code",
            "--config-path",
            str(target),
            "--project-dir",
            str(project),
        ],
    )
    assert result.exit_code == 0, result.output

    payload = json.loads(target.read_text())
    project_key = str(project.resolve())
    entry = payload["projects"][project_key]["mcpServers"]["chompute-demo"]
    assert entry["type"] == "stdio"
    assert entry["command"] == sys.executable
    assert entry["args"] == ["-m", "chompute.cli.main", "mcp", "connect", "demo"]
    assert entry["env"] == {}


@pytest.mark.e2e
def test_mcp_config_preserves_existing_project_state(
    mcp_env: tuple[int, Path],
) -> None:
    """Other projects + sibling fields under the target project must not be lost."""
    port, tmp_path = mcp_env
    runner = _bootstrap(port)

    target = tmp_path / "claude.json"
    project = tmp_path / "myproject"
    project.mkdir()
    project_key = str(project.resolve())
    other_project_key = str((tmp_path / "another").resolve())

    target.write_text(
        json.dumps(
            {
                "projects": {
                    other_project_key: {
                        "mcpServers": {"keep-me": {"type": "stdio", "command": "x"}},
                    },
                    project_key: {
                        "allowedTools": ["alpha"],
                        "mcpServers": {
                            "existing-server": {"type": "stdio", "command": "y"},
                        },
                    },
                },
                "unrelatedTopLevel": True,
            }
        )
    )

    result = runner.invoke(
        cli_app,
        [
            "mcp",
            "config",
            "demo",
            "--config-path",
            str(target),
            "--project-dir",
            str(project),
        ],
    )
    assert result.exit_code == 0, result.output

    payload = json.loads(target.read_text())
    assert payload["unrelatedTopLevel"] is True
    assert payload["projects"][other_project_key]["mcpServers"]["keep-me"]["command"] == "x"

    our_project = payload["projects"][project_key]
    assert our_project["allowedTools"] == ["alpha"]
    assert our_project["mcpServers"]["existing-server"]["command"] == "y"
    assert our_project["mcpServers"]["chompute-demo"]["args"][-1] == "demo"


@pytest.mark.e2e
def test_mcp_config_refuses_invalid_json_destination(
    mcp_env: tuple[int, Path],
) -> None:
    port, tmp_path = mcp_env
    runner = _bootstrap(port)

    target = tmp_path / "claude.json"
    target.write_text("{ this is not json")

    result = runner.invoke(
        cli_app,
        ["mcp", "config", "demo", "--config-path", str(target)],
    )
    assert result.exit_code == 1
    assert "invalid JSON" in result.output


@pytest.mark.e2e
def test_mcp_config_refuses_non_utf8_destination(
    mcp_env: tuple[int, Path],
) -> None:
    """A non-UTF-8 ``~/.claude.json`` errors out cleanly instead of crashing."""
    port, tmp_path = mcp_env
    runner = _bootstrap(port)

    target = tmp_path / "claude.json"
    target.write_bytes(b"\xff\xfe\xfd")  # invalid UTF-8

    result = runner.invoke(
        cli_app,
        ["mcp", "config", "demo", "--config-path", str(target)],
    )
    assert result.exit_code == 1
    assert "UTF-8" in result.output


@pytest.mark.parametrize(
    "shape_template",
    [
        '{"projects": ["not", "a", "dict"]}',
        '{"projects": {"PROJECT_KEY": "not-a-dict"}}',
        '{"projects": {"PROJECT_KEY": {"mcpServers": []}}}',
    ],
    ids=("projects-is-list", "project-block-is-string", "mcpServers-is-list"),
)
@pytest.mark.e2e
def test_mcp_config_refuses_corrupt_branches(
    mcp_env: tuple[int, Path], shape_template: str
) -> None:
    """Each branch of the path is type-checked before we ``.setdefault`` into it."""
    port, tmp_path = mcp_env
    runner = _bootstrap(port)

    target = tmp_path / "claude.json"
    project = tmp_path / "myproject"
    project.mkdir()
    target.write_text(shape_template.replace("PROJECT_KEY", str(project.resolve())))

    result = runner.invoke(
        cli_app,
        [
            "mcp",
            "config",
            "demo",
            "--config-path",
            str(target),
            "--project-dir",
            str(project),
        ],
    )
    assert result.exit_code == 1
    assert "unexpected shape" in result.output


@pytest.mark.e2e
def test_mcp_config_refuses_interpreter_without_chompute(
    mcp_env: tuple[int, Path],
) -> None:
    """A broken interpreter must be caught before the entry is written."""
    port, tmp_path = mcp_env
    runner = _bootstrap(port)

    target = tmp_path / "claude.json"

    fake_failure = subprocess.CalledProcessError(
        returncode=1, cmd=["python", "-c", "import chompute"], stderr=b"ModuleNotFoundError"
    )
    with patch("chompute.cli.mcp.subprocess.run", side_effect=fake_failure):
        result = runner.invoke(
            cli_app,
            ["mcp", "config", "demo", "--config-path", str(target)],
        )

    assert result.exit_code == 1
    assert "cannot import chompute" in result.output
    assert not target.exists(), "should not write a broken entry"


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


def test_coerce_path_normalises_typer_option_info_defaults() -> None:
    """Calling ``write_mcp_config`` programmatically lets the Typer ``OptionInfo``
    default leak through. ``_coerce_path`` treats anything that isn't a real
    ``Path`` as ``None`` so the fallback paths kick in correctly."""
    from chompute.cli.mcp import _coerce_path

    sentinel = typer.Option(None, "--example")  # what Typer leaves as the default
    assert _coerce_path(sentinel) is None
    assert _coerce_path(None) is None
    assert _coerce_path("not-a-path") is None  # type: ignore[arg-type]
    real = Path("/tmp/example.json")
    assert _coerce_path(real) is real
