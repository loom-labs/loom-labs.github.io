"""Reconcile observed local workspace state against the API's desired state."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from chompute.api.models import Workspace, WorkspaceStatus
from chompute.node.client import NodeApiClient
from chompute.node.lifecycle import (
    WorkspaceProcess,
    ensure_workspace_dir,
    spawn_mcp_server,
    stop_mcp_server,
)

logger = logging.getLogger(__name__)


@dataclass
class Reconciler:
    """Bring local subprocess state in line with the API's desired workspace status."""

    node_id: str
    workspaces_root: Path
    api: NodeApiClient
    processes: dict[str, WorkspaceProcess] = field(default_factory=dict)

    def tick(self) -> None:
        """Run one reconciliation pass."""
        try:
            workspaces = self.api.list_workspaces()
        except Exception:  # pragma: no cover - network errors are transient
            logger.exception("reconciler: failed to fetch workspaces")
            return
        names_for_node = {ws.name for ws in workspaces if ws.node_id == self.node_id}
        for ws in workspaces:
            if ws.node_id != self.node_id:
                continue
            self._reconcile_one(ws)
        self._stop_orphans(names_for_node)
        self._reap_dead_processes()

    def _stop_orphans(self, names_for_node: set[str]) -> None:
        """Kill subprocesses for workspaces no longer assigned to this node.

        Covers the DELETE /v1/workspaces/{name} path: the workspace disappears
        from the API's list, so we tear down the local MCP server rather than
        leaving it running forever.
        """
        orphans = [name for name in self.processes if name not in names_for_node]
        for name in orphans:
            logger.info("reconciler: stopping orphan workspace %s", name)
            handle = self.processes.pop(name, None)
            if handle is not None:
                stop_mcp_server(handle)

    def _reconcile_one(self, ws: Workspace) -> None:
        if ws.status == WorkspaceStatus.STARTING:
            self._start_if_needed(ws)
        elif ws.status == WorkspaceStatus.STOPPING:
            self._stop_if_needed(ws)

    def _start_if_needed(self, ws: Workspace) -> None:
        existing = self.processes.get(ws.name)
        if existing and existing.is_running:
            self._report(ws.name, WorkspaceStatus.RUNNING)
            return
        workspace_dir = ensure_workspace_dir(ws.name, self.workspaces_root)
        try:
            self.processes[ws.name] = spawn_mcp_server(ws.name, workspace_dir)
        except OSError:
            logger.exception("reconciler: failed to spawn MCP server for %s", ws.name)
            self._report(ws.name, WorkspaceStatus.STOPPED)
            return
        self._report(ws.name, WorkspaceStatus.RUNNING)

    def _stop_if_needed(self, ws: Workspace) -> None:
        handle = self.processes.pop(ws.name, None)
        if handle is not None:
            stop_mcp_server(handle)
        self._report(ws.name, WorkspaceStatus.STOPPED)

    def _reap_dead_processes(self) -> None:
        dead = [name for name, handle in self.processes.items() if not handle.is_running]
        for name in dead:
            self.processes.pop(name, None)
            try:
                self._report(name, WorkspaceStatus.STOPPED)
            except Exception:
                logger.exception("reconciler: failed to report stop for %s", name)

    def _report(self, name: str, target: WorkspaceStatus) -> None:
        try:
            self.api.report_status(name, target)
        except Exception:  # pragma: no cover - network errors are transient
            logger.exception("reconciler: failed to report %s -> %s", name, target)

    def shutdown(self) -> None:
        """Stop every workspace this reconciler is managing."""
        for handle in list(self.processes.values()):
            stop_mcp_server(handle)
        self.processes.clear()
