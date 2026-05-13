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

> **The durable layer above the model.** Persistent agent compute on Apple Silicon.
> Your agent gets a home, not a session.

LLMs are I/O bound — like CPUs without DRAM, cache, or peripherals. By themselves they wait: for the next message, for a tool result, for a trigger. **Chompute** today is our multi-LLM gateway: aggregate frontier providers, route by task, ship tokens at unit prices. That's the foundation — and it works.

But tokens are commoditizing. The durable value isn't who serves the model; it's the layer above. The tools the model can reach. The harness it runs in. The place where the agent accumulates state.

**Chompute Workspaces is that layer.** Each workspace is a long-lived home for one agent — filesystem, memory, browser, shell — exposed over **MCP** so any agent framework (Claude Code, Cursor, LangGraph, OpenHands, or our own `chompute agent` loop) can drive it.

Your laptop is the client. The Mac mini is where the agent lives. Close the laptop, fly somewhere else, reconnect tomorrow — the agent kept working.

---

## Why this exists

### The thesis

Inference is on its way to being a commodity. Open-source models are catching the frontier, the major providers are in a price war, and tokens are starting to look like S3 — undifferentiated infrastructure racing to zero margin. When the layer below commoditizes, value moves up the stack.

For AI agents, the layer above tokens is *where the agent lives*. The persistent filesystem it writes to. The memory it accumulates. The browser it logs into. The shell it runs in. The MCP harness that exposes all of these as a contract any model can drive. That's the layer the market hasn't priced yet — and it's the layer Chompute Workspaces owns.

---

## Setup

Prerequisites: macOS 14+ on Apple Silicon, Python 3.11+, [`uv`](https://docs.astral.sh/uv/) or `pip`.

### 1. Clone and create a virtualenv

```bash
git clone git@github.com:Saharsh1005/chompute-workspaces.git
cd chompute-workspaces

# with uv (recommended)
uv venv && source .venv/bin/activate
uv pip install -e ".[dev,agent,browser]"

# or plain pip
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,agent,browser]"
```

Drop the `browser` extra if you don't need the Chromium MCP tool. If you keep it, install the browser binary once:

```bash
python -m playwright install chromium
```

### 2. Configure `.env`

Copy the committed template and fill in real values. `.env` is gitignored; `.env.example` is committed and safe to share.

```bash
cp .env.example .env
```

Required keys (Chompute LLM routing — this is how the agent reaches inference):

| Variable | What it is |
|---|---|
| `CHOMPUTE_DFAK_KEY` | Your Chompute API key. Request from your Chompute admin or via `app.chompute.ai`. |
| `ANTHROPIC_BASE_URL` | Chompute's Anthropic-compat endpoint — `https://chompute-services.dragonfruit.ai/anthropic` for prod. The Anthropic SDK appends `/v1/messages` to this. |
| `ANTHROPIC_API_KEY` | Set to `$CHOMPUTE_DFAK_KEY`. Chompute accepts the DFAK key directly as the `x-api-key` header. |
| `CHOMPUTE_MODEL_ADVANCED` | Branded model id (default `chompute-advanced`). |

> **Don't have a Chompute key yet?** Point at upstream Anthropic for an initial smoke test: set `ANTHROPIC_BASE_URL=https://api.anthropic.com`, `ANTHROPIC_API_KEY=<your sk-ant-...>`, and `CHOMPUTE_MODEL_ADVANCED=claude-sonnet-4-5`. Swap to the Chompute key when you have it — same code path.

Source the env in every shell that will run a chompute process:

```bash
source .env
```

### 3. Boot the control plane

Two long-running processes, each in its own terminal:

```bash
# terminal A
chompute-api          # http://127.0.0.1:8000

# terminal B
chompute-node         # registers as 'mm-local-01'
```

### 4. Authenticate the CLI

```bash
chompute auth login --token dev-local-token
```

That's enough to run the demo below.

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

- [ ] N-workspaces-per-Mac-mini packing + per-workspace resource caps
- [ ] Live snapshots (snapshot a running workspace without stopping it)
- [ ] Hosted-mode WS proxy through the node agent (`owns_workspaces=false` path)
- [ ] Real per-workspace tokens (replace the static dev token)

---

## Status

**Prototype.** APIs and CLI flags will change. Do not run production agents on this yet. Tracking rough edges in [GitHub issues](https://github.com/Saharsh1005/chompute-workspaces/issues).

---

## Pricing & packaging

Open for discussion. The prototype ships a working billing meter that bucketises time into **idle** and **active** seconds per workspace, with a per-workspace + grand-total view via `chompute billing`. What it *means* commercially is the part we're still figuring out — talk to us if you have a strong opinion on any of these dials:

| Dial | Current direction (not committed) |
|---|---|
| Primary unit | **Workspace-month** — the agent has a home, you rent the home |
| Side-channel unit | **Sandbox-minute** — for one-off compute spikes; pay for the burst |
| Hosted vs BYO-fleet | Hosted on the Chompute Mac mini fleet by default; same runtime as an on-prem installer for regulated buyers (Phase 2) |
| Egress costs | TBD — likely passed through with the named-host residency story attached |
| Inference billing | Separate from workspace billing — Chompute LLM tokens metered at the gateway, not at the workspace |

The numbers shown in the demo block above (`$0.03/hr idle · $0.08/hr active`) are illustrative defaults the prototype ships with, not committed prices.

If you're a potential design partner — particularly if you've got a 24/7 agent workload that hurts on serverless cloud, or a residency requirement that on-prem could solve — get in touch.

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
