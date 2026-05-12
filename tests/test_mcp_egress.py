"""Tests for the egress allowlist enforcement."""

from __future__ import annotations

from pathlib import Path

from chompute.mcp.egress import EgressPolicy, parse_env
from chompute.mcp.tools.shell import EGRESS_BLOCKED_EXIT_CODE, ShellTool


def test_policy_unrestricted_by_default() -> None:
    policy = EgressPolicy(allowlist=None)
    assert policy.is_unrestricted is True
    assert policy.host_allowed("arxiv.org")
    assert policy.host_allowed("any-host.com")


def test_policy_allows_exact_host() -> None:
    policy = EgressPolicy(allowlist=["arxiv.org"])
    assert policy.host_allowed("arxiv.org") is True
    assert policy.host_allowed("anthropic.com") is False


def test_policy_allows_wildcard_subdomain() -> None:
    policy = EgressPolicy(allowlist=["*.arxiv.org"])
    assert policy.host_allowed("export.arxiv.org") is True
    assert policy.host_allowed("arxiv.org") is False  # bare host not matched by '*.x'


def test_policy_check_argv_finds_blocked_url() -> None:
    policy = EgressPolicy(allowlist=["arxiv.org"])
    decision = policy.check_argv(["curl", "https://evil.example.com/x"])
    assert decision.allowed is False
    assert decision.blocked_host == "evil.example.com"


def test_policy_check_argv_passes_allowed_url() -> None:
    policy = EgressPolicy(allowlist=["arxiv.org"])
    decision = policy.check_argv(["curl", "https://arxiv.org/abs/1234"])
    assert decision.allowed is True


def test_parse_env_none_means_unrestricted() -> None:
    assert parse_env(None).is_unrestricted is True


def test_parse_env_comma_list() -> None:
    policy = parse_env("arxiv.org,*.anthropic.com")
    assert policy.host_allowed("arxiv.org") is True
    assert policy.host_allowed("api.anthropic.com") is True
    assert policy.host_allowed("google.com") is False


def test_shell_blocks_disallowed_url(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path, egress_policy=EgressPolicy(allowlist=["arxiv.org"]))
    result = tool.exec("curl https://evil.example.com/x")
    assert result.exit_code == EGRESS_BLOCKED_EXIT_CODE
    assert "evil.example.com" in result.stderr


def test_shell_permits_allowed_command(tmp_path: Path) -> None:
    tool = ShellTool(tmp_path, egress_policy=EgressPolicy(allowlist=["arxiv.org"]))
    result = tool.exec("echo hello")  # no URL
    assert result.exit_code == 0
    assert result.stdout.strip() == "hello"
