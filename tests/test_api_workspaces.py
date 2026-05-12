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
    reset_registry_cache()
    yield
    reset_registry_cache()


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": "Bearer test-token"}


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


def test_create_then_list_workspace(client: TestClient, auth: dict[str, str]) -> None:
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
    payload = {"name": "dup", "region": "local"}
    assert client.post("/v1/workspaces", json=payload, headers=auth).status_code == 201
    assert client.post("/v1/workspaces", json=payload, headers=auth).status_code == 409


def test_lifecycle_transitions(client: TestClient, auth: dict[str, str]) -> None:
    payload = {"name": "lifecycle", "region": "local"}
    client.post("/v1/workspaces", json=payload, headers=auth)

    started = client.post("/v1/workspaces/lifecycle/start", headers=auth).json()
    assert started["status"] == "running"

    stopped = client.post("/v1/workspaces/lifecycle/stop", headers=auth).json()
    assert stopped["status"] == "stopped"

    destroyed = client.delete("/v1/workspaces/lifecycle", headers=auth)
    assert destroyed.status_code == 204

    missing = client.get("/v1/workspaces/lifecycle", headers=auth)
    assert missing.status_code == 404


def test_invalid_name_rejected(client: TestClient, auth: dict[str, str]) -> None:
    response = client.post("/v1/workspaces", json={"name": "Bad Name!"}, headers=auth)
    assert response.status_code == 422
