"""Per-workspace egress allowlist enforcement (V1 — heuristic, host-level).

The MCP server consults an :class:`EgressPolicy` before running shell commands
or browser navigations. Production-grade enforcement (sandbox-exec / pfctl)
lives outside this module; V1 just rejects obvious URL-bearing tool calls.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass(frozen=True)
class EgressDecision:
    allowed: bool
    blocked_host: str | None = None
    reason: str = ""


class EgressPolicy:
    """Allowlist of hosts; ``None`` means allow-all (default)."""

    def __init__(self, allowlist: list[str] | None) -> None:
        # Normalised lowercase hosts; '*.example.com' matches any subdomain.
        self._allowlist: list[str] | None = (
            [h.strip().lower() for h in allowlist if h.strip()] if allowlist is not None else None
        )

    @property
    def is_unrestricted(self) -> bool:
        return self._allowlist is None

    @property
    def allowlist(self) -> list[str] | None:
        return list(self._allowlist) if self._allowlist is not None else None

    def host_allowed(self, host: str) -> bool:
        if self._allowlist is None:
            return True
        host = host.lower()
        for entry in self._allowlist:
            if entry == host:
                return True
            if entry.startswith("*.") and host.endswith(entry[1:]):
                return True
        return False

    def check_url(self, url: str) -> EgressDecision:
        parsed = urlparse(url)
        host = parsed.hostname or ""
        if not host:
            return EgressDecision(allowed=True)
        if self.host_allowed(host):
            return EgressDecision(allowed=True)
        return EgressDecision(
            allowed=False,
            blocked_host=host,
            reason=f"egress denied: '{host}' is not in this workspace's allowlist",
        )

    def check_argv(self, argv: list[str]) -> EgressDecision:
        """Inspect tokens for ``http(s)://`` URLs (case-insensitive) and reject the first denied host."""
        for token in argv:
            if token.lower().startswith(("http://", "https://")):
                decision = self.check_url(token)
                if not decision.allowed:
                    return decision
        return EgressDecision(allowed=True)


def parse_env(value: str | None) -> EgressPolicy:
    """Parse the ``CHOMPUTE_EGRESS_ALLOWLIST`` env value.

    Semantics:
    - Unset (``None``): unrestricted (allow-all).
    - Explicit empty string (``""``): deny-all — useful for air-gapped
      workspaces. Set this when you want zero egress.
    - Comma-separated hosts: restricted allowlist. ``*.example.com`` matches
      any subdomain.

    Whitespace around commas is tolerated; empty entries are dropped so
    ``"arxiv.org, ,anthropic.com"`` parses to ``["arxiv.org", "anthropic.com"]``.
    """
    if value is None:
        return EgressPolicy(allowlist=None)
    # Explicit empty string == deny-all.
    if not value:
        return EgressPolicy(allowlist=[])
    entries = [e.strip() for e in value.split(",")]
    return EgressPolicy(allowlist=[e for e in entries if e])
