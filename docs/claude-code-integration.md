# Claude Code integration

This guide walks through pointing [Claude Code](https://github.com/anthropics/claude-code) at a Chompute workspace so the agent's tools run on the Mac mini, not on your laptop.

## Prerequisites

- A running workspace (`chompute workspace create <name>` + `chompute workspace start <name>`)
- Claude Code 2.x installed (`npm i -g @anthropic-ai/claude-code` or the desktop app)
- The chompute venv active so the registered command points at the Python that has the package installed

## One-command setup

From the project directory you'll launch Claude Code in, with the chompute venv active:

```bash
chompute mcp config research-agent --client claude-code
```

This writes a project-scoped stdio MCP server entry into `~/.claude.json` under `projects.<cwd>.mcpServers["chompute-research-agent"]` — the same shape `claude mcp add` produces with the default `local` scope. Use `--project-dir PATH` to scope the entry under a directory other than the current one, and `--config-path PATH` to write to a different file (useful for tests).

The interpreter (`sys.executable`) is sanity-checked before the entry is written; if it can't `import chompute`, the command refuses to write. That stops "Failed to connect" errors caused by a stale system Python landing in the entry.

## What gets written

```json
{
  "projects": {
    "/Users/you/projects/chompute-workspaces": {
      "mcpServers": {
        "chompute-research-agent": {
          "type": "stdio",
          "command": "/path/to/.venv/bin/python",
          "args": ["-m", "chompute.cli.main", "mcp", "connect", "research-agent"],
          "env": {}
        }
      }
    }
  }
}
```

Claude Code launches the stdio MCP server (`chompute mcp connect`), which opens a WebSocket to the API gateway and proxies JSON-RPC frames. The bearer token is read from `~/.chompute/config.toml` and sent via the `Authorization: Bearer ...` header — **never** in the URL — so it doesn't leak via access logs or browser history.

Revoke a token with `chompute auth logout`; re-run `chompute mcp config ...` after a fresh login.

## Verifying the connection

```bash
claude --mcp-debug mcp list
```

You should see the entry alongside `✓ Connected`. Inside Claude Code, the MCP panel should list `chompute-research-agent` and its tool groups (`shell`, `filesystem`, `browser`, `memory`, and `vision` once the [vision] extra is installed).

Then try:

```
> Run `uname -a` in the workspace and tell me what you see.
```

You should see Claude Code call `shell.exec` and return output from the Mac mini, not your local machine.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `Failed to connect` for the chompute entry | Stale entry from a previous `chompute mcp config` run pointing at a Python without the package | Re-run inside the venv; the interpreter sanity check now catches this before writing. |
| Connection refused | API gateway not running | `chompute-api &` |
| `unauthorized` from the MCP server | Token expired or rotated | Re-run `chompute auth login` then `chompute mcp config ...` |
| Tools list is empty | MCP server didn't start | `tail -f ~/.chompute/workspaces/<name>/logs/mcp-server.log` |
| Tool calls hang | Workspace stopped | `chompute workspace start <name>` |
| Edits to `~/.claude.json` look reverted | Claude Code rewrites the file when it exits | Set the entry while Claude Code is closed. |
