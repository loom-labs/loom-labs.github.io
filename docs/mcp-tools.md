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
