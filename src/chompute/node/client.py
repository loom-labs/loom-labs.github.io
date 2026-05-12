"""HTTP client used by the node agent to talk to the API gateway."""

from __future__ import annotations

from typing import Any

import httpx

from chompute.api.models import (
    Node,
    NodeRegistrationRequest,
    Workspace,
    WorkspaceListResponse,
    WorkspaceStatus,
    WorkspaceStatusUpdate,
)


class NodeApiClient:
    """Synchronous client wrapping the control-plane endpoints used by the node."""

    def __init__(self, api_url: str, token: str, *, timeout: float = 5.0) -> None:
        self._base = api_url.rstrip("/")
        self._timeout = timeout
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = httpx.request(
            method,
            f"{self._base}{path}",
            headers=self._headers,
            timeout=self._timeout,
            **kwargs,
        )
        response.raise_for_status()
        return response

    def register(self, registration: NodeRegistrationRequest) -> Node:
        response = self._request("POST", "/v1/nodes/register", json=registration.model_dump())
        return Node.model_validate(response.json())

    def heartbeat(self, node_id: str) -> Node:
        response = self._request("POST", f"/v1/nodes/{node_id}/heartbeat")
        return Node.model_validate(response.json())

    def list_workspaces(self) -> list[Workspace]:
        response = self._request("GET", "/v1/workspaces")
        return WorkspaceListResponse.model_validate(response.json()).workspaces

    def report_status(self, workspace_name: str, status: WorkspaceStatus) -> Workspace:
        body = WorkspaceStatusUpdate(status=status).model_dump()
        response = self._request(
            "POST", f"/v1/internal/workspaces/{workspace_name}/status", json=body
        )
        return Workspace.model_validate(response.json())
