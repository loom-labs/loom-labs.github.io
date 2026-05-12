"""Pydantic models shared by API routes and storage."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class WorkspaceStatus(StrEnum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"


class Pricing(BaseModel):
    idle_rate_per_hour_usd: float
    active_rate_per_hour_usd: float


class Workspace(BaseModel):
    """Persistent agent workspace bound to a single node."""

    id: str
    name: str
    region: str
    node_id: str
    status: WorkspaceStatus = WorkspaceStatus.STOPPED
    mcp_endpoint: str
    tools: list[str] = Field(default_factory=lambda: ["shell", "filesystem", "browser", "memory"])
    pricing: Pricing
    created_at: datetime
    last_active_at: datetime | None = None
    # Billing meter — see chompute.api.billing.advance_meter.
    idle_seconds: float = 0.0
    active_seconds: float = 0.0
    metered_at: datetime | None = None
    # Egress allowlist enforced by the MCP server. None = allow-all.
    egress_allowlist: list[str] | None = None


class WorkspaceUsage(BaseModel):
    """Per-workspace usage + cost snapshot returned by /v1/billing."""

    name: str
    status: WorkspaceStatus
    idle_seconds: float
    active_seconds: float
    idle_cost_usd: float
    active_cost_usd: float
    total_cost_usd: float
    projected_monthly_cost_usd: float


class BillingPeriodResponse(BaseModel):
    workspaces: list[WorkspaceUsage]
    grand_total_usd: float


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9-]*$")
    region: str | None = None
    egress_allowlist: list[str] | None = None

    @field_validator("egress_allowlist")
    @classmethod
    def _normalise_allowlist(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        for raw in value:
            if not isinstance(raw, str):
                raise ValueError("egress_allowlist entries must be strings")
            entry = raw.strip().lower()
            if not entry:
                continue  # silently drop empty / whitespace-only entries
            if any(ch.isspace() for ch in entry):
                raise ValueError(f"egress_allowlist entry '{raw!s}' contains whitespace")
            cleaned.append(entry)
        return cleaned


class WorkspaceListResponse(BaseModel):
    workspaces: list[Workspace]


class LoginRequest(BaseModel):
    token: str | None = None


class LoginResponse(BaseModel):
    token: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str


class Node(BaseModel):
    """A registered Mac mini host in the fleet."""

    id: str
    region: str
    chip: str = "apple-silicon"
    registered_at: datetime
    last_heartbeat_at: datetime


class NodeRegistrationRequest(BaseModel):
    id: str
    region: str
    chip: str = "apple-silicon"


class NodeListResponse(BaseModel):
    nodes: list[Node]


class WorkspaceStatusUpdate(BaseModel):
    """Internal: node agent reports observed workspace state back to the API."""

    status: WorkspaceStatus


class Snapshot(BaseModel):
    """A snapshot of a workspace's filesystem + memory DB."""

    workspace_name: str
    tag: str
    size_bytes: int
    sha256: str
    created_at: datetime


class SnapshotRequest(BaseModel):
    tag: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")


class SnapshotListResponse(BaseModel):
    tags: list[str]


def utcnow() -> datetime:
    """Timezone-aware UTC ``now`` — keeps timestamps comparable across hosts."""
    return datetime.now(tz=UTC)
