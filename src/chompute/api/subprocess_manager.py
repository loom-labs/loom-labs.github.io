"""Per-workspace MCP subprocess manager owned by the API gateway.

In the local prototype the API gateway directly spawns each workspace's MCP
server so the WebSocket proxy can bridge to its stdio without a second hop.
The hosted product replaces this with the node-agent's reconciler from
:mod:`chompute.node.reconciler` (gated on
:attr:`chompute.api.config.ApiSettings.owns_workspaces`).
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
from pathlib import Path

logger = logging.getLogger(__name__)


class WorkspaceProcessNotRunning(RuntimeError):
    """Raised when a client tries to attach to a workspace with no live MCP server."""


class WorkspaceProcessManager:
    """Owns subprocess handles for every workspace running in this API process."""

    def __init__(self, workspaces_root: Path) -> None:
        self._root = workspaces_root
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        self._lock = threading.RLock()

    def workspace_dir(self, name: str) -> Path:
        return self._root / name

    def is_running(self, name: str) -> bool:
        with self._lock:
            proc = self._processes.get(name)
        return proc is not None and proc.returncode is None

    async def start(self, name: str) -> asyncio.subprocess.Process:
        """Spawn the MCP server for ``name`` if it isn't already running."""
        with self._lock:
            existing = self._processes.get(name)
            if existing is not None and existing.returncode is None:
                return existing

        workspace_dir = self.workspace_dir(name)
        disk = workspace_dir / "disk"
        logs = workspace_dir / "logs"
        disk.mkdir(parents=True, exist_ok=True)
        logs.mkdir(parents=True, exist_ok=True)
        log_path = logs / "mcp-server.log"

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "chompute.mcp.server",
            "--workspace",
            name,
            "--workspace-dir",
            str(disk),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=log_path.open("ab"),
        )
        with self._lock:
            self._processes[name] = proc
        logger.info("spawned mcp-server for %s (pid=%s)", name, proc.pid)
        return proc

    async def stop(self, name: str, *, timeout: float = 5.0) -> None:
        """Terminate the MCP server for ``name`` if it's running."""
        with self._lock:
            proc = self._processes.pop(name, None)
        if proc is None or proc.returncode is not None:
            return
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=timeout)
        except TimeoutError:
            proc.kill()
            await proc.wait()
        logger.info("stopped mcp-server for %s", name)

    async def get(self, name: str) -> asyncio.subprocess.Process:
        """Return the running process, spawning lazily if not yet started."""
        if not self.is_running(name):
            await self.start(name)
        with self._lock:
            proc = self._processes.get(name)
        if proc is None or proc.returncode is not None:
            raise WorkspaceProcessNotRunning(name)
        return proc

    async def stop_all(self) -> None:
        with self._lock:
            names = list(self._processes.keys())
        for name in names:
            await self.stop(name)


def default_workspaces_root() -> Path:
    """Mirrors :class:`chompute.node.config.NodeSettings.workspaces_root`."""
    env = os.environ.get("CHOMPUTE_API_WORKSPACES_ROOT")
    if env:
        return Path(env)
    return Path.home() / ".chompute" / "workspaces"
