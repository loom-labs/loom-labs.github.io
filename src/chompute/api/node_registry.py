"""In-memory registry of nodes currently part of the fleet.

The hosted product replaces this with a database-backed registry and
node-attested registration tokens; the prototype just trusts the dev token.
"""

from __future__ import annotations

import threading

from chompute.api.models import Node, NodeRegistrationRequest, utcnow

# Window after which a node is considered offline if no heartbeat arrives.
NODE_STALE_AFTER_SECONDS = 30.0


class NodeNotFoundError(LookupError):
    """Raised when a node lookup misses."""


class NodeRegistry:
    """Thread-safe registry of node-agents that have called ``/v1/nodes/register``."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._nodes: dict[str, Node] = {}

    def register(self, request: NodeRegistrationRequest) -> Node:
        with self._lock:
            now = utcnow()
            existing = self._nodes.get(request.id)
            node = Node(
                id=request.id,
                region=request.region,
                chip=request.chip,
                registered_at=existing.registered_at if existing else now,
                last_heartbeat_at=now,
            )
            self._nodes[request.id] = node
            return node

    def heartbeat(self, node_id: str) -> Node:
        with self._lock:
            try:
                existing = self._nodes[node_id]
            except KeyError as exc:
                raise NodeNotFoundError(node_id) from exc
            refreshed = existing.model_copy(update={"last_heartbeat_at": utcnow()})
            self._nodes[node_id] = refreshed
            return refreshed

    def get(self, node_id: str) -> Node:
        with self._lock:
            try:
                return self._nodes[node_id]
            except KeyError as exc:
                raise NodeNotFoundError(node_id) from exc

    def all(self) -> list[Node]:
        """Every registered node, regardless of heartbeat freshness."""
        with self._lock:
            return list(self._nodes.values())

    def list_live(self) -> list[Node]:
        """Return nodes whose last heartbeat is within :data:`NODE_STALE_AFTER_SECONDS`."""
        with self._lock:
            now = utcnow()
            return [
                n
                for n in self._nodes.values()
                if (now - n.last_heartbeat_at).total_seconds() <= NODE_STALE_AFTER_SECONDS
            ]

    def remove(self, node_id: str) -> None:
        with self._lock:
            if node_id not in self._nodes:
                raise NodeNotFoundError(node_id)
            del self._nodes[node_id]
