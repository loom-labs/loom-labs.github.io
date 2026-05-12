"""Per-workspace MCP subprocess manager owned by the API gateway.

In the local prototype the API gateway directly spawns each workspace's MCP
server so the WebSocket proxy can bridge to its stdio without a second hop.
The hosted product replaces this with the node-agent's reconciler from
:mod:`chompute.node.reconciler` (gated on
:attr:`chompute.api.config.ApiSettings.owns_workspaces`).

Uses :mod:`subprocess` (synchronous Popen) rather than ``asyncio.subprocess`` so
the manager survives across event loops — FastAPI's ``TestClient`` creates a
fresh loop per request, and ``asyncio.subprocess.Process`` instances are bound
to the loop that spawned them. The WS proxy wraps the blocking pipe reads/writes
in ``loop.run_in_executor`` to stay non-blocking under uvicorn.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)


class WorkspaceProcessNotRunning(RuntimeError):
    """Raised when a client tries to attach to a workspace with no live MCP server."""


# Callback that fetches the egress allowlist for a workspace name. Used by
# :meth:`WorkspaceProcessManager.get` so a lazy spawn doesn't lose the policy.
EgressLookup = Callable[[str], list[str] | None]


class WorkspaceProcessManager:
    """Owns subprocess handles for every workspace running in this API process."""

    def __init__(
        self,
        workspaces_root: Path,
        egress_lookup: EgressLookup | None = None,
    ) -> None:
        self._root = workspaces_root
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
        # Coarse RLock for state mutations; a per-name lock guards spawn races.
        self._lock = threading.RLock()
        self._start_locks: dict[str, threading.Lock] = {}
        self._egress_lookup = egress_lookup

    def workspace_dir(self, name: str) -> Path:
        return self._root / name

    def is_running(self, name: str) -> bool:
        with self._lock:
            proc = self._processes.get(name)
        return proc is not None and proc.poll() is None

    def _start_lock_for(self, name: str) -> threading.Lock:
        with self._lock:
            if name not in self._start_locks:
                self._start_locks[name] = threading.Lock()
            return self._start_locks[name]

    def start(
        self,
        name: str,
        egress_allowlist: list[str] | None = None,
    ) -> subprocess.Popen[bytes]:
        """Spawn the MCP server for ``name`` if it isn't already running.

        Holds a per-workspace lock for the full spawn so two concurrent callers
        never double-spawn the same workspace.

        ``egress_allowlist`` is exported as ``CHOMPUTE_EGRESS_ALLOWLIST`` on the
        subprocess environment for the MCP server's shell-tool enforcement.
        """
        with self._start_lock_for(name):
            existing = self._processes.get(name)
            if existing is not None and existing.poll() is None:
                return existing

            workspace_dir = self.workspace_dir(name)
            disk = workspace_dir / "disk"
            logs = workspace_dir / "logs"
            disk.mkdir(parents=True, exist_ok=True)
            logs.mkdir(parents=True, exist_ok=True)
            log_path = logs / "mcp-server.log"

            env = os.environ.copy()
            if egress_allowlist is not None:
                env["CHOMPUTE_EGRESS_ALLOWLIST"] = ",".join(egress_allowlist)
            else:
                env.pop("CHOMPUTE_EGRESS_ALLOWLIST", None)

            # Open the stderr log inside a ``with`` so the parent process
            # closes the FD immediately after Popen; the child has inherited
            # its own dup. Without this, every start() leaks a file handle.
            with log_path.open("ab") as stderr_sink:
                proc = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "chompute.mcp.server",
                        "--workspace",
                        name,
                        "--workspace-dir",
                        str(disk),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=stderr_sink,
                    bufsize=0,
                    env=env,
                )
            with self._lock:
                self._processes[name] = proc
            logger.info("spawned mcp-server for %s (pid=%s)", name, proc.pid)
            return proc

    def stop(self, name: str, *, timeout: float = 5.0) -> None:
        """Terminate the MCP server for ``name`` if it's running."""
        with self._lock:
            proc = self._processes.pop(name, None)
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        logger.info("stopped mcp-server for %s", name)

    def get(self, name: str) -> subprocess.Popen[bytes]:
        """Return the running process, spawning lazily if not yet started.

        On lazy spawn the per-workspace egress allowlist is fetched via the
        :class:`EgressLookup` callback so the policy isn't dropped.
        """
        if not self.is_running(name):
            allowlist = self._egress_lookup(name) if self._egress_lookup else None
            self.start(name, egress_allowlist=allowlist)
        with self._lock:
            proc = self._processes.get(name)
        if proc is None or proc.poll() is not None:
            raise WorkspaceProcessNotRunning(name)
        return proc

    def stop_all(self) -> None:
        with self._lock:
            names = list(self._processes.keys())
        for name in names:
            self.stop(name)


def default_workspaces_root() -> Path:
    """Mirrors :class:`chompute.node.config.NodeSettings.workspaces_root`."""
    env = os.environ.get("CHOMPUTE_API_WORKSPACES_ROOT")
    if env:
        return Path(env)
    return Path.home() / ".chompute" / "workspaces"
