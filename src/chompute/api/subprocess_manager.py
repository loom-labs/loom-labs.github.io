"""Per-workspace MCP subprocess manager owned by the API gateway.

Uses sync :mod:`subprocess` (not :mod:`asyncio.subprocess`) so handles survive
across the event-loop instances FastAPI's ``TestClient`` creates per request.
Each spawned subprocess gets one persistent reader thread feeding a queue —
WS connections read from that queue rather than racing their own readline
threads on the same pipe (the orphan-reader bug). The hosted product replaces
this with the node-agent reconciler, gated on ``owns_workspaces``.
"""

from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


class WorkspaceProcessNotRunning(RuntimeError):
    """Raised when a client tries to attach to a workspace with no live MCP server."""


# Callback that fetches the egress allowlist for a workspace name. Used by
# :meth:`WorkspaceProcessManager.get` so a lazy spawn doesn't lose the policy.
EgressLookup = Callable[[str], list[str] | None]


# Sentinel pushed onto the stdout queue when the reader thread exits (subprocess
# closed stdout or crashed). WS proxy treats this as "subprocess gone, hang up".
_STDOUT_EOF: bytes = b""


@dataclass
class _ProcEntry:
    """Bundle of a subprocess and the bookkeeping needed to read from it cleanly."""

    proc: subprocess.Popen[bytes]
    stdout_queue: queue.Queue[bytes]
    reader_thread: threading.Thread


class WorkspaceProcessManager:
    """Owns subprocess handles for every workspace running in this API process."""

    def __init__(
        self,
        workspaces_root: Path,
        egress_lookup: EgressLookup | None = None,
    ) -> None:
        self._root = workspaces_root
        self._entries: dict[str, _ProcEntry] = {}
        # Coarse RLock for state mutations; a per-name lock guards spawn races.
        self._lock = threading.RLock()
        self._start_locks: dict[str, threading.Lock] = {}
        self._egress_lookup = egress_lookup

    def workspace_dir(self, name: str) -> Path:
        return self._root / name

    def is_running(self, name: str) -> bool:
        with self._lock:
            entry = self._entries.get(name)
        return entry is not None and entry.proc.poll() is None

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
        """Spawn the MCP server for ``name``, idempotent under concurrent calls.

        ``egress_allowlist`` is exported as ``CHOMPUTE_EGRESS_ALLOWLIST`` on the
        subprocess environment for the MCP server's shell-tool enforcement.
        """
        with self._start_lock_for(name):
            existing = self._entries.get(name)
            if existing is not None and existing.proc.poll() is None:
                return existing.proc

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

            stdout_queue: queue.Queue[bytes] = queue.Queue()
            reader = threading.Thread(
                target=self._reader_loop,
                args=(name, proc, stdout_queue),
                daemon=True,
                name=f"mcp-stdout-reader[{name}]",
            )
            reader.start()

            with self._lock:
                self._entries[name] = _ProcEntry(
                    proc=proc,
                    stdout_queue=stdout_queue,
                    reader_thread=reader,
                )
            logger.info("spawned mcp-server for %s (pid=%s)", name, proc.pid)
            return proc

    @staticmethod
    def _reader_loop(
        name: str,
        proc: subprocess.Popen[bytes],
        out_queue: queue.Queue[bytes],
    ) -> None:
        """Drain the subprocess's stdout pipe onto ``out_queue`` until EOF."""
        try:
            assert proc.stdout is not None
            while True:
                line = proc.stdout.readline()
                if not line:
                    return
                out_queue.put(line)
        except Exception:  # pragma: no cover - defensive
            logger.exception("mcp-stdout-reader for %s crashed", name)
        finally:
            out_queue.put(_STDOUT_EOF)

    def stop(self, name: str, *, timeout: float = 5.0) -> None:
        """Terminate the MCP server for ``name`` if it's running."""
        with self._lock:
            entry = self._entries.pop(name, None)
        if entry is None or entry.proc.poll() is not None:
            return
        proc = entry.proc
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        # Reader thread exits when its readline returns "" — daemon thread, no
        # join needed beyond best-effort. Push a sentinel in case a slow EOF
        # leaves a WS proxy blocked on the queue.
        try:
            entry.stdout_queue.put_nowait(_STDOUT_EOF)
        except queue.Full:  # pragma: no cover - unbounded queue
            pass
        logger.info("stopped mcp-server for %s", name)

    def get(self, name: str) -> subprocess.Popen[bytes]:
        """Return the running process, spawning lazily if not yet started.

        On lazy spawn the per-workspace egress allowlist is fetched via the
        :class:`EgressLookup` callback so the policy isn't dropped.
        """
        proc, _ = self.attach(name)
        return proc

    def attach(self, name: str) -> tuple[subprocess.Popen[bytes], queue.Queue[bytes]]:
        """Lazy-spawn and return the ``Popen`` + stdout queue under one lock.

        Returning both atomically prevents the race where a caller's
        ``get(name)`` succeeds, the workspace is stopped/restarted before its
        next call, and ``stdout_queue(name)`` then raises
        ``WorkspaceProcessNotRunning`` non-deterministically.
        """
        if not self.is_running(name):
            allowlist = self._egress_lookup(name) if self._egress_lookup else None
            self.start(name, egress_allowlist=allowlist)
        with self._lock:
            entry = self._entries.get(name)
        if entry is None or entry.proc.poll() is not None:
            raise WorkspaceProcessNotRunning(name)
        return entry.proc, entry.stdout_queue

    def stop_all(self) -> None:
        with self._lock:
            names = list(self._entries.keys())
        for name in names:
            self.stop(name)


def default_workspaces_root() -> Path:
    """Mirrors :class:`chompute.node.config.NodeSettings.workspaces_root`."""
    env = os.environ.get("CHOMPUTE_API_WORKSPACES_ROOT")
    if env:
        return Path(env)
    return Path.home() / ".chompute" / "workspaces"
