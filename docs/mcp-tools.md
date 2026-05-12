# MCP tools

Each workspace exposes a single MCP server with four tool groups. All tools run on the Mac mini hosting the workspace, not on the client.

## `shell`

| Method | Signature | Notes |
|---|---|---|
| `exec` | `exec(cmd: str, cwd?: str, env?: dict) -> ExecResult` | 30s default timeout; returns `stdout`, `stderr`, `exit_code`. |

`cmd` is passed to a subprocess in a workspace-scoped working directory. No shell expansion by default — pass `shell=True` explicitly if you need it.

## `filesystem`

Rooted at `/workspace`. Path traversal outside the root is rejected.

| Method | Signature |
|---|---|
| `read` | `read(path: str) -> str` |
| `write` | `write(path: str, content: str) -> None` |
| `append` | `append(path: str, content: str) -> None` |
| `list` | `list(path: str = "/") -> list[FileEntry]` |
| `delete` | `delete(path: str) -> None` |
| `exists` | `exists(path: str) -> bool` |

`FileEntry` is `{ name, is_dir, size, modified_at }`.

## `browser`

Per-workspace persistent Chromium context. Cookies and localStorage live under `<workspace>/disk/.chompute-browser/` so they survive snapshots and stop/start. Requires the `[browser]` extra (`pip install '.[browser]'` + `playwright install chromium`). When Playwright isn't installed the methods are listed by `tools/list` but calling them returns a clear JSON-RPC error.

| Method | Signature |
|---|---|
| `goto` | `goto(url: str) -> None` |
| `text` | `text(selector?: str) -> str` |
| `click` | `click(selector: str) -> None` |
| `fill` | `fill(selector: str, value: str) -> None` |
| `screenshot` | `screenshot() -> bytes` (png) |

## `memory`

sqlite + FTS5 per workspace, with the porter tokenizer (so `agent` matches `agents`). The DB lives inside the workspace disk at `disk/.chompute-memory.db`, so snapshots capture it alongside the rest of the filesystem state.

| Method | Signature |
|---|---|
| `set` | `set(key: str, value: str) -> None` |
| `get` | `get(key: str) -> str \| None` |
| `delete` | `delete(key: str) -> None` |
| `keys` | `keys(prefix?: str) -> list[str]` |
| `search` | `search(query: str, limit: int = 10) -> list[MemoryHit]` |

`MemoryHit` is `{ key, value, score }` — larger `score` = better match. Malformed FTS5 queries fall back to substring `LIKE` so an agent never gets a hard error from a bad search string.

## `vision`

Image utilities for the VLM demo path (`chompute-advanced`). Requires the `[vision]` extra (`pip install '.[vision]'`). When Pillow isn't installed the tool is listed by `tools/list` but calling it returns a clear JSON-RPC error.

| Method | Signature |
|---|---|
| `sample_strip` | `sample_strip(path: str, count: int = 5) -> list[ImageBlock]` |

`sample_strip` reads an image strip from the workspace disk, slices it into `count` equal-interval PNG crops along its long axis (horizontal if width ≥ height, else vertical), and returns each slice as an MCP `image` content block (`{ type: "image", data: <base64 PNG>, mimeType: "image/png" }`). MCP clients forward those blocks into the model's next user message so a VLM sees the actual pixels. The agent loop in `chompute.cli.agent` translates the blocks into Anthropic `tool_result.content` of the matching `image` shape for the `chompute agent run` backup path.

`count` is clamped to `[1, 32]`; passing more frames than the strip's long axis has pixels raises `StripTooSmallError`.
