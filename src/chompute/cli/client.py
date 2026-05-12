"""Thin HTTP client for the Chompute control-plane API."""

from __future__ import annotations

from typing import Any

import httpx

from chompute.api.models import (
    BillingPeriodResponse,
    CreateWorkspaceRequest,
    LoginResponse,
    Snapshot,
    SnapshotListResponse,
    Workspace,
    WorkspaceListResponse,
)
from chompute.cli.config import CliConfig


class ApiError(RuntimeError):
    """Wraps a non-2xx response from the API."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(f"[{status_code}] {detail}")
        self.status_code = status_code
        self.detail = detail


def workspace_mcp_url(api_url: str, name: str) -> str:
    """Translate the API's ``http(s)://...`` base into the workspace MCP ``ws(s)://...`` URL.

    Centralised so ``chompute mcp connect`` and ``chompute agent run`` (and
    any future client) share one URL shape — keeping the path in two places
    invites silent drift the next time the endpoint moves.
    """
    base = api_url.rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://") :]
    return f"{base}/v1/workspaces/{name}/mcp"


class ApiClient:
    """Synchronous client used by Typer command handlers."""

    def __init__(self, config: CliConfig, *, timeout: float = 10.0) -> None:
        self._config = config
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._config.token:
            headers["Authorization"] = f"Bearer {self._config.token}"
        return headers

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        url = f"{self._config.api_url.rstrip('/')}{path}"
        kwargs.setdefault("headers", {}).update(self._headers())
        response = httpx.request(method, url, timeout=self._timeout, **kwargs)
        if response.status_code >= 400:
            detail = _extract_detail(response)
            raise ApiError(response.status_code, detail)
        return response

    def login(self, token: str | None) -> LoginResponse:
        response = self._request("POST", "/v1/auth/login", json={"token": token})
        return LoginResponse.model_validate(response.json())

    def create_workspace(
        self,
        name: str,
        region: str | None,
        egress_allowlist: list[str] | None = None,
    ) -> Workspace:
        body = CreateWorkspaceRequest(
            name=name, region=region, egress_allowlist=egress_allowlist
        ).model_dump(exclude_none=True)
        response = self._request("POST", "/v1/workspaces", json=body)
        return Workspace.model_validate(response.json())

    def list_workspaces(self) -> list[Workspace]:
        response = self._request("GET", "/v1/workspaces")
        return WorkspaceListResponse.model_validate(response.json()).workspaces

    def get_workspace(self, name: str) -> Workspace:
        response = self._request("GET", f"/v1/workspaces/{name}")
        return Workspace.model_validate(response.json())

    def start_workspace(self, name: str) -> Workspace:
        response = self._request("POST", f"/v1/workspaces/{name}/start")
        return Workspace.model_validate(response.json())

    def stop_workspace(self, name: str) -> Workspace:
        response = self._request("POST", f"/v1/workspaces/{name}/stop")
        return Workspace.model_validate(response.json())

    def destroy_workspace(self, name: str) -> None:
        self._request("DELETE", f"/v1/workspaces/{name}")

    def snapshot_workspace(self, name: str, tag: str) -> Snapshot:
        response = self._request("POST", f"/v1/workspaces/{name}/snapshots", json={"tag": tag})
        return Snapshot.model_validate(response.json())

    def list_snapshots(self, name: str) -> list[str]:
        response = self._request("GET", f"/v1/workspaces/{name}/snapshots")
        return SnapshotListResponse.model_validate(response.json()).tags

    def restore_workspace(self, name: str, tag: str) -> None:
        self._request("POST", f"/v1/workspaces/{name}/restore", json={"tag": tag})

    def get_billing(self) -> BillingPeriodResponse:
        response = self._request("GET", "/v1/billing")
        return BillingPeriodResponse.model_validate(response.json())


def _extract_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text or response.reason_phrase
    if isinstance(body, dict) and "detail" in body:
        return str(body["detail"])
    return response.text
