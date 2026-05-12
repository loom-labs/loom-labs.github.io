"""Tests for ``chompute agent run`` — the model-agnostic agent loop.

Unit tests cover the pure helpers; an end-to-end integration test wires a
fake Anthropic client against a live API + workspace so the loop's
WebSocket round-trip is exercised without burning real API credit.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
import typer

from chompute.api.app import create_app, reset_registry_cache
from chompute.cli.agent import (
    AgentConfig,
    _mcp_to_provider_name,
    _run_agent,
    _to_tool_result,
    _ws_call,
)
from chompute.cli.client import workspace_mcp_url
from tests.conftest import HTTPX_TEST_TIMEOUT_SECONDS, running_api

# --- Unit tests ----------------------------------------------------------


def test_mcp_to_provider_name_replaces_dots() -> None:
    assert _mcp_to_provider_name("shell.exec") == "shell_exec"
    assert _mcp_to_provider_name("filesystem.write") == "filesystem_write"
    # Idempotent for already-translated names.
    assert _mcp_to_provider_name("memory_set") == "memory_set"


def test_workspace_mcp_url_translates_http_and_strips_trailing_slash() -> None:
    """Shared helper — both ``mcp connect`` and ``agent run`` depend on this shape."""
    assert (
        workspace_mcp_url("http://127.0.0.1:8000", "demo")
        == "ws://127.0.0.1:8000/v1/workspaces/demo/mcp"
    )
    assert (
        workspace_mcp_url("https://chompute.example.com", "research")
        == "wss://chompute.example.com/v1/workspaces/research/mcp"
    )
    # Trailing slash on the API URL must not double up.
    assert workspace_mcp_url("http://127.0.0.1:8000/", "demo").startswith("ws://127.0.0.1:8000/v1/")


def test_to_tool_result_unwraps_success_envelope() -> None:
    response = {
        "jsonrpc": "2.0",
        "id": 7,
        "result": {"content": {"ok": True}, "isError": False},
    }
    block = _to_tool_result("tool_abc", response)
    assert block["type"] == "tool_result"
    assert block["tool_use_id"] == "tool_abc"
    assert block["is_error"] is False
    assert '"ok": true' in block["content"]


def test_to_tool_result_marks_jsonrpc_error_as_is_error() -> None:
    response = {
        "jsonrpc": "2.0",
        "id": 8,
        "error": {"code": -32602, "message": "'path' must be a string"},
    }
    block = _to_tool_result("tool_xyz", response)
    assert block["is_error"] is True
    assert "'path' must be a string" in block["content"]


class _StubWs:
    """Minimal duck-typed stand-in for a sync ``ClientConnection``."""

    def __init__(self, response: dict[str, Any]) -> None:
        self._response = response
        self.sent: list[str] = []

    def send(self, payload: str) -> None:
        self.sent.append(payload)

    def recv(self) -> str:
        return json.dumps(self._response)


def test_ws_call_strict_raises_on_jsonrpc_error() -> None:
    ws = _StubWs(
        {"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "boom"}},
    )
    with pytest.raises(RuntimeError, match="boom"):
        _ws_call(ws, 1, "initialize", {})


def test_ws_call_strict_raises_on_id_mismatch() -> None:
    ws = _StubWs({"jsonrpc": "2.0", "id": 99, "result": {}})
    with pytest.raises(RuntimeError, match="out-of-order"):
        _ws_call(ws, 1, "initialize", {})


def test_ws_call_lax_returns_error_envelope_for_tool_calls() -> None:
    """``raise_on_error=False`` lets ``tools/call`` errors bubble to ``_to_tool_result``."""
    ws = _StubWs(
        {"jsonrpc": "2.0", "id": 5, "error": {"code": -32602, "message": "bad arg"}},
    )
    response = _ws_call(ws, 5, "tools/call", {}, raise_on_error=False)
    assert response["error"]["message"] == "bad arg"


def test_to_tool_result_forwards_image_content_blocks() -> None:
    """MCP image blocks (vision.sample_strip) translate to Anthropic image blocks."""
    response = {
        "jsonrpc": "2.0",
        "id": 7,
        "result": {
            "content": [
                {"type": "image", "data": "AAAA", "mimeType": "image/png"},
                {"type": "image", "data": "BBBB", "mimeType": "image/jpeg"},
            ],
            "isError": False,
        },
    }
    block = _to_tool_result("tool_vlm", response)
    assert block["is_error"] is False
    content = block["content"]
    assert isinstance(content, list) and len(content) == 2
    assert content[0] == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"},
    }
    assert content[1]["source"]["media_type"] == "image/jpeg"


def test_to_tool_result_forwards_mixed_text_and_image_blocks() -> None:
    response = {
        "jsonrpc": "2.0",
        "id": 8,
        "result": {
            "content": [
                {"type": "text", "text": "Frame 1:"},
                {"type": "image", "data": "ZZZZ", "mimeType": "image/png"},
            ],
            "isError": False,
        },
    }
    block = _to_tool_result("tool_mixed", response)
    content = block["content"]
    assert content[0] == {"type": "text", "text": "Frame 1:"}
    assert content[1]["type"] == "image"


def test_to_tool_result_falls_back_to_json_for_unknown_block_shapes() -> None:
    """Unknown block kinds keep the JSON-stringified payload so nothing is lost silently."""
    response = {
        "jsonrpc": "2.0",
        "id": 9,
        "result": {
            "content": [
                {"type": "video", "data": "..."},
            ],
            "isError": False,
        },
    }
    block = _to_tool_result("tool_x", response)
    assert isinstance(block["content"], str)
    assert "video" in block["content"]


def test_to_tool_result_marks_server_is_error_envelope() -> None:
    response = {
        "jsonrpc": "2.0",
        "id": 9,
        "result": {"content": "permission denied", "isError": True},
    }
    block = _to_tool_result("tool_xyz", response)
    assert block["is_error"] is True
    assert "permission denied" in block["content"]


# --- Integration: fake Anthropic, real workspace MCP ---------------------


@dataclass
class FakeTextBlock:
    text: str
    type: str = "text"


@dataclass
class FakeToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]
    type: str = "tool_use"


@dataclass
class FakeResponse:
    """Mimics the shape of ``anthropic.types.Message`` for our loop."""

    content: list[Any]
    stop_reason: str


class FakeMessages:
    """Captures the kwargs the agent passes to ``client.messages.create``."""

    def __init__(self, responses: list[FakeResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> FakeResponse:
        if not self._responses:
            raise AssertionError("FakeMessages.create called more times than queued responses")
        # ``messages`` is mutated in place between turns; deep-copy so each
        # captured call is the snapshot at that point rather than the final
        # post-mutation state.
        self.calls.append(copy.deepcopy(kwargs))
        return self._responses.pop(0)


class FakeAnthropic:
    """Stand-in for ``anthropic.Anthropic`` used in tests."""

    def __init__(self, api_key: str, responses: list[FakeResponse]) -> None:
        self.api_key = api_key
        self.messages = FakeMessages(responses)


def _make_fake_anthropic(responses: list[FakeResponse]):
    """Return a factory matching the ``anthropic_factory`` injection point."""

    def factory(api_key: str) -> FakeAnthropic:
        return FakeAnthropic(api_key, responses)

    return factory


@pytest.fixture
def agent_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str, Path]]:
    """Bring up the API + node-less workspace ``demo`` and yield connection info."""
    state_path = tmp_path / "state.json"
    workspaces_root = tmp_path / "workspaces"
    monkeypatch.setenv("CHOMPUTE_API_STATE_PATH", str(state_path))
    monkeypatch.setenv("CHOMPUTE_API_DEV_TOKEN", "agent-token")
    monkeypatch.setenv("CHOMPUTE_API_WORKSPACES_ROOT", str(workspaces_root))
    reset_registry_cache()
    with running_api(create_app()) as port:
        api_url = f"http://127.0.0.1:{port}"
        headers = {"Authorization": "Bearer agent-token"}
        httpx.post(
            f"{api_url}/v1/nodes/register",
            json={"id": "mm-local-01", "region": "local"},
            headers=headers,
            timeout=HTTPX_TEST_TIMEOUT_SECONDS,
        ).raise_for_status()
        httpx.post(
            f"{api_url}/v1/workspaces",
            json={"name": "demo", "region": "local"},
            headers=headers,
            timeout=HTTPX_TEST_TIMEOUT_SECONDS,
        ).raise_for_status()
        httpx.post(
            f"{api_url}/v1/workspaces/demo/start",
            headers=headers,
            timeout=HTTPX_TEST_TIMEOUT_SECONDS,
        ).raise_for_status()
        yield api_url, "agent-token", workspaces_root


@pytest.mark.e2e
def test_run_agent_drives_tool_use_loop(agent_env: tuple[str, str, Path]) -> None:
    api_url, token, workspaces_root = agent_env
    config = AgentConfig(
        workspace_name="demo",
        workspace_mcp_url=workspace_mcp_url(api_url, "demo"),
        api_token=token,
        prompt="write notes.md and read it back",
        api_key="sk-test",
        model="chompute-advanced",
        max_turns=4,
    )

    responses = [
        FakeResponse(
            content=[
                FakeToolUseBlock(
                    id="toolu_1",
                    name="filesystem_write",
                    input={"path": "notes.md", "content": "hello agent"},
                ),
            ],
            stop_reason="tool_use",
        ),
        FakeResponse(
            content=[
                FakeToolUseBlock(
                    id="toolu_2",
                    name="filesystem_read",
                    input={"path": "notes.md"},
                ),
            ],
            stop_reason="tool_use",
        ),
        FakeResponse(
            content=[FakeTextBlock(text="done. wrote 'hello agent' and read it back.")],
            stop_reason="end_turn",
        ),
    ]
    factory = _make_fake_anthropic(responses)
    _run_agent(config, anthropic_factory=factory)

    # ``filesystem.write`` actually wrote the file under the workspace disk.
    written = workspaces_root / "demo" / "disk" / "notes.md"
    assert written.exists(), f"expected {written} to exist"
    assert written.read_text() == "hello agent"
    # Call-introspection lives in test_run_agent_records_three_calls_and_history;
    # this test asserts the side-effect (file on disk) only.


@pytest.mark.e2e
def test_run_agent_records_three_calls_and_history(agent_env: tuple[str, str, Path]) -> None:
    """A second integration test that introspects the captured kwargs."""
    api_url, token, _ = agent_env

    # Capture the client used by the agent so we can assert on it post-run.
    captured: dict[str, FakeAnthropic] = {}

    def factory(api_key: str) -> FakeAnthropic:
        client = FakeAnthropic(
            api_key,
            [
                FakeResponse(
                    content=[
                        FakeToolUseBlock(
                            id="toolu_a",
                            name="filesystem_write",
                            input={"path": "a.txt", "content": "x"},
                        ),
                    ],
                    stop_reason="tool_use",
                ),
                FakeResponse(
                    content=[FakeTextBlock(text="wrote a.txt")],
                    stop_reason="end_turn",
                ),
            ],
        )
        captured["client"] = client
        return client

    config = AgentConfig(
        workspace_name="demo",
        workspace_mcp_url=workspace_mcp_url(api_url, "demo"),
        api_token=token,
        prompt="write a.txt",
        api_key="sk-test",
        model="chompute-advanced",
        max_turns=4,
    )
    _run_agent(config, anthropic_factory=factory)

    client = captured["client"]
    assert len(client.messages.calls) == 2
    # First call has just the prompt; second includes assistant + tool result.
    first_messages = client.messages.calls[0]["messages"]
    second_messages = client.messages.calls[1]["messages"]
    assert len(first_messages) == 1
    assert first_messages[0]["role"] == "user"
    assert len(second_messages) == 3
    assert second_messages[0]["role"] == "user"
    assert second_messages[1]["role"] == "assistant"
    assert second_messages[2]["role"] == "user"
    assert second_messages[2]["content"][0]["type"] == "tool_result"


@pytest.mark.e2e
def test_run_agent_raises_when_max_turns_exhausted(agent_env: tuple[str, str, Path]) -> None:
    """Loop must exit with code 2 if the model never says end_turn."""
    api_url, token, _ = agent_env
    config = AgentConfig(
        workspace_name="demo",
        workspace_mcp_url=workspace_mcp_url(api_url, "demo"),
        api_token=token,
        prompt="loop forever",
        api_key="sk-test",
        model="chompute-advanced",
        max_turns=2,
    )

    def factory(api_key: str) -> FakeAnthropic:
        return FakeAnthropic(
            api_key,
            [
                FakeResponse(
                    content=[
                        FakeToolUseBlock(
                            id=f"toolu_{i}",
                            name="filesystem_exists",
                            input={"path": "notes.md"},
                        ),
                    ],
                    stop_reason="tool_use",
                )
                for i in range(4)
            ],
        )

    # ``typer.Exit`` inherits from ``click.exceptions.Exit`` (a RuntimeError),
    # not SystemExit — pytest.raises(typer.Exit) is correct.
    with pytest.raises(typer.Exit) as exc_info:
        _run_agent(config, anthropic_factory=factory)
    assert exc_info.value.exit_code == 2
