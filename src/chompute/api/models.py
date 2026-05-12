"""Pydantic models shared by API routes and storage."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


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


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9-]*$")
    region: str | None = None


class WorkspaceListResponse(BaseModel):
    workspaces: list[Workspace]


class LoginRequest(BaseModel):
    token: str | None = None


class LoginResponse(BaseModel):
    token: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str


def utcnow() -> datetime:
    """Timezone-aware UTC ``now`` — keeps timestamps comparable across hosts."""
    return datetime.now(tz=UTC)
