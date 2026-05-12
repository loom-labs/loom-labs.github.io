# chompute-workspaces

> **Always-on AI agents on Apple Silicon.** Your agent gets a home, not a session.

[![CI](https://github.com/Saharsh1005/chompute-workspaces/actions/workflows/ci.yml/badge.svg)](https://github.com/Saharsh1005/chompute-workspaces/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Status: prototype](https://img.shields.io/badge/status-prototype-orange.svg)](#status)

Chompute Workspaces is the runtime for **persistent AI agents** running on a Chompute Mac mini. Each workspace is a long-lived home for one agent — filesystem, memory, browser, shell — exposed over **MCP** so any agent framework (Claude Code, Cursor, LangGraph, OpenHands) can drive it.

Your laptop is the client. The Mac mini is where the agent lives. Close the laptop, fly to another city, reconnect tomorrow — the agent kept working.

---

## Why this exists

GPU clouds price for utilization. Agents are 95% waiting — for triggers, for tool results, for the next message. A 24/7 agent on AWS Bedrock + Lambda + EFS easily runs $200–400/mo because you pay for every tick. On a Mac mini at idle (~5W), the same agent amortizes to roughly $15–30/mo because you pay for the **machine-month**, not the burst.

That's the wedge. Mac mini idle economics + persistent state + MCP-native execution + named hardware in a region you pick.

---

## Demo

```bash
# 1. provision a workspace on a named Mac mini
$ chompute workspace create research-agent --region local
✓ workspace research-agent created
╭─ ✦ workspace research-agent ──────────────────────────────────╮
│ id            ws_a1b2c3d4                                     │
│ status        ● running                                       │
│ node          mm-local-01                                     │
│ region        local                                           │
│ mcp endpoint  ws://127.0.0.1:8000/v1/workspaces/research-agent/mcp │
│ tools         shell · filesystem · browser · memory           │
│ pricing       $0.03/hr idle · $0.08/hr active                 │
│ egress        unrestricted (default)                          │
╰───────────────────────────────────────────────────────────────╯

# 2. wire it into Claude Code
$ chompute mcp config research-agent --client claude-code
✓ wrote MCP config for research-agent to ~/.config/claude-code/mcp-servers.json

# 3. drive it from Claude Code
> Find the top 5 papers on agent runtimes from arxiv this week.
  Save PDFs to /workspace/papers/ and a one-page summary
  to /workspace/notes.md. Remember which papers we read.

# tools run on the Mac mini, not on your laptop.

# 4. close your laptop. agent keeps running.

# 5. next day, reconnect from anywhere
$ chompute workspace list
 name             status      node          region   id
 research-agent   ● running   mm-local-01   local    ws_a1b2c3d4

> Continue. Any new papers I haven't read yet?
```

Full walkthrough (with a Python smoke client that doesn't need Claude Code):
[examples/research-agent/README.md](examples/research-agent/README.md).

---

## Architecture

```
┌────── User device (anywhere) ──────┐
│   Claude Code (MCP client) ── chompute CLI    │
└──────────┬─────────────────────────┬──────────┘
           │ WSS (MCP)               │ HTTPS (API)
           ▼                         ▼
┌──────────── Chompute control plane ────────────┐
│   API gateway ──▶ Workspace router             │
│         │                                       │
│         ▼                                       │
│   ┌─── Mac mini fleet ─────────────────────┐   │
│   │   node-agent ──▶ MCP server per ws     │   │
│   │     shell · fs · browser · memory      │   │
│   │     /chompute/workspaces/<id>/         │   │
│   └────────────────────────────────────────┘   │
│                  │                              │
│                  ▼                              │
│   Object storage (snapshots, replicated)        │
└─────────────────────────────────────────────────┘
```

See [docs/architecture.md](docs/architecture.md) for the full design.

---

## Quickstart

Prerequisites: macOS 14+ on Apple Silicon, Python 3.11+, [uv](https://docs.astral.sh/uv/) (or `pip`).

```bash
# 1. clone and install
git clone git@github.com:Saharsh1005/chompute-workspaces.git
cd chompute-workspaces
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"

# 2. start the local control plane (API + one local node)
chompute-api &              # http://127.0.0.1:8000
chompute-node &             # registers as 'mm-local-01'

# 3. authenticate the CLI
chompute auth login --token dev-local-token

# 4. create your first workspace
chompute workspace create research-agent --region local
chompute workspace list
chompute inspect research-agent
```

This brings up a **single-node prototype** of the architecture — the API gateway, the node agent, and the per-workspace MCP server all run on your Mac. Same wire protocols as the hosted product, scaled to one box.

---

## Project layout

```
chompute-workspaces/
├── src/chompute/
│   ├── cli/          # `chompute` CLI (Typer)
│   ├── api/          # control plane: gateway, router, lifecycle
│   ├── node/         # per-Mac-mini node agent
│   └── mcp/          # MCP server with shell, fs, browser, memory tools
├── docs/             # architecture, MCP tool spec, integration guides
├── examples/         # research-agent demo, coding-agent demo
├── tests/            # unit + integration
└── scripts/          # install + dev helpers
```

---

## Roadmap

V1 (this prototype):

- [x] Repo scaffold + CI
- [ ] Control plane: workspace lifecycle API + CLI
- [ ] Node agent + MCP server (shell + filesystem)
- [ ] WSS transport + Claude Code config helper
- [ ] Memory (sqlite + FTS5) + browser (Playwright) tools
- [ ] Snapshot / restore against object storage
- [ ] `chompute inspect` + billing meter

Phase 2 (post-prototype):

- [ ] BYO-fleet packaging for regulated buyers
- [ ] Multi-region routing
- [ ] Live snapshots of running workspaces
- [ ] Local-Mac-mini inference tool (small models on unified memory)
- [ ] OAuth + org/team RBAC

---

## Status

**Prototype.** APIs and CLI flags will change. Do not run production agents on this yet. Tracking the rough edges in [GitHub issues](https://github.com/Saharsh1005/chompute-workspaces/issues).

---

## Documentation

- [Architecture](docs/architecture.md)
- [MCP tools reference](docs/mcp-tools.md)
- [Claude Code integration](docs/claude-code-integration.md)
- [Contributing](CONTRIBUTING.md)

---

## License

[MIT](LICENSE)
