"""Workspace router — picks a node for a new workspace from the live fleet.

The prototype has at most one live node (``mm-local-01``). The hosted product
extends this with bin-packing, region constraints, and isolation policy.
"""

from __future__ import annotations

from dataclasses import dataclass

from chompute.api.node_registry import NodeRegistry

LOCAL_NODE_ID = "mm-local-01"


class NoAvailableNodeError(RuntimeError):
    """No live node could host the workspace."""


@dataclass(frozen=True)
class NodeAssignment:
    node_id: str
    mcp_endpoint: str


def assign_node(
    *,
    workspace_name: str,
    region: str,
    public_host: str,
    public_port: int,
    public_scheme: str,
    node_registry: NodeRegistry,
) -> NodeAssignment:
    """Pick a live node in ``region`` and build a client-facing MCP endpoint URL.

    The URL uses ``public_host``/``public_port`` rather than the bind address so
    the value is meaningful when the API listens on ``0.0.0.0`` or behind a
    reverse proxy.
    """
    candidates = [n for n in node_registry.list_live() if n.region == region]
    if not candidates:
        raise NoAvailableNodeError(
            f"no live node available in region '{region}' — start chompute-node first"
        )
    # Pick the most recently heartbeated node — proxies for "least likely to vanish".
    node = max(candidates, key=lambda n: n.last_heartbeat_at)
    endpoint = (
        f"{public_scheme}://{public_host}:{public_port}/v1/workspaces/{workspace_name}/mcp"
    )
    return NodeAssignment(node_id=node.id, mcp_endpoint=endpoint)
