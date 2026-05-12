"""``shell.exec`` — run a command inside the workspace and return its output."""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chompute.mcp.egress import EgressPolicy

DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_OUTPUT_BYTES = 256 * 1024
EGRESS_BLOCKED_EXIT_CODE = 126
CWD_OUTSIDE_WORKSPACE_EXIT_CODE = 126


class CwdEscapeError(ValueError):
    """Raised when ``cwd`` resolves outside the workspace root."""


@dataclass(frozen=True)
class ShellResult:
    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "stdout": self.stdout,
            "stderr": self.stderr,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
        }


class ShellTool:
    """Run shell commands inside the workspace's filesystem root."""

    def __init__(
        self,
        workspace_dir: Path,
        egress_policy: EgressPolicy | None = None,
    ) -> None:
        self._workspace_dir = workspace_dir
        self._egress = egress_policy or EgressPolicy(allowlist=None)

    def _resolve_cwd(self, cwd: str | None) -> Path:
        """Resolve ``cwd`` as workspace-relative; reject paths that escape.

        Absolute ``cwd`` arguments (e.g. ``/etc``) are stripped to relative
        before joining so the workspace root is never bypassed. Symlinks that
        resolve outside the workspace are also blocked.
        """
        if not cwd:
            return self._workspace_dir
        relative = cwd.lstrip("/")
        candidate = (self._workspace_dir / relative).resolve()
        workspace_root = self._workspace_dir.resolve()
        if candidate != workspace_root and workspace_root not in candidate.parents:
            raise CwdEscapeError(f"cwd '{cwd}' resolves outside workspace root")
        return candidate

    def exec(
        self,
        cmd: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> ShellResult:
        """Execute ``cmd`` and return captured output.

        Commands run with ``shell=False`` (tokenized via ``shlex``) inside
        ``workspace_dir`` unless an explicit ``cwd`` is supplied. ``env`` is
        merged onto the parent environment (caller keys win on conflict).
        ``timeout`` defaults to 30s and output is truncated at
        :data:`MAX_OUTPUT_BYTES`.

        When an egress allowlist is configured, the argv is scanned for
        ``http(s)://`` URLs and rejected if any host is not on the list. The
        check is heuristic (V1) — a command like ``bash -c "curl ..."`` will
        slip through; production deploys add a kernel-level rule on top.
        """
        argv = shlex.split(cmd)
        if not argv:
            return ShellResult(stdout="", stderr="empty command", exit_code=2)
        decision = self._egress.check_argv(argv)
        if not decision.allowed:
            return ShellResult(
                stdout="",
                stderr=decision.reason,
                exit_code=EGRESS_BLOCKED_EXIT_CODE,
            )
        try:
            work_cwd = self._resolve_cwd(cwd)
        except CwdEscapeError as exc:
            return ShellResult(
                stdout="",
                stderr=str(exc),
                exit_code=CWD_OUTSIDE_WORKSPACE_EXIT_CODE,
            )
        merged_env = {**os.environ, **(env or {})}
        try:
            completed = subprocess.run(
                argv,
                cwd=work_cwd,
                env=merged_env,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            partial_stdout = exc.stdout or ""
            if isinstance(partial_stdout, bytes):
                partial_stdout = partial_stdout.decode("utf-8", errors="replace")
            return ShellResult(
                stdout=partial_stdout.strip(),
                stderr=f"timed out after {timeout:.0f}s",
                exit_code=124,
                timed_out=True,
            )
        except FileNotFoundError as exc:
            return ShellResult(stdout="", stderr=str(exc), exit_code=127)
        return ShellResult(
            stdout=_truncate(completed.stdout),
            stderr=_truncate(completed.stderr),
            exit_code=completed.returncode,
        )


def _truncate(text: str) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= MAX_OUTPUT_BYTES:
        return text
    suffix = b"\n[... truncated]"
    return (encoded[: MAX_OUTPUT_BYTES - len(suffix)] + suffix).decode("utf-8", errors="replace")
