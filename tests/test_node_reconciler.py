"""Tests for the node-agent reconciler logic.

The reconciler reads workspaces from a fake API client and verifies it
spawns/stops processes and reports observed status back. We replace the
subprocess spawner with a fake so the tests don't actually run Python
subprocesses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from chompute.api.models import Pricing, Workspace, WorkspaceStatus, utcnow
from chompute.node.lifecycle import WorkspaceProcess
from chompute.node.reconciler import Reconciler


class _FakeProcess:
    def __init__(self, alive: bool = True) -> None:
        self._alive = alive

    def poll(self) -> int | None:
        return None if self._alive else 0

    def terminate(self) -> None:
        self._alive = False

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        self._alive = False


@dataclass
class _FakeApi:
    workspaces: list[Workspace]
    reported: list[tuple[str, WorkspaceStatus]] = field(default_factory=list)

    def list_workspaces(self) -> list[Workspace]:
        return list(self.workspaces)

    def report_status(self, name: str, status: WorkspaceStatus) -> Workspace:
        self.reported.append((name, status))
        for ws in self.workspaces:
            if ws.name == name:
                updated = ws.model_copy(update={"status": status})
                self.workspaces = [updated if w.name == name else w for w in self.workspaces]
                return updated
        raise RuntimeError("unknown workspace")


def _make_workspace(name: str, status: WorkspaceStatus, node_id: str = "mm-test") -> Workspace:
    return Workspace(
        id=f"ws_{name}",
        name=name,
        region="local",
        node_id=node_id,
        status=status,
        mcp_endpoint=f"ws://example/{name}/mcp",
        pricing=Pricing(idle_rate_per_hour_usd=0.03, active_rate_per_hour_usd=0.08),
        created_at=utcnow(),
    )


@pytest.fixture
def patched_lifecycle(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    spawned: list[str] = []
    stopped: list[str] = []

    def fake_spawn(name: str, workspace_dir: Path, log_dir: Path | None = None) -> WorkspaceProcess:
        spawned.append(name)
        return WorkspaceProcess(name=name, workspace_dir=workspace_dir, process=_FakeProcess())  # type: ignore[arg-type]

    def fake_stop(handle: WorkspaceProcess, *, timeout: float = 5.0) -> None:
        stopped.append(handle.name)
        if handle.process is not None:
            handle.process.terminate()
            handle.process = None

    monkeypatch.setattr("chompute.node.reconciler.spawn_mcp_server", fake_spawn)
    monkeypatch.setattr("chompute.node.reconciler.stop_mcp_server", fake_stop)
    return {"spawned": spawned, "stopped": stopped}


def test_starting_spawns_and_reports_running(
    tmp_path: Path, patched_lifecycle: dict[str, Any]
) -> None:
    ws = _make_workspace("demo", WorkspaceStatus.STARTING)
    api = _FakeApi(workspaces=[ws])
    reconciler = Reconciler(node_id="mm-test", workspaces_root=tmp_path, api=api)  # type: ignore[arg-type]

    reconciler.tick()

    assert patched_lifecycle["spawned"] == ["demo"]
    assert ("demo", WorkspaceStatus.RUNNING) in api.reported


def test_stopping_kills_and_reports_stopped(
    tmp_path: Path, patched_lifecycle: dict[str, Any]
) -> None:
    ws_start = _make_workspace("demo", WorkspaceStatus.STARTING)
    api = _FakeApi(workspaces=[ws_start])
    reconciler = Reconciler(node_id="mm-test", workspaces_root=tmp_path, api=api)  # type: ignore[arg-type]
    reconciler.tick()  # starts it

    api.workspaces[0] = api.workspaces[0].model_copy(update={"status": WorkspaceStatus.STOPPING})
    reconciler.tick()

    assert patched_lifecycle["stopped"] == ["demo"]
    assert ("demo", WorkspaceStatus.STOPPED) in api.reported


def test_does_not_touch_other_nodes_workspaces(
    tmp_path: Path, patched_lifecycle: dict[str, Any]
) -> None:
    ws = _make_workspace("other", WorkspaceStatus.STARTING, node_id="mm-other")
    api = _FakeApi(workspaces=[ws])
    reconciler = Reconciler(node_id="mm-test", workspaces_root=tmp_path, api=api)  # type: ignore[arg-type]

    reconciler.tick()

    assert patched_lifecycle["spawned"] == []
    assert api.reported == []


def test_idempotent_start_for_already_running(
    tmp_path: Path, patched_lifecycle: dict[str, Any]
) -> None:
    ws = _make_workspace("demo", WorkspaceStatus.STARTING)
    api = _FakeApi(workspaces=[ws])
    reconciler = Reconciler(node_id="mm-test", workspaces_root=tmp_path, api=api)  # type: ignore[arg-type]

    reconciler.tick()
    api.workspaces[0] = api.workspaces[0].model_copy(update={"status": WorkspaceStatus.STARTING})
    reconciler.tick()

    assert patched_lifecycle["spawned"] == ["demo"]


def test_deleted_workspace_is_stopped_as_orphan(
    tmp_path: Path, patched_lifecycle: dict[str, Any]
) -> None:
    ws = _make_workspace("demo", WorkspaceStatus.STARTING)
    api = _FakeApi(workspaces=[ws])
    reconciler = Reconciler(node_id="mm-test", workspaces_root=tmp_path, api=api)  # type: ignore[arg-type]

    reconciler.tick()
    assert "demo" in reconciler.processes

    # Simulate DELETE /v1/workspaces/demo — the API no longer lists it.
    api.workspaces = []
    reconciler.tick()

    assert "demo" not in reconciler.processes
    assert "demo" in patched_lifecycle["stopped"]
