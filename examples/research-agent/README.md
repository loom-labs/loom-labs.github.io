# Example: a research agent that lives on Apple Silicon

The anchor demo from PRD §5 — a 3-minute walkthrough you can run cold against the prototype's hosted control plane.

## What this shows

1. **Provision** a persistent workspace on a named Mac mini in <5s.
2. **Connect** Claude Code (or any MCP-aware client) to it.
3. **Drive** the agent to do real work — fetch papers, write notes, remember what it read.
4. **Disconnect** your laptop. The agent keeps living on the workspace's node.
5. **Reconnect** the next day from a different machine and pick up exactly where you left off.

## Prerequisites

- macOS 14+ on Apple Silicon
- Python 3.11+
- `uv` (or `pip`)
- Optional: Claude Code installed (`npm i -g @anthropic-ai/claude-code`) to drive the agent

## Run it

From the repo root:

```bash
# 1. one-time setup
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"

# 2. start the control plane in one terminal
chompute-api

# 3. in another terminal, register your laptop as the local node and
#    provision a workspace
chompute auth login --token dev-local-token
curl -sX POST http://127.0.0.1:8000/v1/nodes/register \
  -H "Authorization: Bearer dev-local-token" \
  -H "Content-Type: application/json" \
  -d '{"id":"mm-local-01","region":"local"}' > /dev/null

chompute workspace create research-agent --region local
chompute workspace start research-agent
chompute inspect research-agent
```

You should see a polished panel:

```
✦ workspace research-agent
╭───────────────────────────────────────────────────────────────╮
│ id            ws_a1b2c3d4                                     │
│ status        ● running                                       │
│ node          mm-local-01                                     │
│ region        local                                           │
│ mcp endpoint  ws://127.0.0.1:8000/v1/workspaces/research-agent/mcp │
│ tools         shell · filesystem · browser · memory           │
│ pricing       $0.03/hr idle · $0.08/hr active                 │
│ egress        unrestricted (default)                          │
╰───────────────────────────────────────────────────────────────╯
```

## Drive it from a Python client (no Claude Code required)

`smoke.py` is a tiny script that walks the four MCP tool groups end-to-end against the workspace:

```bash
python examples/research-agent/smoke.py
```

It exercises `shell.exec`, `filesystem.{write,read,list}`, and `memory.{set,search}` over the WebSocket so you can confirm tool calls run on the node and survive across CLI sessions.

## Hook up Claude Code

Run from this project's directory with the chompute venv active — the entry is project-scoped:

```bash
chompute mcp config research-agent --client claude-code
# verify
claude --mcp-debug mcp list
```

Then in Claude Code:

```
> Find the top 5 papers on agent runtimes from arxiv this week.
  Save PDFs to /workspace/papers/ and a one-page summary to
  /workspace/notes.md. Remember which papers we read so we can
  continue tomorrow.
```

Tools execute on `mm-local-01`, not on your laptop. Close your laptop, come back, the agent kept going. Reconnect from any machine that has the same `chompute auth login` and the workspace state is intact.

## Inspect cost

```bash
chompute billing
```

Per-workspace idle/active hours and projected monthly cost. Hosted production deploys would charge the same way.

## Tear down

```bash
chompute workspace destroy research-agent --yes --purge
```
