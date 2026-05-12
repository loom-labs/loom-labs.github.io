# Example: scene-describer (VLM via MCP)

The vision-language demo: drop an image strip onto the workspace disk, ask a
VLM-aware MCP client (Claude Code by default) to describe each scene through
the workspace's `vision.sample_strip` MCP tool, and watch the markdown
summary land on the Mac mini.

Same wire shape as [research-agent](../research-agent): client → bridge →
workspace MCP server → tool runs on the node. Only the tool surface is new.

## What this shows

1. The agent **calls a workspace MCP tool** (`vision.sample_strip`) that
   reads an image off the workspace disk and returns N PNG-encoded image
   content blocks.
2. The MCP client forwards those image blocks into the model's next user
   message, so the VLM (`chompute-advanced`) sees the actual pixels.
3. The agent then uses workspace tools (`filesystem.write`, `memory.set`)
   to materialise scene descriptions on the Mac mini.

The strip lives on the node; the VLM call goes through Chompute LLM; the
output is persisted in the workspace — every layer of the stack is exercised.

## Prerequisites

- `[vision]` extra installed in the workspace's Python env (Pillow):
  ```bash
  uv pip install -e ".[dev,agent,vision]"
  ```
- A vision-capable model accessible via the Anthropic-compatible endpoint —
  `chompute-advanced` is the default and the only model exposed on this key
  today.
- For the Claude Code path: `~/.claude.json` MCP entry for the workspace
  (use `chompute mcp config <workspace> --client claude-code`).

## Run it via Claude Code

```bash
# 1. spin up a workspace
chompute workspace create vlm-agent --region local
chompute workspace start vlm-agent

# 2. drop the bundled sample strip onto the workspace disk
python examples/scene-describer/make_strip.py \
  --out ~/.chompute/workspaces/vlm-agent/disk/strip.png

# 3. register the workspace as a Claude Code MCP server
chompute mcp config vlm-agent --client claude-code

# 4. launch Claude Code with the Chompute LLM model selected
source .env
claude --model chompute-advanced
```

Then prompt Claude Code:

> Call `vision.sample_strip` on `/strip.png` with `count=5`. Look at the five
> frames it returns and write a markdown summary to `/scenes.md` (one section
> per frame, one concise sentence each).

Claude Code's MCP integration handles the round-trip; the file materialises
under `~/.chompute/workspaces/vlm-agent/disk/scenes.md`.

## Run it via the agent-run backup

`chompute agent run` is the fallback path for when Claude Code isn't on the
laptop. It does the same round-trip without the chat UI:

```bash
source .env
chompute agent run vlm-agent \
  "Call vision.sample_strip on /strip.png with count=5, then write a markdown summary to /scenes.md (one section per frame, one sentence each)."
```

The agent loop's `_to_tool_result` translates `vision.sample_strip`'s MCP
image blocks into Anthropic `image` content blocks on the next turn, so the
model sees the pixels rather than a base64 string.

## Sample output

```
# strip.png — 5 scenes

## Frame 1
A bright yellow sun sits in a soft gradient sky transitioning from peachy
orange to muted teal.

## Frame 2
Three white clouds float in a light blue sky over a darker ocean stripe and
a tan sandy shore.

## Frame 3
Overlapping green triangles of varying shades resemble a stylised pine forest
on a dark green background.

## Frame 4
Dark purple building silhouettes carry scattered yellow window lights against
a dark navy sky.

## Frame 5
A pale moon hangs among scattered white star pixels on a deep blue-black sky.
```

## The bundled sample strip

`strip.png` is a 1280 × 256 PNG composed of five 256 × 256 stylised panels
(sunrise, beach, forest, city, night sky). Re-generate it with
`python make_strip.py [--out PATH]`, or replace it with your own strip —
horizontal (width ≥ height) and vertical strips both work; the tool slices
along the long axis.
