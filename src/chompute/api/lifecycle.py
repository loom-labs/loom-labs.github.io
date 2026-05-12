"""Workspace lifecycle service — pure functions over the registry.

Route handlers stay thin; this module owns the business logic so it can
be unit-tested without spinning up FastAPI.
"""

from __future__ import annotations

import secrets

from chompute.api.config import ApiSettings
from chompute.api.models import (
    CreateWorkspaceRequest,
    Pricing,
    Workspace,
    WorkspaceStatus,
    utcnow,
)
from chompute.api.node_registry import NodeRegistry
from chompute.api.router import assign_node
from chompute.api.storage import WorkspaceRegistry


def _new_workspace_id() -> str:
    return f"ws_{secrets.token_hex(4)}"


def create_workspace(
    *,
    request: CreateWorkspaceRequest,
    settings: ApiSettings,
    registry: WorkspaceRegistry,
    node_registry: NodeRegistry,
) -> Workspace:
    """Allocate a workspace on a node, persist it, return the record."""
    region = request.region or settings.default_region
    assignment = assign_node(
        workspace_name=request.name,
        region=region,
        api_host=settings.host,
        api_port=settings.port,
        node_registry=node_registry,
    )
    workspace = Workspace(
        id=_new_workspace_id(),
        name=request.name,
        region=region,
        node_id=assignment.node_id,
        status=WorkspaceStatus.STOPPED,
        mcp_endpoint=assignment.mcp_endpoint,
        pricing=Pricing(
            idle_rate_per_hour_usd=settings.idle_rate_per_hour_usd,
            active_rate_per_hour_usd=settings.active_rate_per_hour_usd,
        ),
        created_at=utcnow(),
    )
    return registry.add(workspace)


def start_workspace(*, name: str, registry: WorkspaceRegistry) -> Workspace:
    """Set the desired status to ``starting`` — the node agent reconciles the rest."""
    workspace = registry.get(name)
    updated = workspace.model_copy(
        update={"status": WorkspaceStatus.STARTING, "last_active_at": utcnow()}
    )
    return registry.replace(updated)


def stop_workspace(*, name: str, registry: WorkspaceRegistry) -> Workspace:
    """Set the desired status to ``stopping`` — the node agent kills the MCP subprocess."""
    workspace = registry.get(name)
    updated = workspace.model_copy(update={"status": WorkspaceStatus.STOPPING})
    return registry.replace(updated)


def destroy_workspace(*, name: str, registry: WorkspaceRegistry) -> None:
    registry.remove(name)


def report_status(*, name: str, status: WorkspaceStatus, registry: WorkspaceRegistry) -> Workspace:
    """Internal: the node agent reports observed status back to the API."""
    workspace = registry.get(name)
    updated = workspace.model_copy(update={"status": status})
    return registry.replace(updated)
