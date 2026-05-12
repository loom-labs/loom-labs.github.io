# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-05-12

The "live demo end-to-end" cut. Claude Code → bridge → workspace path
fully unblocked; vision-language demo runs through MCP, nodes, and
workspaces with the same wire shape as the text demo. 150 tests passing
on `main` (1 skipped — Playwright missing-dep path).

### Added
- `vision.sample_strip(path, count)` MCP tool — reads an image strip
  from the workspace disk, slices it into N equal-interval PNG crops
  along the long axis, and returns the slices as MCP `image` content
  blocks. Drives the VLM demo against `chompute-advanced` and works
  through any MCP client (Claude Code, the Anthropic API's MCP
  connector, or `chompute agent run` as backup).
- `chompute.mcp.tools.vision.VisionTool` (Pillow-backed, lazy import)
  with unit tests covering horizontal + vertical strips, path
  traversal, range checks, and `StripTooSmallError`.
- `examples/scene-describer/` — bundled 1280×256 sample strip (5
  stylised panels: sunrise, beach, forest, city, night sky) +
  `make_strip.py` generator + runbook README for the VLM demo.
- `docs/live-demos.md` — single-page runbook for the two live demos
  (text via `research-agent`, VLM via `vlm-agent`) end-to-end through
  MCP / nodes / workspaces, plus the agent-run backup path.
- `[vision]` optional extra (`Pillow>=10.0`). Pillow is also on `[dev]`
  so CI exercises the VisionTool + agent translation tests.
- `tests/test_cli_mcp_bridge.py`, expanded `tests/test_cli_agent.py`,
  expanded `tests/test_mcp_server.py`, new `tests/test_mcp_vision.py`
  — regression coverage for the bridge fix, the agent loop's image
  forwarding, tool-registry drift, and the vision tool itself.
- `CHOMPUTE_BRIDGE_DEBUG=1` env flag for stderr instrumentation of
  the bridge at each hop.

### Changed
- `chompute.cli.agent._to_tool_result` now forwards MCP `image` and
  `text` content blocks as Anthropic `tool_result.content` blocks
  instead of JSON-stringifying the payload. Text-only tools fall
  through the existing JSON path unchanged.
- `chompute.cli.agent._ws_call` raises on JSON-RPC errors and on
  response/request id mismatches for protocol-level calls
  (`initialize`, `tools/list`); `tools/call` opts out so per-tool
  failures still flow back to the model as `is_error: True` results.
- `chompute.cli.agent` no longer carries a private `_ws_url` helper;
  both `mcp connect` and `agent run` share
  `chompute.cli.client.workspace_mcp_url`.
- `chompute.mcp.server` asserts at startup that every handler in
  `build_handlers()` has a matching entry in `_TOOL_DEFINITIONS` and
  vice-versa, so tool-registry drift fails fast instead of silently
  shipping tools without schemas.
- MCP `dispatch()` maps plain `ValueError` (and `StripTooSmallError`)
  to `INVALID_PARAMS`, and `VisionNotInstalledError` to
  `INTERNAL_ERROR`, so user-input bugs surface as parameter errors
  rather than internal failures.
- `chompute.__init__` no longer re-exports `PackageNotFoundError`.
  `__all__ = ["__version__"]` makes the public surface explicit.

### Fixed
- Bridge no longer drops Claude Code's `initialize` frame on stdin.
  Replaced the async `loop.run_in_executor` + `sys.stdin.readline`
  pump with a synchronous loop reading from `sys.stdin.buffer`
  (binary), matching the proven pattern used by `chompute agent run`
  and `examples/research-agent/smoke.py`. Spy capture before/after:
  `claude→bridge 207 bytes / bridge→claude 0` is now `claude→bridge
  207 bytes / bridge→claude 180 bytes`.
- API `ws_proxy` orphan-reader bug: each WS connection used to spawn
  its own readline thread on the subprocess stdout pipe; on reconnect
  the next response was randomly delivered to a leftover thread.
  `WorkspaceProcessManager` now owns a single persistent reader per
  subprocess feeding a `queue.Queue`; the proxy reads from the queue
  and drains stale entries on each new connection.
- `ws_proxy.bridge` race: `manager.get(name)` +
  `manager.stdout_queue(name)` could race a stop/restart between the
  two calls. New `attach(name) -> (proc, queue)` returns both
  atomically under one lock.
- `chompute mcp connect` exits with code 1 on connection failure
  (was 0), so cron / CI wrappers see the failure.
- `chompute mcp config <ws> --client claude-code` now writes a
  project-scoped entry into `~/.claude.json` under
  `projects.<cwd>.mcpServers["chompute-<ws>"]` — the shape
  `claude mcp add` produces with default `local` scope. The previous
  destination (`~/.config/claude-code/mcp-servers.json`) was not read
  by any released Claude Code version. Also: refuses to write when
  `sys.executable` can't `import chompute` (running outside the venv
  used to silently produce a broken entry), and catches
  `UnicodeDecodeError` / non-dict branches in existing config files.
  New `--project-dir` flag scopes the entry under a directory other
  than `cwd`.
- `_emit_jsonrpc_error` falls back to text stdout when
  `sys.stdout.buffer` is absent, so the bridge stays callable under
  Typer's `CliRunner` (`io.StringIO` capture).
- `chompute.mcp.tools.vision.VisionTool` raises `PathTraversalError`
  on workspace-escape (mapped to `INVALID_PARAMS`) and uses a context
  manager around `Image.open()` to release the file descriptor
  deterministically across many calls.

### Docs
- New `docs/live-demos.md` (above), refreshed
  `docs/claude-code-integration.md` for the new `mcp config` shape,
  updated `docs/mcp-tools.md` with the `vision.*` section, and the
  README quickstart now installs `[agent,browser,vision]` and runs a
  real `chompute agent run` invocation against arxiv.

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

[Unreleased]: https://github.com/Saharsh1005/chompute-workspaces/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Saharsh1005/chompute-workspaces/releases/tag/v0.2.0
[0.1.0]: https://github.com/Saharsh1005/chompute-workspaces/releases/tag/v0.1.0
