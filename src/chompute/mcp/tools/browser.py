"""``browser.*`` — persistent Chromium context per workspace via Playwright.

Cookies + localStorage live under ``<workspace>/disk/.chompute-browser`` so they
survive workspace stop/start and are captured by snapshots. The Playwright
import is deferred so the rest of the MCP server runs without ``[browser]``
installed; calling any browser method without the extra installed raises a
clear error that the dispatcher turns into a JSON-RPC error.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from chompute.mcp.egress import EgressPolicy

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import (
        BrowserContext,
        Page,
        Playwright,
    )


class BrowserNotInstalledError(RuntimeError):
    """Raised when a browser method is called but Playwright isn't available."""


@dataclass(frozen=True)
class GotoResult:
    url: str
    title: str

    def to_dict(self) -> dict[str, Any]:
        return {"url": self.url, "title": self.title}


class BrowserTool:
    """Per-workspace headless Chromium driven by Playwright (lazy-launched)."""

    def __init__(self, workspace_dir: Path, egress_policy: EgressPolicy | None = None) -> None:
        self._user_data_dir = workspace_dir / ".chompute-browser"
        self._egress = egress_policy or EgressPolicy(allowlist=None)
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None

    def _ensure(self) -> Page:
        if self._context is not None and self._playwright is not None:
            return self._existing_page()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise BrowserNotInstalledError(
                "playwright is not installed — `pip install '.[browser]'` "
                "and `playwright install chromium`"
            ) from exc
        self._user_data_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self._user_data_dir),
            headless=True,
        )
        self._install_egress_filter(self._context)
        return self._existing_page()

    def _existing_page(self) -> Page:
        assert self._context is not None
        pages = self._context.pages
        return pages[0] if pages else self._context.new_page()

    def _install_egress_filter(self, context: BrowserContext) -> None:
        if self._egress.is_unrestricted:
            return
        policy = self._egress

        def _filter(route: Any, request: Any) -> None:
            decision = policy.check_url(request.url)
            if decision.allowed:
                route.continue_()
            else:
                route.abort()

        context.route("**/*", _filter)

    def goto(self, url: str) -> GotoResult:
        decision = self._egress.check_url(url)
        if not decision.allowed:
            raise PermissionError(decision.reason)
        page = self._ensure()
        page.goto(url)
        return GotoResult(url=page.url, title=page.title())

    def text(self, selector: str | None = None) -> str:
        page = self._ensure()
        if selector is None:
            return page.text_content("body") or ""
        return page.text_content(selector) or ""

    def click(self, selector: str) -> None:
        page = self._ensure()
        page.click(selector)

    def fill(self, selector: str, value: str) -> None:
        page = self._ensure()
        page.fill(selector, value)

    def screenshot(self) -> str:
        """Return a base64-encoded PNG screenshot of the current page."""
        page = self._ensure()
        png = page.screenshot()
        return base64.b64encode(png).decode("ascii")

    def close(self) -> None:
        if self._context is not None:
            self._context.close()
            self._context = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None
