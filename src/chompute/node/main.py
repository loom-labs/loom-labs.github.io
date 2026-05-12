"""Entry point for ``chompute-node`` — registers with the API and reconciles forever."""

from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from types import FrameType

from chompute.api.models import NodeRegistrationRequest
from chompute.node.client import NodeApiClient
from chompute.node.config import NodeSettings, get_settings
from chompute.node.reconciler import Reconciler

logger = logging.getLogger("chompute.node")


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )


def run() -> None:
    """Console entry point."""
    _configure_logging()
    settings = get_settings()
    _serve_until_signalled(settings)


def _serve_until_signalled(settings: NodeSettings) -> None:
    api = NodeApiClient(settings.api_url, settings.api_token)
    _register_until_success(api, settings)

    reconciler = Reconciler(
        node_id=settings.id,
        workspaces_root=settings.workspaces_root,
        api=api,
    )
    stop_event = threading.Event()
    _install_signal_handlers(stop_event)

    heartbeat_thread = threading.Thread(
        target=_heartbeat_loop, args=(api, settings, stop_event), daemon=True
    )
    heartbeat_thread.start()

    logger.info("node %s reconciling every %.1fs", settings.id, settings.reconcile_interval_seconds)
    try:
        while not stop_event.is_set():
            reconciler.tick()
            stop_event.wait(settings.reconcile_interval_seconds)
    finally:
        logger.info("shutting down workspaces on %s", settings.id)
        reconciler.shutdown()


def _register_until_success(api: NodeApiClient, settings: NodeSettings) -> None:
    request = NodeRegistrationRequest(id=settings.id, region=settings.region, chip=settings.chip)
    while True:
        try:
            api.register(request)
            logger.info("registered node %s (region=%s)", settings.id, settings.region)
            return
        except Exception as exc:  # pragma: no cover - network retry
            logger.warning("registration failed: %s — retrying in 2s", exc)
            time.sleep(2.0)


def _heartbeat_loop(
    api: NodeApiClient, settings: NodeSettings, stop_event: threading.Event
) -> None:
    while not stop_event.is_set():
        try:
            api.heartbeat(settings.id)
        except Exception as exc:  # pragma: no cover - network retry
            logger.warning("heartbeat failed: %s", exc)
        stop_event.wait(settings.heartbeat_interval_seconds)


def _install_signal_handlers(stop_event: threading.Event) -> None:
    def _handle(signum: int, _frame: FrameType | None) -> None:
        logger.info("received signal %s — stopping", signum)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, _handle)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        sys.exit(0)
