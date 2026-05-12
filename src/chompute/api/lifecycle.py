"""Workspace lifecycle service — pure functions over the registry.

Route handlers stay thin; this module owns the business logic so it can
be unit-tested without spinning up FastAPI.
"""

from __future__ import annotations

import secrets

from chompute.api.billing import advance_meter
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
    public_host, public_port, public_scheme = settings.public_address()
    assignment = assign_node(
        workspace_name=request.name,
        region=region,
        public_host=public_host,
        public_port=public_port,
        public_scheme=public_scheme,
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
        metered_at=utcnow(),
        egress_allowlist=request.egress_allowlist,
    )
    return registry.add(workspace)


def _transition(
    *, name: str, new_status: WorkspaceStatus, registry: WorkspaceRegistry
) -> Workspace:
    """Advance the billing meter then move the workspace to ``new_status``."""
    workspace = registry.get(name)
    metered = advance_meter(workspace)
    updates: dict[str, object] = {"status": new_status}
    if new_status == WorkspaceStatus.STARTING:
        updates["last_active_at"] = utcnow()
    return registry.replace(metered.model_copy(update=updates))


def start_workspace(*, name: str, registry: WorkspaceRegistry) -> Workspace:
    """Set the desired status to ``starting`` — the node agent reconciles the rest."""
    return _transition(name=name, new_status=WorkspaceStatus.STARTING, registry=registry)


def stop_workspace(*, name: str, registry: WorkspaceRegistry) -> Workspace:
    """Set the desired status to ``stopping`` — the node agent kills the MCP subprocess."""
    return _transition(name=name, new_status=WorkspaceStatus.STOPPING, registry=registry)


def destroy_workspace(*, name: str, registry: WorkspaceRegistry) -> None:
    registry.remove(name)


def report_status(*, name: str, status: WorkspaceStatus, registry: WorkspaceRegistry) -> Workspace:
    """Internal: the node agent reports observed status back to the API."""
    return _transition(name=name, new_status=status, registry=registry)
