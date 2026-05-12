"""End-to-end test: WebSocket client speaks JSON-RPC to a workspace's MCP server."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from websockets.sync.client import connect

from chompute.api.app import create_app, reset_registry_cache
from tests.conftest import HTTPX_TEST_TIMEOUT_SECONDS, running_api


@pytest.fixture
def ws_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str]]:
    state_path = tmp_path / "state.json"
    workspaces_root = tmp_path / "workspaces"
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "ws-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    reset_registry_cache()
    with running_api(create_app()) as port:
        api_url = f"http://127.0.0.1:{port}"
        # Register a node + create + start a workspace via the HTTP API.
        headers = {"Authorization": "Bearer ws-token"}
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
        yield api_url, "ws-token"


@pytest.mark.e2e
def test_ws_proxy_initialize_round_trip(ws_env: tuple[str, str]) -> None:
    api_url, token = ws_env
    ws_url = api_url.replace("http://", "ws://") + "/v1/workspaces/demo/mcp"

    with connect(ws_url, additional_headers={"Authorization": f"Bearer {token}"}) as ws:
        ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))
        response = json.loads(ws.recv())
        assert response["id"] == 1
        assert response["result"]["serverInfo"]["name"] == "chompute:demo"


@pytest.mark.e2e
def test_ws_proxy_filesystem_round_trip(ws_env: tuple[str, str]) -> None:
    api_url, token = ws_env
    ws_url = api_url.replace("http://", "ws://") + "/v1/workspaces/demo/mcp"

    with connect(ws_url, additional_headers={"Authorization": f"Bearer {token}"}) as ws:
        ws.send(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "filesystem.write",
                        "arguments": {"path": "hello.txt", "content": "world"},
                    },
                }
            )
        )
        assert json.loads(ws.recv())["result"]["content"] == {"ok": True}

        ws.send(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "filesystem.read",
                        "arguments": {"path": "hello.txt"},
                    },
                }
            )
        )
        assert json.loads(ws.recv())["result"]["content"] == "world"


@pytest.mark.e2e
def test_ws_proxy_rejects_bad_token(ws_env: tuple[str, str]) -> None:
    api_url, _ = ws_env
    ws_url = api_url.replace("http://", "ws://") + "/v1/workspaces/demo/mcp"

    from websockets.exceptions import InvalidStatus

    with pytest.raises(InvalidStatus):
        connect(ws_url, additional_headers={"Authorization": "Bearer wrong"})
