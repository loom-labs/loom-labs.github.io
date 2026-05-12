"""In-memory workspace registry with optional JSON snapshot persistence.

Trade-offs: this is the prototype substrate. A real control plane swaps in
SQLite or Postgres without changing the route handlers because they only
touch :class:`WorkspaceRegistry`.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from chompute.api.models import Workspace

logger = logging.getLogger(__name__)


class WorkspaceNotFoundError(LookupError):
    """Raised when a workspace lookup misses."""


class WorkspaceAlreadyExistsError(ValueError):
    """Raised when creating a workspace with a name already in use."""


class WorkspaceRegistry:
    """Thread-safe in-memory registry of workspaces.

    Persists to a JSON file when ``state_path`` is provided so a dev session
    survives ``chompute-api`` restarts.
    """

    def __init__(self, state_path: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._workspaces: dict[str, Workspace] = {}
        self._state_path = state_path
        self._load()

    def _load(self) -> None:
        if self._state_path is None or not self._state_path.exists():
            return
        try:
            text = self._state_path.read_text(encoding="utf-8")
        except OSError:
            logger.exception("workspace state at %s could not be read", self._state_path)
            return
        if not text.strip():
            return
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            logger.warning(
                "workspace state at %s is corrupt — starting with an empty registry",
                self._state_path,
            )
            return
        try:
            self._workspaces = {
                item["name"]: Workspace(**item) for item in raw.get("workspaces", [])
            }
        except (TypeError, KeyError, ValueError):
            logger.warning(
                "workspace state at %s contains incompatible records — starting empty",
                self._state_path,
            )
            self._workspaces = {}

    def _flush(self) -> None:
        if self._state_path is None:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"workspaces": [w.model_dump(mode="json") for w in self._workspaces.values()]}
        self._state_path.write_text(
            json.dumps(payload, indent=2, default=str), encoding="utf-8"
        )

    def list(self) -> list[Workspace]:
        with self._lock:
            return list(self._workspaces.values())

    def get(self, name: str) -> Workspace:
        with self._lock:
            try:
                return self._workspaces[name]
            except KeyError as exc:
                raise WorkspaceNotFoundError(name) from exc

    def add(self, workspace: Workspace) -> Workspace:
        with self._lock:
            if workspace.name in self._workspaces:
                raise WorkspaceAlreadyExistsError(workspace.name)
            self._workspaces[workspace.name] = workspace
            self._flush()
            return workspace

    def replace(self, workspace: Workspace) -> Workspace:
        with self._lock:
            if workspace.name not in self._workspaces:
                raise WorkspaceNotFoundError(workspace.name)
            self._workspaces[workspace.name] = workspace
            self._flush()
            return workspace

    def remove(self, name: str) -> None:
        with self._lock:
            if name not in self._workspaces:
                raise WorkspaceNotFoundError(name)
            del self._workspaces[name]
            self._flush()
