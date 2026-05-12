# Architecture

> Status: prototype. Single-node reference implementation; the fleet shape drops in by replacing the in-memory router with a real scheduler.

## Components

```
┌────── User device (anywhere) ──────┐
│                                    │
│   Claude Code (MCP client)         │
│   chompute CLI (API client)        │
│                                    │
└──────────┬─────────────────────────┬┘
           │ WSS (MCP)               │ HTTPS (API)
           ▼                         ▼
┌──────────── Chompute control plane ────────────┐
│                                                 │
│   API gateway (FastAPI)                         │
│     - auth (bearer token)                       │
│     - workspace lifecycle (CRUD)                │
│     - workspace router (which node?)            │
│     - billing meter                             │
│                                                 │
│   ┌─── Mac mini fleet ─────────────────────┐   │
│   │   node-agent (one per host)            │   │
│   │     - registers with API on start      │   │
│   │     - heartbeats every N seconds       │   │
│   │     - workspace create/start/stop      │   │
│   │     - spawns one MCP server per ws     │   │
│   │                                        │   │
│   │   mcp-server (one per workspace)       │   │
│   │     - shell, fs, browser, memory       │   │
│   │     - persistent state in /workspace   │   │
│   └────────────────────────────────────────┘   │
│                                                 │
│   Object storage (snapshots, replicated)        │
└─────────────────────────────────────────────────┘
```

## Wire protocols

- **Client ↔ API gateway:** HTTPS, bearer token, JSON. Spec lives at `/openapi.json` once running.
- **Client ↔ MCP server:** WebSocket + TLS in production; plain WS for local dev. Authenticated by a workspace-scoped token issued by the API gateway.
- **API gateway ↔ node agent:** internal HTTP over the control-plane network. Not exposed to users.
- **Node agent ↔ MCP server:** subprocess + stdio (the MCP server is a child process of the node agent).

## Lifecycle

A workspace moves through:

```
            create                start           stop          destroy
none ─────────────────▶ stopped ────────▶ running ─────▶ stopped ────────▶ none
                          │  ▲                    │           ▲
                          │  └────── restore ─────┘           │
                          └────────── snapshot ───────────────┘
```

- **create** picks a node, allocates a workspace directory, returns the endpoint
- **start** spawns the per-workspace MCP server subprocess
- **stop** quiesces the MCP server (graceful shutdown)
- **snapshot** tar-streams `/workspace/<id>` + `memory.db` to object storage with a tag
- **restore** is symmetric and can land on any available node

## Persistence model

Per workspace, on the node hosting it:

```
/chompute/workspaces/<ws_id>/
├── workspace.toml      # metadata (id, name, region, created_at, owner)
├── disk/               # mounted as /workspace inside the MCP tool surface
├── memory.db           # sqlite + FTS5
└── logs/
    └── mcp-server.log
```

Snapshots are tar streams of this directory + the memory DB, written to object storage with content-addressed names plus a human tag.

## Why this shape

- **Workspace = process tree on the node**, not VM. We own the host (Apple Silicon Mac mini); `sandbox-exec` provides isolation; a Linux VM would add overhead and impedance for no gain.
- **One MCP server per workspace**, not a shared multi-tenant server. Crashes are contained; tool calls don't queue across tenants; per-workspace egress logging is straightforward.
- **API gateway owns routing**, not DNS. Workspaces can migrate between nodes (restore-elsewhere) without DNS propagation delays.
- **Snapshots to object storage**, not local-only. Node failure does not equal workspace loss; restore is a different-node concern.

## Local mode: API gateway owns subprocesses

Under the **default prototype configuration** (`CHOMPUTE_API_OWNS_WORKSPACES=true`), the API gateway spawns each workspace's MCP server directly instead of delegating to the node agent. This collapses two processes into one on a single Mac so the WebSocket proxy can bridge to subprocess stdio without a second network hop:

```
Client (Claude Code)
    │  stdio JSON-RPC
    ▼
chompute mcp connect <name>     ← stdio↔WSS bridge (CLI)
    │  WSS frames (one JSON-RPC msg per frame)
    ▼
chompute-api (FastAPI)          ← owns the workspace MCP subprocess
    │  pipe (stdin/stdout)
    ▼
chompute-mcp-server subprocess  ← runs the actual tool implementations
```

The node-agent reconciler from `chompute.node.reconciler` becomes inactive when `owns_workspaces=true` — it's preserved as the **hosted-fleet path** (`owns_workspaces=false`), where the API gateway proxies WS frames to the node-agent's internal endpoint and the node-agent owns the subprocess.

Tests reflect both modes:
- `tests/test_ws_proxy.py` exercises the local-mode end-to-end flow with a real subprocess
- `tests/test_node_reconciler.py` exercises the hosted-fleet reconciler with a fake API

## Open questions

See `§14` of [the PRD](../../../.claude/plans/chompute-sandbox-infra--prd.md) for the live list. Critical ones for V1:

1. Isolation primitive on the Mac mini: `sandbox-exec` profiles vs Apple Container Framework
2. N-workspaces-per-Mac-mini packing density and resource caps
3. MCP transport choice (currently WSS; SSE was considered)
