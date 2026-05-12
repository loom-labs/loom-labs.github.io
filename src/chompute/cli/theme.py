"""Rich theme + module-level console for the chompute CLI.

The CLI's visual identity lives here:

- ``CONSOLE`` is the single Rich :class:`~rich.console.Console` everything
  else writes through. Tests can swap stderr or width by reassigning.
- ``THEME`` defines named styles used via inline markup (``[chompute.brand]``,
  ``[chompute.status.running]``, etc) so colors stay consistent and one place
  controls the palette.

Inspired by bespokelabsai/curator's live tracker style (a single Console +
named styles) — we use Rich primitives directly rather than wrap them so the
CLI stays small and readable.
"""

from __future__ import annotations

from rich.console import Console
from rich.theme import Theme

THEME = Theme(
    {
        "chompute.brand": "bold #5b8def",
        "chompute.success": "bold #4ade80",
        "chompute.warn": "bold #facc15",
        "chompute.error": "bold #f87171",
        "chompute.dim": "dim #a3a3a3",
        "chompute.metric": "bold #38bdf8",
        "chompute.path": "italic #c084fc",
        "chompute.cost": "#f472b6",
        # status badges
        "chompute.status.running": "bold #4ade80",
        "chompute.status.starting": "bold #fbbf24",
        "chompute.status.stopping": "bold #fb923c",
        "chompute.status.stopped": "dim",
    }
)

CONSOLE = Console(theme=THEME, soft_wrap=True)


STATUS_ICONS: dict[str, str] = {
    "running": "●",
    "starting": "◐",
    "stopping": "◑",
    "stopped": "○",
}


def status_badge(status: str) -> str:
    """Return ``[chompute.status.<status>]icon status[/...]`` inline markup."""
    icon = STATUS_ICONS.get(status, "·")
    return f"[chompute.status.{status}]{icon} {status}[/chompute.status.{status}]"
