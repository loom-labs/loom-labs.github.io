"""HTTP test for the /v1/billing endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chompute.api.app import create_app, reset_registry_cache


@pytest.fixture(autouse=True)
def isolated_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    state_file = tmp_path / "state.json"
    workspaces_root = tmp_path / "workspaces"
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_file))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "billing-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    monkeypatch.setenv("CHOMPUTE_API_OWNS_WORKSPACES", "false")
    reset_registry_cache()
    yield
    reset_registry_cache()


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": "Bearer billing-token"}


def _register_node(client: TestClient, auth: dict[str, str]) -> None:
    client.post(
        "/v1/nodes/register",
        json={"id": "mm-local-01", "region": "local"},
        headers=auth,
    ).raise_for_status()


def test_billing_empty_when_no_workspaces(client: TestClient, auth: dict[str, str]) -> None:
    body = client.get("/v1/billing", headers=auth).json()
    assert body["workspaces"] == []
    assert body["grand_total_usd"] == 0.0


def test_billing_returns_one_row_per_workspace(client: TestClient, auth: dict[str, str]) -> None:
    _register_node(client, auth)
    client.post("/v1/workspaces", json={"name": "alpha", "region": "local"}, headers=auth)
    client.post("/v1/workspaces", json={"name": "beta", "region": "local"}, headers=auth)
    body = client.get("/v1/billing", headers=auth).json()
    names = {w["name"] for w in body["workspaces"]}
    assert names == {"alpha", "beta"}


def test_billing_requires_auth(client: TestClient) -> None:
    assert client.get("/v1/billing").status_code == 401
