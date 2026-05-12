"""Workspace router — picks the node that hosts a new workspace.

The prototype has one virtual node (``mm-local-01``) representing the
developer's Mac. Replacing this with real fleet scheduling is the only
control-plane change the hosted product needs from here.
"""

from __future__ import annotations

from dataclasses import dataclass

LOCAL_NODE_ID = "mm-local-01"


@dataclass(frozen=True)
class NodeAssignment:
    node_id: str
    mcp_endpoint: str


def assign_node(
    *, workspace_name: str, region: str, api_host: str, api_port: int
) -> NodeAssignment:
    """Return the node + MCP endpoint for a freshly created workspace.

    The endpoint URL points at the API gateway, which proxies MCP traffic to
    the workspace's node agent in later PRs. Until then it is informational.
    """
    del region  # only one region in V1; surfaced for forward-compat
    endpoint = f"ws://{api_host}:{api_port}/v1/workspaces/{workspace_name}/mcp"
    return NodeAssignment(node_id=LOCAL_NODE_ID, mcp_endpoint=endpoint)
