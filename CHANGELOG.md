# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `vision.sample_strip(path, count)` MCP tool — reads an image strip from the
  workspace disk, slices it into N equal-interval PNG crops along the long
  axis, and returns the slices as MCP `image` content blocks. Powers the
  VLM demo path against `chompute-advanced` and works through any MCP client
  (Claude Code, the Anthropic API's MCP connector, or `chompute agent run`).
- `chompute.mcp.tools.vision.VisionTool` with unit tests covering horizontal
  + vertical strips, path-traversal rejection, range checks, and
  `StripTooSmallError`.
- `examples/scene-describer/` — bundled 1280×256 sample strip (5 stylised
  panels) + `make_strip.py` generator + runbook README for the VLM demo via
  Claude Code (with `chompute agent run` as the backup path).
- `[vision]` optional extra (`Pillow>=10.0`). Pillow is also on `[dev]` so
  CI exercises the VisionTool + agent translation tests.

### Changed
- `chompute.cli.agent._to_tool_result` now forwards MCP `image` and `text`
  content blocks as Anthropic `tool_result.content` blocks instead of
  JSON-stringifying the payload. Existing text-only tools fall through the
  JSON path unchanged.
- MCP server's tools/call error handler maps `StripTooSmallError` to
  `INVALID_PARAMS` and `VisionNotInstalledError` to `INTERNAL_ERROR`.


### Fixed
- `chompute mcp config <ws> --client claude-code` now writes a project-scoped
  entry into `~/.claude.json` under `projects.<cwd>.mcpServers["chompute-<ws>"]`
  (the shape `claude mcp add` produces with default `local` scope), so
  Claude Code 2.x actually picks the registration up. The previous
  destination (`~/.config/claude-code/mcp-servers.json`) is not a path any
  released Claude Code version reads. Also: refuses to run when
  `sys.executable` can't `import chompute`, so invoking outside the
  chompute venv no longer silently produces a broken entry. New
  `--project-dir` flag scopes the entry under a directory other than `cwd`.
- Claude Code → bridge → workspace path: bridge no longer drops the
  `initialize` frame on stdin. Replaced the async `loop.run_in_executor` +
  `sys.stdin.readline` pump with a synchronous loop that reads from
  `sys.stdin.buffer` (binary), matching the proven pattern used by
  `chompute agent run` and `examples/research-agent/smoke.py`.
  Spy capture before/after: `claude→bridge 207 bytes / bridge→claude 0`
  is now `claude→bridge 207 bytes / bridge→claude 180 bytes`.
- API `ws_proxy` orphan-reader bug: each WS connection used to spawn its
  own readline thread on the subprocess stdout pipe; on reconnect the
  next response was randomly delivered to a leftover thread. Subprocess
  manager now owns a single persistent reader per subprocess feeding a
  queue; the proxy reads from the queue and drains stale entries on each
  new connection.
- `CHOMPUTE_BRIDGE_DEBUG=1` env flag for stderr instrumentation of bridge
  stdin/stdout/WS at each hop — debugging a future regression is one env
  var away.
- `chompute mcp connect` now exits with code 1 (instead of 0) when the
  bridge cannot reach the workspace, so cron / CI wrappers see the
  failure.
- `_emit_jsonrpc_error` falls back to text stdout when `sys.stdout.buffer`
  is missing, so the bridge stays callable under Typer's `CliRunner`
  (which captures stdout into an `io.StringIO`).
- `ws_proxy.bridge` race: `manager.get(name)` + `manager.stdout_queue(name)`
  could race a stop/restart between the two calls. Subprocess manager now
  exposes `attach(name) -> (proc, queue)` that returns both under one
  lock.
- `chompute.cli.agent._ws_call` now raises on JSON-RPC errors and on
  response/request id mismatches for protocol-level calls (`initialize`,
  `tools/list`); `tools/call` opts out so per-tool failures still flow
  back to the model as `is_error: True` results.

### Changed
- `chompute.cli.agent._ws_url` was a duplicate of `chompute.cli.mcp._ws_url_for`.
  Both now use the shared `chompute.cli.client.workspace_mcp_url` helper.
- `chompute.mcp.server` now asserts at startup that every handler in
  `build_handlers()` has a matching entry in `_TOOL_DEFINITIONS` and
  vice-versa, so tool-registry drift fails fast instead of silently
  surfacing tools without schemas.
- `chompute.__init__` no longer re-exports `PackageNotFoundError` into
  the public namespace. `__all__ = ["__version__"]` makes the surface
  explicit.

### Added
- `tests/test_cli_mcp_bridge.py`: end-to-end bridge spawn + initialize
  round-trip + back-to-back-session regression for the orphan-reader fix.
- `tests/test_cli_agent.py`: unit tests for `_ws_call` strict / lax error
  paths.
- `tests/test_mcp_server.py`: regression for the
  `_assert_tool_definitions_match_handlers` startup check.

### Docs
- README quickstart now installs `[agent,browser]` extras and runs
  `playwright install chromium`, and includes a real `chompute agent run`
  invocation against arxiv to match the published demo.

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
