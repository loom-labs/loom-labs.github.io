"""Drive the four MCP tool groups against a running workspace.

Run from the repo root after ``chompute workspace create research-agent`` and
``chompute workspace start research-agent``:

    python examples/research-agent/smoke.py
"""

from __future__ import annotations

import json
import sys

from websockets.sync.client import connect

WORKSPACE = "research-agent"
WS_URL = f"ws://127.0.0.1:8000/v1/workspaces/{WORKSPACE}/mcp"
TOKEN = "dev-local-token"


def call(ws, request_id: int, method: str, params: dict | None = None) -> dict:
    ws.send(
        json.dumps(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
        )
    )
    return json.loads(ws.recv())


def main() -> int:
    print(f"connecting to {WS_URL}")
    with connect(WS_URL, additional_headers={"Authorization": f"Bearer {TOKEN}"}) as ws:
        init = call(ws, 1, "initialize")
        print(f"  server: {init['result']['serverInfo']}")

        tools = call(ws, 2, "tools/list")
        print(f"  tools:  {[t['name'] for t in tools['result']['tools']]}")

        print("\nfilesystem round-trip")
        call(
            ws,
            3,
            "tools/call",
            {
                "name": "filesystem.write",
                "arguments": {"path": "notes.md", "content": "# research\n"},
            },
        )
        read = call(ws, 4, "tools/call", {"name": "filesystem.read", "arguments": {"path": "notes.md"}})
        print(f"  read back: {read['result']['content']!r}")

        print("\nshell.exec")
        shell = call(ws, 5, "tools/call", {"name": "shell.exec", "arguments": {"cmd": "ls -la"}})
        print(f"  ls -la (first 200 bytes): {shell['result']['content']['stdout'][:200]}")

        print("\nmemory.{set, search}")
        call(
            ws,
            6,
            "tools/call",
            {
                "name": "memory.set",
                "arguments": {"key": "paper:42", "value": "agent runtimes — survey"},
            },
        )
        hits = call(
            ws,
            7,
            "tools/call",
            {"name": "memory.search", "arguments": {"query": "agent", "limit": 3}},
        )
        print(f"  search('agent'): {hits['result']['content']}")

    print("\n✓ smoke complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
