"""FastAPI app factory + route registration."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status

from chompute import __version__
from chompute.api.auth import require_token
from chompute.api.config import ApiSettings, get_settings
from chompute.api.lifecycle import (
    create_workspace,
    destroy_workspace,
    report_status,
    start_workspace,
    stop_workspace,
)
from chompute.api.models import (
    CreateWorkspaceRequest,
    HealthResponse,
    LoginRequest,
    LoginResponse,
    Node,
    NodeListResponse,
    NodeRegistrationRequest,
    Workspace,
    WorkspaceListResponse,
    WorkspaceStatusUpdate,
)
from chompute.api.node_registry import NodeNotFoundError, NodeRegistry
from chompute.api.router import NoAvailableNodeError
from chompute.api.storage import (
    WorkspaceAlreadyExistsError,
    WorkspaceNotFoundError,
    WorkspaceRegistry,
)

_REGISTRY_CACHE: dict[Path | None, WorkspaceRegistry] = {}
_NODE_REGISTRY: NodeRegistry = NodeRegistry()


def _registry_for(state_path: Path | None) -> WorkspaceRegistry:
    if state_path not in _REGISTRY_CACHE:
        _REGISTRY_CACHE[state_path] = WorkspaceRegistry(state_path=state_path)
    return _REGISTRY_CACHE[state_path]


def reset_registry_cache() -> None:
    """Clear the registry caches — used by tests for isolation."""
    global _NODE_REGISTRY
    _REGISTRY_CACHE.clear()
    _NODE_REGISTRY = NodeRegistry()


def get_registry(
    settings: ApiSettings = Depends(get_settings),
) -> Generator[WorkspaceRegistry, None, None]:
    yield _registry_for(settings.state_path)


def get_node_registry() -> Generator[NodeRegistry, None, None]:
    yield _NODE_REGISTRY


def create_app() -> FastAPI:
    app = FastAPI(
        title="Chompute Workspaces API",
        version=__version__,
        description="Control plane for hosted persistent agent workspaces.",
    )

    @app.get("/healthz", response_model=HealthResponse, tags=["health"])
    def healthz() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__)

    @app.post("/v1/auth/login", response_model=LoginResponse, tags=["auth"])
    def login(
        _: LoginRequest,
        settings: ApiSettings = Depends(get_settings),
    ) -> LoginResponse:
        # Dev gateway accepts any login attempt and returns the static token.
        return LoginResponse(token=settings.dev_token)

    # ---- nodes ----

    @app.post(
        "/v1/nodes/register",
        response_model=Node,
        status_code=status.HTTP_201_CREATED,
        tags=["nodes"],
    )
    def nodes_register(
        body: NodeRegistrationRequest,
        _: str = Depends(require_token),
        nodes: NodeRegistry = Depends(get_node_registry),
    ) -> Node:
        return nodes.register(body)

    @app.post("/v1/nodes/{node_id}/heartbeat", response_model=Node, tags=["nodes"])
    def nodes_heartbeat(
        node_id: str,
        _: str = Depends(require_token),
        nodes: NodeRegistry = Depends(get_node_registry),
    ) -> Node:
        try:
            return nodes.heartbeat(node_id)
        except NodeNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"node '{node_id}' not registered"
            ) from exc

    @app.get("/v1/nodes", response_model=NodeListResponse, tags=["nodes"])
    def nodes_list(
        _: str = Depends(require_token),
        nodes: NodeRegistry = Depends(get_node_registry),
    ) -> NodeListResponse:
        return NodeListResponse(nodes=nodes.list())

    # ---- workspaces ----

    @app.post(
        "/v1/workspaces",
        response_model=Workspace,
        status_code=status.HTTP_201_CREATED,
        tags=["workspaces"],
    )
    def workspaces_create(
        body: CreateWorkspaceRequest,
        _: str = Depends(require_token),
        settings: ApiSettings = Depends(get_settings),
        registry: WorkspaceRegistry = Depends(get_registry),
        nodes: NodeRegistry = Depends(get_node_registry),
    ) -> Workspace:
        try:
            return create_workspace(
                request=body, settings=settings, registry=registry, node_registry=nodes
            )
        except WorkspaceAlreadyExistsError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"workspace '{exc}' already exists",
            ) from exc
        except NoAvailableNodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc

    @app.get("/v1/workspaces", response_model=WorkspaceListResponse, tags=["workspaces"])
    def workspaces_list(
        _: str = Depends(require_token),
        registry: WorkspaceRegistry = Depends(get_registry),
    ) -> WorkspaceListResponse:
        return WorkspaceListResponse(workspaces=registry.list())

    @app.get("/v1/workspaces/{name}", response_model=Workspace, tags=["workspaces"])
    def workspaces_get(
        name: str,
        _: str = Depends(require_token),
        registry: WorkspaceRegistry = Depends(get_registry),
    ) -> Workspace:
        try:
            return registry.get(name)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc

    @app.post(
        "/v1/workspaces/{name}/start",
        response_model=Workspace,
        tags=["workspaces"],
    )
    def workspaces_start(
        name: str,
        _: str = Depends(require_token),
        registry: WorkspaceRegistry = Depends(get_registry),
    ) -> Workspace:
        try:
            return start_workspace(name=name, registry=registry)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc

    @app.post(
        "/v1/workspaces/{name}/stop",
        response_model=Workspace,
        tags=["workspaces"],
    )
    def workspaces_stop(
        name: str,
        _: str = Depends(require_token),
        registry: WorkspaceRegistry = Depends(get_registry),
    ) -> Workspace:
        try:
            return stop_workspace(name=name, registry=registry)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc

    @app.delete(
        "/v1/workspaces/{name}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["workspaces"],
    )
    def workspaces_destroy(
        name: str,
        _: str = Depends(require_token),
        registry: WorkspaceRegistry = Depends(get_registry),
    ) -> None:
        try:
            destroy_workspace(name=name, registry=registry)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc

    @app.post(
        "/v1/internal/workspaces/{name}/status",
        response_model=Workspace,
        tags=["internal"],
    )
    def workspaces_report_status(
        name: str,
        body: WorkspaceStatusUpdate,
        _: str = Depends(require_token),
        registry: WorkspaceRegistry = Depends(get_registry),
    ) -> Workspace:
        """Internal: node agent reports observed workspace status back to the API."""
        try:
            return report_status(name=name, status=body.status, registry=registry)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc

    return app
