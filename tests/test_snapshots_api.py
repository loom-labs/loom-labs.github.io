"""HTTP tests for the snapshot endpoints."""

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
    snapshots_root = tmp_path / "snapshots"
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_file))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "snap-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    monkeypatch.setenv("CHOMPUTE_API_SNAPSHOTS_ROOT", str(snapshots_root))
    monkeypatch.setenv("CHOMPUTE_API_OWNS_WORKSPACES", "false")
    reset_registry_cache()
    workspaces_root.mkdir(parents=True, exist_ok=True)
    yield
    reset_registry_cache()


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app())


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": "Bearer snap-token"}


def _setup_workspace(client: TestClient, auth: dict[str, str], name: str = "demo") -> Path:
    import os

    client.post(
        "/v1/nodes/register",
        json={"id": "mm-local-01", "region": "local"},
        headers=auth,
    ).raise_for_status()
    client.post(
        "/v1/workspaces", json={"name": name, "region": "local"}, headers=auth
    ).raise_for_status()
    # Create the workspace disk so snapshot has something to tar — in
    # owns_workspaces=false mode start doesn't spawn the subprocess that
    # would normally make this directory.
    workspaces_root = Path(os.environ["CHOMPUTE_API_WORKSPACES_ROOT"])
    (workspaces_root / name / "disk").mkdir(parents=True, exist_ok=True)
    (workspaces_root / name / "disk" / "notes.md").write_text("hello")
    return workspaces_root / name


def test_snapshot_then_list(client: TestClient, auth: dict[str, str]) -> None:
    _setup_workspace(client, auth, name="demo")
    create = client.post("/v1/workspaces/demo/snapshots", json={"tag": "v1"}, headers=auth)
    assert create.status_code == 201, create.text
    body = create.json()
    assert body["tag"] == "v1"
    assert body["size_bytes"] > 0

    listing = client.get("/v1/workspaces/demo/snapshots", headers=auth).json()
    assert listing["tags"] == ["v1"]


def test_snapshot_running_workspace_returns_409(client: TestClient, auth: dict[str, str]) -> None:
    _setup_workspace(client, auth, name="running")
    client.post("/v1/workspaces/running/start", headers=auth)
    create = client.post("/v1/workspaces/running/snapshots", json={"tag": "v1"}, headers=auth)
    # running == STARTING in owns_workspaces=false mode, but lifecycle test only sets desired.
    # We need to force it into RUNNING via the internal status endpoint.
    client.post("/v1/internal/workspaces/running/status", json={"status": "running"}, headers=auth)
    create = client.post("/v1/workspaces/running/snapshots", json={"tag": "v1"}, headers=auth)
    assert create.status_code == 409


def test_restore_unknown_tag_returns_404(client: TestClient, auth: dict[str, str]) -> None:
    _setup_workspace(client, auth, name="restoreme")
    response = client.post("/v1/workspaces/restoreme/restore", json={"tag": "ghost"}, headers=auth)
    assert response.status_code == 404
