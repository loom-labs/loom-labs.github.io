"""End-to-end tests for the stdio↔WSS bridge.

Spawn ``chompute mcp connect`` as a real subprocess (the exact path Claude
Code uses), write JSON-RPC on its stdin, read JSON-RPC on its stdout.
Covers the single-frame round-trip plus a back-to-back session check that
guards the orphan-reader regression in :mod:`chompute.api.subprocess_manager`.
"""

from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import tomli_w

from chompute.api.app import create_app, reset_registry_cache
from tests.conftest import HTTPX_TEST_TIMEOUT_SECONDS, running_api

# Bridge spawn + first response should land well under 10s even on a cold
# import. Keep this generous so CI noise doesn't introduce flake.
_BRIDGE_RESPONSE_TIMEOUT_SECONDS = 15.0


@pytest.fixture
def bridge_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str, Path]]:
    """Yield ``(api_url, token, fake_home)`` for a started ``demo`` workspace.

    ``fake_home`` is the throwaway ``HOME`` the bridge subprocess uses to
    locate its auth config, so the test never touches the developer's real
    ``~/.chompute/``.
    """
    state_path = tmp_path / "state.json"
    workspaces_root = tmp_path / "workspaces"
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "bridge-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    reset_registry_cache()
    with running_api(create_app()) as port:
        api_url = f"http://127.0.0.1:{port}"
        headers = {"Authorization": "Bearer bridge-token"}
        httpx.post(
            f"{api_url}/v1/nodes/register",
            json={"id": "mm-local-01", "region": "local"},
            headers=headers,
            timeout=HTTPX_TEST_TIMEOUT_SECONDS,
        ).raise_for_status()
        httpx.post(
            f"{api_url}/v1/workspaces",
            json={"name": "demo", "region": "local"},
            headers=headers,
            timeout=HTTPX_TEST_TIMEOUT_SECONDS,
        ).raise_for_status()
        httpx.post(
            f"{api_url}/v1/workspaces/demo/start",
            headers=headers,
            timeout=HTTPX_TEST_TIMEOUT_SECONDS,
        ).raise_for_status()
        yield api_url, "bridge-token", fake_home


def _write_bridge_config(fake_home: Path, api_url: str, token: str) -> None:
    """Persist auth state at ``$HOME/.chompute/config.toml`` for the bridge."""
    config_dir = fake_home / ".chompute"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "config.toml").write_bytes(
        tomli_w.dumps({"auth": {"api_url": api_url, "token": token}}).encode("utf-8")
    )


def _spawn_bridge(fake_home: Path) -> subprocess.Popen[bytes]:
    """Launch ``chompute mcp connect demo`` exactly as Claude Code would (piped, no TTY)."""
    env = os.environ.copy()
    env["HOME"] = str(fake_home)
    env["CHOMPUTE_BRIDGE_DEBUG"] = "1"
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "chompute.cli.main",
            "mcp",
            "connect",
            "demo",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        bufsize=0,
    )


def _exchange_initialize(proc: subprocess.Popen[bytes]) -> dict[str, object]:
    """Send JSON-RPC ``initialize`` and return the bridge's first stdout line."""
    assert proc.stdin is not None and proc.stdout is not None
    payload = (
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 0,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"},
            }
        )
        + "\n"
    )
    proc.stdin.write(payload.encode("utf-8"))
    proc.stdin.flush()

    deadline = time.monotonic() + _BRIDGE_RESPONSE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            raise RuntimeError(f"bridge exited before responding. stderr:\n{stderr}")
        # ``select`` so a hung-but-alive bridge respects the wall-clock deadline
        # rather than blocking forever inside ``readline``.
        ready, _, _ = select.select([proc.stdout], [], [], 0.25)
        if ready:
            line = proc.stdout.readline()
            if line:
                parsed: dict[str, object] = json.loads(line)
                return parsed
    stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    raise TimeoutError(
        f"bridge did not respond within {_BRIDGE_RESPONSE_TIMEOUT_SECONDS}s. "
        f"stderr trace:\n{stderr}"
    )


@pytest.mark.e2e
def test_bridge_round_trips_initialize_to_stdout(
    bridge_env: tuple[str, str, Path],
) -> None:
    """Bridge spawned as a real subprocess must answer ``initialize`` on stdout."""
    api_url, token, fake_home = bridge_env
    _write_bridge_config(fake_home, api_url, token)

    proc = _spawn_bridge(fake_home)
    try:
        response = _exchange_initialize(proc)
        assert response["jsonrpc"] == "2.0"
        assert response["id"] == 0
        result = response.get("result", {})
        assert isinstance(result, dict)
        server_info = result.get("serverInfo", {})
        assert server_info.get("name") == "chompute:demo"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


@pytest.mark.e2e
def test_bridge_handles_back_to_back_sessions(
    bridge_env: tuple[str, str, Path],
) -> None:
    """Sequential bridge sessions must both round-trip — guards the orphan-reader fix."""
    api_url, token, fake_home = bridge_env
    _write_bridge_config(fake_home, api_url, token)

    server_names: list[str] = []
    for _ in range(2):
        proc = _spawn_bridge(fake_home)
        try:
            response = _exchange_initialize(proc)
            server_names.append(response["result"]["serverInfo"]["name"])  # type: ignore[index]
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    assert server_names == ["chompute:demo", "chompute:demo"]
