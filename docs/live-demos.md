# Live demo runbooks

Two recordable demos, both go end-to-end through the full stack:

```
client (Claude Code | Anthropic API | chompute agent run)
  │
  ▼
chompute mcp bridge  (stdio ↔ WSS)
  │
  ▼
chompute-api ws_proxy   (WS frame ↔ subprocess stdin/stdout)
  │
  ▼
workspace MCP subprocess on the node  (real tools, real disk)
```

Both demos write artefacts onto the workspace's disk on the Mac mini.

## Pre-flight (once per machine)

```bash
cd /path/to/chompute-workspaces
uv venv && source .venv/bin/activate
uv pip install -e ".[dev,agent,vision]"
python -m playwright install chromium   # optional — for browser.* tools
source .env                              # ANTHROPIC_BASE_URL + ANTHROPIC_API_KEY
```

Start the control plane in a dedicated terminal and leave it running:

```bash
chompute-api      # http://127.0.0.1:8000
```

Register the local node + authenticate the CLI once per machine:

```bash
curl -sX POST http://127.0.0.1:8000/v1/nodes/register \
  -H "Authorization: Bearer dev-local-token" \
  -H "Content-Type: application/json" \
  -d '{"id":"mm-local-01","region":"local"}' > /dev/null
chompute auth login --token dev-local-token
```

## Demo 1 — text agent via Claude Code

```bash
chompute workspace create research-agent --region local --allow arxiv.org
chompute workspace start research-agent

# Register the workspace as a Claude Code MCP server (writes ~/.claude.json).
chompute mcp config research-agent --client claude-code

# Launch Claude Code pointed at Chompute LLM
claude --model chompute-advanced
```

Prompt (paste into Claude Code):

> Use the `chompute-research-agent` MCP server. Find 3 recent papers on
> agent runtimes on arxiv. For each, capture the title and abstract URL.
> Save them to `/papers.md` (markdown bullets), and call `memory.set` with
> `paper:N` → title so we can recall them later. Verify with
> `filesystem.read`.

Expected: Claude Code calls `browser.goto` / `browser.text` /
`filesystem.write` / `memory.set` against the workspace; the file
materialises at `~/.chompute/workspaces/research-agent/disk/papers.md`.

## Demo 2 — VLM agent via Claude Code

```bash
chompute workspace create vlm-agent --region local
chompute workspace start vlm-agent

# Drop the sample strip onto the workspace disk
python examples/scene-describer/make_strip.py \
  --out ~/.chompute/workspaces/vlm-agent/disk/strip.png

# Register the workspace as a Claude Code MCP server
chompute mcp config vlm-agent --client claude-code

claude --model chompute-advanced
```

Prompt:

> Use the `chompute-vlm-agent` MCP server. Call `vision.sample_strip` on
> `/strip.png` with `count=5`. Look at the five frames it returns and write
> a one-sentence description of each scene to `/scenes.md` (one section per
> frame). Verify the file was created.

Expected: Claude Code's MCP client forwards the 5 image blocks from
`vision.sample_strip` into the model's next user message, the VLM describes
each scene, and `filesystem.write` materialises
`~/.chompute/workspaces/vlm-agent/disk/scenes.md`.

## Backup path — `chompute agent run`

When Claude Code isn't on the laptop, the same prompts work through the
built-in agent loop:

```bash
chompute agent run research-agent \
  "Find 3 recent papers on agent runtimes from arxiv …"

chompute agent run vlm-agent \
  "Call vision.sample_strip on /strip.png with count=5, then write the descriptions to /scenes.md."
```

The agent-run loop and the Claude Code path hit the same WS, so the same
artefacts land in the same workspace disk.

## Sanity checks

| What | How |
|---|---|
| API is up | `curl http://127.0.0.1:8000/healthz` |
| Workspace is running | `chompute workspace list` shows `● running` |
| MCP wire works at all | `python examples/research-agent/smoke.py` |
| Claude Code can see the workspace | `claude --mcp-debug mcp list` shows `✓ Connected` |
| VLM tool returns image blocks | `chompute agent run vlm-agent "Call vision.sample_strip on /strip.png with count=5 and describe the first frame in one sentence."` |
