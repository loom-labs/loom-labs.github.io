# Claude Code integration

This guide walks through pointing [Claude Code](https://github.com/anthropics/claude-code) at a Chompute workspace so the agent's tools run on the Mac mini, not on your laptop.

## Prerequisites

- A running workspace (`chompute workspace create <name>`)
- Claude Code installed (`npm i -g @anthropic-ai/claude-code` or the desktop app)

## One-command setup

```bash
chompute mcp-config research-agent --client claude-code
```

This writes a workspace-scoped MCP server entry to `~/.config/claude-code/mcp-servers/<name>.json` and prints what was written.

## What gets written

```json
{
  "name": "chompute:research-agent",
  "type": "websocket",
  "url": "ws://127.0.0.1:8765/ws/research-agent",
  "auth": {
    "type": "bearer",
    "token": "<workspace-scoped token>"
  }
}
```

The token is scoped to one workspace and rotates if you call `mcp-config` again. Revoke a token with `chompute auth revoke --workspace <name>`.

## Verifying the connection

In Claude Code, open the MCP panel and confirm `chompute:research-agent` appears with the four tools (`shell`, `filesystem`, `browser`, `memory`) listed.

Then try:

```
> Run `uname -a` in the workspace and tell me what you see.
```

You should see Claude Code call `shell.exec` and return output from the Mac mini, not your local machine.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Connection refused | API gateway not running | `chompute-api &` |
| `unauthorized` from the MCP server | Token expired or rotated | Re-run `chompute mcp-config ...` |
| Tools list is empty | MCP server didn't start | `chompute logs <name>` to see why |
| Tool calls hang | Workspace stopped | `chompute workspace start <name>` |
