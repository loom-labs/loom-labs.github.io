"""Shared test fixtures.

Spinning up uvicorn in a thread is the common shape for end-to-end CLI/WS
tests. Bind ports must be allocated dynamically so parallel runs and shared
CI hosts don't collide, and the readiness probe must fail fast if the server
never comes up — otherwise the test fails far from the cause.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import uvicorn

API_READINESS_TIMEOUT_SECONDS = 5.0
HTTPX_TEST_TIMEOUT_SECONDS = 5.0


def free_port() -> int:
    """Bind a transient socket to OS-allocated port 0 and return what we got."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def running_api(app, port: int | None = None) -> Iterator[int]:
    """Start uvicorn against ``app`` in a daemon thread and yield the port.

    Fails fast (RuntimeError) if ``/healthz`` is not reachable within
    :data:`API_READINESS_TIMEOUT_SECONDS`. Cleans up on context exit.
    """
    bound_port = port if port is not None else free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=bound_port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + API_READINESS_TIMEOUT_SECONDS
    ready = False
    while time.monotonic() < deadline:
        try:
            response = httpx.get(
                f"http://127.0.0.1:{bound_port}/healthz", timeout=HTTPX_TEST_TIMEOUT_SECONDS
            )
            if response.status_code == 200:
                ready = True
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    if not ready:
        server.should_exit = True
        thread.join(timeout=2)
        raise RuntimeError(
            f"uvicorn at 127.0.0.1:{bound_port} never became ready within "
            f"{API_READINESS_TIMEOUT_SECONDS}s — test cannot proceed"
        )
    try:
        yield bound_port
    finally:
        server.should_exit = True
        thread.join(timeout=2)
