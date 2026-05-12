# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-05-12

Initial pre-alpha cut of Chompute Workspaces — hosted persistent AI agent workspaces on Apple Silicon. Feature-complete per the V1 PRD §10 build plan; CI green on `main`; 123 tests passing (1 skipped, Playwright e2e gated on `[browser]` extra).

### Added

**Control plane**
- FastAPI API gateway: workspace lifecycle, node registry, registration/heartbeat, billing, snapshots, WebSocket MCP proxy
- `chompute` CLI: `auth`, `workspace` (create/list/inspect/destroy), `inspect`, `billing`, `mcp connect`, `mcp-config`, `snapshot`, `restore`
- Per-workspace egress allowlist enforcement
- Billing meter tracking idle/active seconds; `/v1/billing` endpoint and `chompute billing` table view
- Snapshot + restore via tarball storage (`SnapshotStorage` protocol + `LocalDirStorage` implementation)
- `workspace destroy --purge` for full workspace teardown including persistent volumes

**Node + transport**
- `chompute-node` agent with reconciler loop bridging API workspace state to local subprocesses
- WSS transport at `/v1/workspaces/{name}/mcp` bridging stdio MCP subprocesses to remote Claude Code clients
- Sync subprocess manager hardening (timeouts, lifecycle, cleanup)

**MCP server**
- `shell.exec` — bounded command execution inside the workspace
- `filesystem.*` — read/write/list with workspace-rooted path enforcement
- `memory.*` — sqlite + FTS5 full-text porter for durable agent memory
- `browser.*` — persistent Chromium session via Playwright (optional, install via `pip install chompute[browser]`)

**Developer experience**
- Rich-themed CLI: curator-style Console, spinners, Panel summaries, status badges
- Anchor demo example + smoke client
- `chompute mcp-config <name> --client claude-code` writes a ready-to-use Claude Code MCP server entry
- Banner SVG (white + Excalidraw-style sketchy strokes) and architecture diagram in `docs/`
- CI: ruff + mypy + pytest on Python 3.11 and 3.12

### Notes
- **License is TBD** — source is visible for review and collaboration with explicit permission; not yet open-source. PyPI publication is deferred pending license resolution.
- Phase 2 (BYO-fleet for regulated buyers) and tag-derived versioning (`hatch-vcs`) are tracked for future releases.

[Unreleased]: https://github.com/Saharsh1005/chompute-workspaces/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Saharsh1005/chompute-workspaces/releases/tag/v0.1.0
