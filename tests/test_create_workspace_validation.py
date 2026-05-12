"""CreateWorkspaceRequest validator for egress_allowlist."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from chompute.api.models import CreateWorkspaceRequest


def test_allowlist_normalises_case_and_whitespace() -> None:
    req = CreateWorkspaceRequest(
        name="demo",
        egress_allowlist=["  ARXIV.ORG ", "*.Anthropic.COM"],
    )
    assert req.egress_allowlist == ["arxiv.org", "*.anthropic.com"]


def test_allowlist_drops_empty_entries() -> None:
    req = CreateWorkspaceRequest(
        name="demo",
        egress_allowlist=["arxiv.org", "", "   "],
    )
    assert req.egress_allowlist == ["arxiv.org"]


def test_allowlist_rejects_entries_with_whitespace() -> None:
    with pytest.raises(ValidationError):
        CreateWorkspaceRequest(name="demo", egress_allowlist=["my host"])


def test_allowlist_none_passes_through() -> None:
    assert CreateWorkspaceRequest(name="demo", egress_allowlist=None).egress_allowlist is None
