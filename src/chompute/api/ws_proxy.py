"""WebSocket ↔ MCP-subprocess stdio proxy.

Each WS frame carries one JSON-RPC message. Frames are forwarded line-delimited
to the subprocess stdin; subprocess stdout lines are returned as WS text frames.

The subprocess uses sync :mod:`subprocess` pipes, so blocking reads/writes are
offloaded to the default executor via :func:`asyncio.to_thread`.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
from typing import TYPE_CHECKING

from starlette.websockets import WebSocket, WebSocketDisconnect

if TYPE_CHECKING:
    from chompute.api.subprocess_manager import WorkspaceProcessManager

logger = logging.getLogger(__name__)


async def bridge(websocket: WebSocket, name: str, manager: WorkspaceProcessManager) -> None:
    """Pump bytes between a connected WebSocket and the workspace MCP subprocess."""
    proc = manager.get(name)
    assert proc.stdin is not None and proc.stdout is not None

    async def client_to_subprocess() -> None:
        try:
            while True:
                message = await websocket.receive_text()
                line = message if message.endswith("\n") else message + "\n"
                await asyncio.to_thread(_write_line, proc, line)
        except WebSocketDisconnect:
            return
        except Exception:
            logger.exception("ws->subprocess pump for %s crashed", name)

    async def subprocess_to_client() -> None:
        try:
            while True:
                raw = await asyncio.to_thread(_read_line, proc)
                if not raw:
                    return
                await websocket.send_text(raw.decode("utf-8").rstrip("\n"))
        except WebSocketDisconnect:
            return
        except Exception:
            logger.exception("subprocess->ws pump for %s crashed", name)

    forward = asyncio.create_task(client_to_subprocess())
    reverse = asyncio.create_task(subprocess_to_client())
    try:
        await asyncio.wait({forward, reverse}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (forward, reverse):
            if not task.done():
                task.cancel()
        for task in (forward, reverse):
            try:
                await task
            except (asyncio.CancelledError, Exception):  # pragma: no cover
                pass


def _write_line(proc: subprocess.Popen[bytes], line: str) -> None:
    assert proc.stdin is not None
    proc.stdin.write(line.encode("utf-8"))
    proc.stdin.flush()


def _read_line(proc: subprocess.Popen[bytes]) -> bytes:
    assert proc.stdout is not None
    return proc.stdout.readline()
