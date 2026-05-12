<p align="center">
  <img src="docs/banner.svg" alt="chompute-workspaces — always-on AI agents on Apple Silicon" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Saharsh1005/chompute-workspaces/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Saharsh1005/chompute-workspaces/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: TBD" src="https://img.shields.io/badge/license-TBD-lightgrey.svg"></a>
  <a href="https://www.python.org/downloads/"><img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11+-blue.svg"></a>
  <a href="#status"><img alt="Status: prototype" src="https://img.shields.io/badge/status-prototype-orange.svg"></a>
</p>

# chompute-workspaces

> **Always-on AI agents on Apple Silicon.** Your agent gets a home, not a session.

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

# 2. wire it into Claude Code (project-scoped entry in ~/.claude.json)
$ chompute mcp config research-agent --client claude-code
✓ wrote MCP server chompute-research-agent for project /Users/you/projects/chompute-workspaces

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

<p align="center">
  <img src="docs/architecture-diagram.svg" alt="chompute-workspaces architecture: client → API gateway + workspace router → Mac mini fleet, with object storage for snapshots" width="100%">
</p>

See [docs/architecture.md](docs/architecture.md) for the full write-up and the open questions that gate V1 (substrate choice, node packing density, transport).

---

## Quickstart

Prerequisites: macOS 14+ on Apple Silicon, Python 3.11+, [uv](https://docs.astral.sh/uv/) (or `pip`).

```bash
# 1. clone and install
git clone git@github.com:Saharsh1005/chompute-workspaces.git
cd chompute-workspaces
uv venv && source .venv/bin/activate
uv pip install -e ".[dev,agent,browser]"
# install Chromium for the browser MCP tool (skip if you won't use browser.*)
python -m playwright install chromium

# 2. start the local control plane (API + one local node)
chompute-api &              # http://127.0.0.1:8000
chompute-node &             # registers as 'mm-local-01'

# 3. authenticate the CLI
chompute auth login --token dev-local-token

# 4. create your first workspace
chompute workspace create research-agent --region local
chompute workspace start research-agent
chompute inspect research-agent

# 5. drive it with the built-in agent loop
export ANTHROPIC_API_KEY=...    # or ANTHROPIC_AUTH_TOKEN
chompute agent run research-agent "Open arxiv.org/list/cs.AI/recent, pick 3 papers on LLM agents, save titles + URLs to /papers.md, and remember them with memory.set."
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

**V1 (this prototype — shipped)**

- [x] Repo scaffold + CI (lint, type-check, pytest)
- [x] Control plane: workspace lifecycle API + `chompute` CLI
- [x] Node agent + MCP server (shell, filesystem, memory, browser)
- [x] WSS transport + Claude Code config helper (`chompute mcp connect|config`)
- [x] sqlite + FTS5 memory tool · Playwright browser tool
- [x] Snapshot / restore via pluggable `SnapshotStorage` (local-dir + S3-shaped)
- [x] `chompute inspect` + per-workspace billing meter + `chompute billing`
- [x] Per-workspace egress allowlist + named-host residency surface
- [x] Polished CLI (rich theme, status badges, spinners) + anchor demo example

**V1.1 (hardening — next)**

- [ ] Sandboxed substrate decision: `sandbox-exec` profile vs Apple Container Framework — locks the isolation guarantee in §11
- [ ] N-workspaces-per-Mac-mini packing + per-workspace resource caps
- [ ] Live snapshots (snapshot a running workspace without stopping it)
- [ ] Hosted-mode WS proxy through the node agent (`owns_workspaces=false` path)
- [ ] Real per-workspace tokens (replace the static dev token)
- [ ] Persistent state in SQLite (replace the JSON snapshot in `WorkspaceRegistry`)

**Phase 2 (post-prototype)**

- [ ] BYO-fleet packaging — same runtime as an on-prem installer for regulated buyers
- [ ] Multi-region routing with workspace placement constraints
- [ ] Local-Mac-mini inference tool (small models on unified memory, exposed as an MCP tool)
- [ ] OAuth + org/team RBAC
- [ ] Browsers, browsers, browsers: cookie-aware login flows, captcha-aware retries
- [ ] First-class workspace **schedules** (cron-like wakeup triggers without keeping the laptop open)
- [ ] **Workspace bundles** — fork a template (e.g. `research-agent`) into a new workspace in one command

**Open research (PRD §14)**

- [ ] Substrate isolation guarantee — sandbox-exec profile coverage, escape-test surface
- [ ] Sandbox-minute pricing for the side-channel surface (Surface 2 in the positioning doc)
- [ ] On-prem vs hosted billing parity — single meter, two surfaces

---

## Status

**Prototype.** APIs and CLI flags will change. Do not run production agents on this yet. Tracking the rough edges in [GitHub issues](https://github.com/Saharsh1005/chompute-workspaces/issues).

---

## Documentation

- [Architecture](docs/architecture.md)
- [Live demo runbooks](docs/live-demos.md) — text + VLM via Claude Code
- [MCP tools reference](docs/mcp-tools.md)
- [Claude Code integration](docs/claude-code-integration.md)
- [Contributing](CONTRIBUTING.md)

---

## License

**TBD** — see [LICENSE](LICENSE). All rights reserved by the copyright holder until a license is published.
