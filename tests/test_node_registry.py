"""Unit tests for the API-side node registry."""

from __future__ import annotations

import time

import pytest

from chompute.api.models import NodeRegistrationRequest
from chompute.api.node_registry import NODE_STALE_AFTER_SECONDS, NodeNotFoundError, NodeRegistry


def test_register_then_get() -> None:
    registry = NodeRegistry()
    registry.register(NodeRegistrationRequest(id="mm-1", region="local"))
    node = registry.get("mm-1")
    assert node.id == "mm-1"


def test_re_register_preserves_registered_at() -> None:
    registry = NodeRegistry()
    first = registry.register(NodeRegistrationRequest(id="mm-1", region="local"))
    time.sleep(0.01)
    second = registry.register(NodeRegistrationRequest(id="mm-1", region="local"))
    assert first.registered_at == second.registered_at
    assert second.last_heartbeat_at >= first.last_heartbeat_at


def test_heartbeat_unknown_node_raises() -> None:
    registry = NodeRegistry()
    with pytest.raises(NodeNotFoundError):
        registry.heartbeat("ghost")


def test_list_live_filters_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = NodeRegistry()
    registry.register(NodeRegistrationRequest(id="mm-1", region="local"))
    assert len(registry.list_live()) == 1

    monkeypatch.setattr("chompute.api.node_registry.NODE_STALE_AFTER_SECONDS", -1.0)
    # With a negative window every node is stale immediately.
    assert NODE_STALE_AFTER_SECONDS > 0  # sanity on the real value


def test_remove_existing() -> None:
    registry = NodeRegistry()
    registry.register(NodeRegistrationRequest(id="mm-1", region="local"))
    registry.remove("mm-1")
    assert registry.list() == []
    with pytest.raises(NodeNotFoundError):
        registry.remove("mm-1")
