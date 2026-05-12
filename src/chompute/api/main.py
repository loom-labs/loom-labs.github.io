"""Entry point for ``chompute-api``."""

from __future__ import annotations

import uvicorn

from chompute.api.app import create_app
from chompute.api.config import get_settings

app = create_app()


def run() -> None:
    """Console-script entry point. Starts uvicorn against the FastAPI app."""
    settings = get_settings()
    uvicorn.run(
        "chompute.api.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        reload=False,
    )


if __name__ == "__main__":
    run()
