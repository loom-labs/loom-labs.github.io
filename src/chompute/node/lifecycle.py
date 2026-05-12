"""Per-workspace lifecycle on a single node: directory + MCP server subprocess."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class WorkspaceProcess:
    """Owns the per-workspace MCP server subprocess and its on-disk directory."""

    name: str
    workspace_dir: Path
    process: subprocess.Popen[bytes] | None = field(default=None)

    @property
    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None


def ensure_workspace_dir(name: str, root: Path) -> Path:
    """Create the workspace's on-disk root and return its path."""
    workspace_dir = root / name
    workspace_dir.mkdir(parents=True, exist_ok=True)
    (workspace_dir / "disk").mkdir(exist_ok=True)
    (workspace_dir / "logs").mkdir(exist_ok=True)
    return workspace_dir


def spawn_mcp_server(
    name: str, workspace_dir: Path, log_dir: Path | None = None
) -> WorkspaceProcess:
    """Spawn ``chompute-mcp-server`` for ``name`` and return the handle."""
    logs = log_dir or (workspace_dir / "logs")
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / "mcp-server.log"
    disk = workspace_dir / "disk"
    log_handle = log_path.open("ab")
    process = subprocess.Popen(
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
        stderr=log_handle,
    )
    return WorkspaceProcess(name=name, workspace_dir=workspace_dir, process=process)


def stop_mcp_server(handle: WorkspaceProcess, *, timeout: float = 5.0) -> None:
    """Terminate the subprocess; escalate to SIGKILL after ``timeout``."""
    if handle.process is None:
        return
    if handle.process.poll() is not None:
        handle.process = None
        return
    handle.process.terminate()
    try:
        handle.process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        handle.process.kill()
        handle.process.wait()
    finally:
        handle.process = None
