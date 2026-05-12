"""WebSocket ↔ MCP-subprocess stdio proxy.

Each WS frame is one line of JSON-RPC. Stdin writes are offloaded via
:func:`asyncio.to_thread`; stdout is read from the per-subprocess queue
owned by :class:`chompute.api.subprocess_manager.WorkspaceProcessManager`
(single persistent reader, no per-connection readline races).
"""

from __future__ import annotations

import asyncio
import logging
import queue
import subprocess
from typing import TYPE_CHECKING

from starlette.websockets import WebSocket, WebSocketDisconnect

if TYPE_CHECKING:
    from chompute.api.subprocess_manager import WorkspaceProcessManager

logger = logging.getLogger(__name__)


# Poll cadence for ``queue.get(timeout=...)``. Short enough that a disconnect
# is noticed quickly (sub-second), long enough that an idle subprocess doesn't
# spin the executor pool.
_QUEUE_POLL_SECONDS = 0.25


async def bridge(websocket: WebSocket, name: str, manager: WorkspaceProcessManager) -> None:
    """Pump bytes between a connected WebSocket and the workspace MCP subprocess."""
    proc = manager.get(name)
    stdout_queue = manager.stdout_queue(name)
    assert proc.stdin is not None

    # Drain any responses left over from a previous WS session — otherwise the
    # new client could see a stale ``initialize`` or tool response addressed to
    # a request id it never sent.
    _drain_queue(stdout_queue)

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
                raw = await asyncio.to_thread(_pop_line, stdout_queue)
                if raw is None:
                    continue
                if raw == b"":
                    # Subprocess closed stdout (terminated or crashed).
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


def _pop_line(out_queue: queue.Queue[bytes]) -> bytes | None:
    """Pop one line, ``None`` on timeout, ``b""`` on subprocess EOF."""
    try:
        return out_queue.get(timeout=_QUEUE_POLL_SECONDS)
    except queue.Empty:
        return None


def _drain_queue(out_queue: queue.Queue[bytes]) -> None:
    """Discard any pending stdout lines from previous WS sessions."""
    while True:
        try:
            out_queue.get_nowait()
        except queue.Empty:
            return
