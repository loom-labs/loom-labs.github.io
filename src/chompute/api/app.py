"""FastAPI app factory + route registration."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketException, status

from chompute import __version__
from chompute.api.auth import require_token
from chompute.api.billing import billing_period
from chompute.api.config import ApiSettings, get_settings
from chompute.api.lifecycle import (
    create_workspace,
    destroy_workspace,
    report_status,
    start_workspace,
    stop_workspace,
)
from chompute.api.models import (
    BillingPeriodResponse,
    CreateWorkspaceRequest,
    HealthResponse,
    LoginRequest,
    LoginResponse,
    Node,
    NodeListResponse,
    NodeRegistrationRequest,
    Snapshot,
    SnapshotListResponse,
    SnapshotRequest,
    Workspace,
    WorkspaceListResponse,
    WorkspaceStatus,
    WorkspaceStatusUpdate,
)
from chompute.api.node_registry import NodeNotFoundError, NodeRegistry
from chompute.api.router import NoAvailableNodeError
from chompute.api.snapshot_storage import LocalDirStorage, SnapshotStorage
from chompute.api.snapshots import (
    SnapshotNotFoundError,
    list_snapshots,
    restore_workspace,
    snapshot_workspace,
)
from chompute.api.storage import (
    WorkspaceAlreadyExistsError,
    WorkspaceNotFoundError,
    WorkspaceRegistry,
)
from chompute.api.subprocess_manager import WorkspaceProcessManager
from chompute.api.ws_proxy import bridge as ws_bridge

_REGISTRY_CACHE: dict[Path | None, WorkspaceRegistry] = {}
_NODE_REGISTRY: NodeRegistry = NodeRegistry()
_PROCESS_MANAGER: WorkspaceProcessManager | None = None
_SNAPSHOT_STORAGE: SnapshotStorage | None = None


def _registry_for(state_path: Path | None) -> WorkspaceRegistry:
    if state_path not in _REGISTRY_CACHE:
        _REGISTRY_CACHE[state_path] = WorkspaceRegistry(state_path=state_path)
    return _REGISTRY_CACHE[state_path]


def _process_manager_for(
    root: Path, state_path: Path | None = None
) -> WorkspaceProcessManager:
    global _PROCESS_MANAGER
    if _PROCESS_MANAGER is None or _PROCESS_MANAGER._root != root:

        def _egress_lookup(name: str) -> list[str] | None:
            try:
                return _registry_for(state_path).get(name).egress_allowlist
            except Exception:
                return None

        _PROCESS_MANAGER = WorkspaceProcessManager(
            workspaces_root=root, egress_lookup=_egress_lookup
        )
    return _PROCESS_MANAGER


def _snapshot_storage_for(snapshots_root: Path) -> SnapshotStorage:
    global _SNAPSHOT_STORAGE
    if _SNAPSHOT_STORAGE is None:
        _SNAPSHOT_STORAGE = LocalDirStorage(snapshots_root)
    return _SNAPSHOT_STORAGE


def reset_registry_cache() -> None:
    """Clear the registry caches — used by tests for isolation."""
    global _NODE_REGISTRY, _PROCESS_MANAGER, _SNAPSHOT_STORAGE
    _REGISTRY_CACHE.clear()
    _NODE_REGISTRY = NodeRegistry()
    _PROCESS_MANAGER = None
    _SNAPSHOT_STORAGE = None


def get_registry(
    settings: ApiSettings = Depends(get_settings),
) -> Generator[WorkspaceRegistry, None, None]:
    yield _registry_for(settings.state_path)


def get_node_registry() -> Generator[NodeRegistry, None, None]:
    yield _NODE_REGISTRY


def get_process_manager(
    settings: ApiSettings = Depends(get_settings),
) -> Generator[WorkspaceProcessManager, None, None]:
    yield _process_manager_for(settings.workspaces_root, settings.state_path)


def get_snapshot_storage(
    settings: ApiSettings = Depends(get_settings),
) -> Generator[SnapshotStorage, None, None]:
    yield _snapshot_storage_for(settings.snapshots_root)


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
    async def workspaces_start(
        name: str,
        _: str = Depends(require_token),
        settings: ApiSettings = Depends(get_settings),
        registry: WorkspaceRegistry = Depends(get_registry),
        manager: WorkspaceProcessManager = Depends(get_process_manager),
    ) -> Workspace:
        try:
            workspace = start_workspace(name=name, registry=registry)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc
        if settings.owns_workspaces:
            # Subprocess spawn blocks for the duration of Popen.fork+exec,
            # offload it so the event loop stays responsive.
            await asyncio.to_thread(
                manager.start, name, egress_allowlist=workspace.egress_allowlist
            )
            workspace = report_status(name=name, status=WorkspaceStatus.RUNNING, registry=registry)
        return workspace

    @app.post(
        "/v1/workspaces/{name}/stop",
        response_model=Workspace,
        tags=["workspaces"],
    )
    async def workspaces_stop(
        name: str,
        _: str = Depends(require_token),
        settings: ApiSettings = Depends(get_settings),
        registry: WorkspaceRegistry = Depends(get_registry),
        manager: WorkspaceProcessManager = Depends(get_process_manager),
    ) -> Workspace:
        try:
            workspace = stop_workspace(name=name, registry=registry)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc
        if settings.owns_workspaces:
            # Stop can block up to ``timeout`` seconds on SIGTERM grace —
            # offload so the event loop doesn't stall.
            await asyncio.to_thread(manager.stop, name)
            workspace = report_status(name=name, status=WorkspaceStatus.STOPPED, registry=registry)
        return workspace

    @app.delete(
        "/v1/workspaces/{name}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["workspaces"],
    )
    async def workspaces_destroy(
        name: str,
        _: str = Depends(require_token),
        settings: ApiSettings = Depends(get_settings),
        registry: WorkspaceRegistry = Depends(get_registry),
        manager: WorkspaceProcessManager = Depends(get_process_manager),
    ) -> None:
        if settings.owns_workspaces and manager.is_running(name):
            await asyncio.to_thread(manager.stop, name)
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
        try:
            return report_status(name=name, status=body.status, registry=registry)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc

    # ---- billing ----

    @app.get("/v1/billing", response_model=BillingPeriodResponse, tags=["billing"])
    def billing(
        _: str = Depends(require_token),
        registry: WorkspaceRegistry = Depends(get_registry),
    ) -> BillingPeriodResponse:
        return billing_period(registry.list())

    # ---- snapshots ----

    @app.post(
        "/v1/workspaces/{name}/snapshots",
        response_model=Snapshot,
        status_code=status.HTTP_201_CREATED,
        tags=["snapshots"],
    )
    def snapshots_create(
        name: str,
        body: SnapshotRequest,
        _: str = Depends(require_token),
        settings: ApiSettings = Depends(get_settings),
        registry: WorkspaceRegistry = Depends(get_registry),
        storage_backend: SnapshotStorage = Depends(get_snapshot_storage),
    ) -> Snapshot:
        try:
            workspace = registry.get(name)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc
        if workspace.status == WorkspaceStatus.RUNNING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="stop the workspace before snapshotting (V1 limitation)",
            )
        try:
            return snapshot_workspace(
                workspace_name=name,
                tag=body.tag,
                workspace_root=settings.workspaces_root,
                storage=storage_backend,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    @app.get(
        "/v1/workspaces/{name}/snapshots",
        response_model=SnapshotListResponse,
        tags=["snapshots"],
    )
    def snapshots_list(
        name: str,
        _: str = Depends(require_token),
        storage_backend: SnapshotStorage = Depends(get_snapshot_storage),
    ) -> SnapshotListResponse:
        return SnapshotListResponse(
            tags=list_snapshots(workspace_name=name, storage=storage_backend)
        )

    @app.post(
        "/v1/workspaces/{name}/restore",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["snapshots"],
    )
    def snapshots_restore(
        name: str,
        body: SnapshotRequest,
        _: str = Depends(require_token),
        settings: ApiSettings = Depends(get_settings),
        registry: WorkspaceRegistry = Depends(get_registry),
        storage_backend: SnapshotStorage = Depends(get_snapshot_storage),
    ) -> None:
        try:
            workspace = registry.get(name)
        except WorkspaceNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"workspace '{name}' not found"
            ) from exc
        if workspace.status == WorkspaceStatus.RUNNING:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="stop the workspace before restoring (V1 limitation)",
            )
        try:
            restore_workspace(
                workspace_name=name,
                tag=body.tag,
                workspace_root=settings.workspaces_root,
                storage=storage_backend,
            )
        except SnapshotNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"snapshot '{exc}' not found"
            ) from exc

    # ---- MCP WebSocket bridge ----

    @app.websocket("/v1/workspaces/{name}/mcp")
    async def workspaces_mcp(websocket: WebSocket, name: str) -> None:
        # WebSocket auth: Authorization header only. The ?token=... query param
        # fallback was dropped because tokens in URLs leak via access logs,
        # browser history, and Referer headers.
        settings = get_settings()
        token = _bearer_from_header(websocket.headers.get("authorization"))
        if token != settings.dev_token:
            raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason="unauthorized")
        if not settings.owns_workspaces:
            # Hosted mode would proxy WS frames to the node-agent endpoint
            # owning this workspace's subprocess. That path lives outside the
            # prototype — return a clean 503-equivalent instead of bridging to
            # an API-side manager that doesn't own anything.
            raise WebSocketException(
                code=status.WS_1011_INTERNAL_ERROR,
                reason="ws bridge is only available in owns_workspaces=true mode",
            )
        registry = _registry_for(settings.state_path)
        try:
            workspace = registry.get(name)
        except WorkspaceNotFoundError as exc:
            raise WebSocketException(
                code=status.WS_1003_UNSUPPORTED_DATA, reason="unknown"
            ) from exc
        if workspace.status != WorkspaceStatus.RUNNING:
            raise WebSocketException(
                code=status.WS_1013_TRY_AGAIN_LATER,
                reason=f"workspace status is {workspace.status.value}",
            )
        manager = _process_manager_for(settings.workspaces_root)
        await websocket.accept()
        await ws_bridge(websocket, name, manager)

    return app


def _bearer_from_header(header: str | None) -> str | None:
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    return value.strip() or None
