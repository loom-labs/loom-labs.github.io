"""Workspace lifecycle endpoint tests using FastAPI's TestClient."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chompute.api.app import create_app, reset_registry_cache


@pytest.fixture(autouse=True)
def isolated_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    state_file = tmp_path / "state.json"
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_file))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "test-token")
    # Route-handler tests exercise the desired-state machine only; the in-process
    # subprocess manager is covered by tests/test_ws_proxy.py end-to-end.
    monkeypatch.setenv("CHOMPUTE_API_OWNS_WORKSPACES", "false")
    reset_registry_cache()
    yield
    reset_registry_cache()


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": "Bearer test-token"}


def _register_local_node(client: TestClient, auth: dict[str, str], node_id: str = "mm-local-01"):
    return client.post(
        "/v1/nodes/register",
        json={"id": node_id, "region": "local"},
        headers=auth,
    )


def test_healthz_is_open(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "version" in body


def test_login_returns_dev_token(client: TestClient) -> None:
    response = client.post("/v1/auth/login", json={})
    assert response.status_code == 200
    assert response.json()["token"] == "test-token"


def test_workspaces_require_auth(client: TestClient) -> None:
    response = client.get("/v1/workspaces")
    assert response.status_code == 401


def test_create_without_node_returns_503(client: TestClient, auth: dict[str, str]) -> None:
    response = client.post(
        "/v1/workspaces", json={"name": "lonely", "region": "local"}, headers=auth
    )
    assert response.status_code == 503


def test_node_registration_and_heartbeat(client: TestClient, auth: dict[str, str]) -> None:
    registered = _register_local_node(client, auth)
    assert registered.status_code == 201, registered.text
    body = registered.json()
    assert body["id"] == "mm-local-01"

    heartbeat = client.post("/v1/nodes/mm-local-01/heartbeat", headers=auth)
    assert heartbeat.status_code == 200

    listed = client.get("/v1/nodes", headers=auth).json()
    assert len(listed["nodes"]) == 1


def test_create_then_list_workspace(client: TestClient, auth: dict[str, str]) -> None:
    _register_local_node(client, auth)
    payload = {"name": "research-agent", "region": "local"}
    create = client.post("/v1/workspaces", json=payload, headers=auth)
    assert create.status_code == 201, create.text
    created = create.json()
    assert created["name"] == "research-agent"
    assert created["status"] == "stopped"
    assert created["node_id"] == "mm-local-01"
    assert created["mcp_endpoint"].endswith("/research-agent/mcp")

    listed = client.get("/v1/workspaces", headers=auth).json()
    names = [w["name"] for w in listed["workspaces"]]
    assert "research-agent" in names


def test_duplicate_create_is_conflict(client: TestClient, auth: dict[str, str]) -> None:
    _register_local_node(client, auth)
    payload = {"name": "dup", "region": "local"}
    assert client.post("/v1/workspaces", json=payload, headers=auth).status_code == 201
    assert client.post("/v1/workspaces", json=payload, headers=auth).status_code == 409


def test_lifecycle_transitions(client: TestClient, auth: dict[str, str]) -> None:
    _register_local_node(client, auth)
    payload = {"name": "lifecycle", "region": "local"}
    client.post("/v1/workspaces", json=payload, headers=auth)

    # owns_workspaces=False (this fixture): start sets desired status to STARTING;
    # the node-agent reconciler is what would transition to RUNNING in production.
    started = client.post("/v1/workspaces/lifecycle/start", headers=auth).json()
    assert started["status"] == "starting"

    # Simulate the node agent reporting back.
    reported = client.post(
        "/v1/internal/workspaces/lifecycle/status",
        json={"status": "running"},
        headers=auth,
    ).json()
    assert reported["status"] == "running"

    stopped = client.post("/v1/workspaces/lifecycle/stop", headers=auth).json()
    assert stopped["status"] == "stopping"

    destroyed = client.delete("/v1/workspaces/lifecycle", headers=auth)
    assert destroyed.status_code == 204

    missing = client.get("/v1/workspaces/lifecycle", headers=auth)
    assert missing.status_code == 404


def test_invalid_name_rejected(client: TestClient, auth: dict[str, str]) -> None:
    _register_local_node(client, auth)
    response = client.post("/v1/workspaces", json={"name": "Bad Name!"}, headers=auth)
    assert response.status_code == 422


def test_heartbeat_for_unknown_node_404(client: TestClient, auth: dict[str, str]) -> None:
    response = client.post("/v1/nodes/ghost/heartbeat", headers=auth)
    assert response.status_code == 404
