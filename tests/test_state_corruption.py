"""Regression tests: corrupt state and config files don't crash startup."""

from __future__ import annotations

from pathlib import Path

from chompute.api.storage import WorkspaceRegistry
from chompute.cli.config import CliConfig, load, save


def test_corrupt_state_file_starts_empty(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    state.write_text("{not json", encoding="utf-8")
    registry = WorkspaceRegistry(state_path=state)
    assert registry.list() == []


def test_empty_state_file_starts_empty(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    state.write_text("", encoding="utf-8")
    registry = WorkspaceRegistry(state_path=state)
    assert registry.list() == []


def test_incompatible_records_start_empty(tmp_path: Path) -> None:
    state = tmp_path / "state.json"
    state.write_text('{"workspaces": [{"name": "x"}]}', encoding="utf-8")
    registry = WorkspaceRegistry(state_path=state)
    assert registry.list() == []


def test_corrupt_cli_config_returns_defaults(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text("garbage = [", encoding="utf-8")
    loaded = load(config_path)
    assert loaded == CliConfig()


def test_cli_config_round_trip_utf8(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    save(CliConfig(api_url="http://chompute.example.com", token="t-1"), config_path)
    loaded = load(config_path)
    assert loaded.api_url == "http://chompute.example.com"
    assert loaded.token == "t-1"
    # Ensure UTF-8 on write — explicit encoding works on Windows where the
    # platform default differs.
    assert "token" in config_path.read_text(encoding="utf-8")
