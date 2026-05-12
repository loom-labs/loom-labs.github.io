"""Minimal JSON-RPC 2.0 framing over stdio.

Just enough of the protocol for an MCP-compatible server: line-delimited JSON
on stdin/stdout, request/response/notification shapes, standard error codes.
The full ``mcp`` SDK is heavier than this prototype needs; this stays in tree.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, TextIO

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


@dataclass(frozen=True)
class Request:
    id: int | str | None
    method: str
    params: dict[str, Any]

    @property
    def is_notification(self) -> bool:
        return self.id is None


class JsonRpcError(Exception):
    """Raised by tool handlers to surface a JSON-RPC error response."""

    def __init__(self, code: int, message: str, data: Any | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def read_requests(stream: TextIO | None = None) -> Iterator[Request]:
    """Yield one :class:`Request` per line read from ``stream``.

    Malformed lines emit a parse-error response (with ``id: null``) immediately
    and do not interrupt the generator. Stream defaults are resolved at call
    time so the function plays well with pytest's stdout capture.
    """
    src = stream if stream is not None else sys.stdin
    for raw in src:
        line = raw.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            write_error(None, PARSE_ERROR, f"parse error: {exc}")
            continue
        if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
            write_error(
                payload.get("id") if isinstance(payload, dict) else None,
                INVALID_REQUEST,
                "missing jsonrpc=2.0 envelope",
            )
            continue
        method = payload.get("method")
        if not isinstance(method, str):
            write_error(payload.get("id"), INVALID_REQUEST, "missing or invalid 'method'")
            continue
        params = payload.get("params", {})
        if not isinstance(params, dict):
            write_error(payload.get("id"), INVALID_PARAMS, "'params' must be an object")
            continue
        yield Request(id=payload.get("id"), method=method, params=params)


def write_result(
    request_id: int | str | None, result: Any, stream: TextIO | None = None
) -> None:
    """Write a successful JSON-RPC response."""
    if request_id is None:
        return  # notification, no response
    _emit({"jsonrpc": "2.0", "id": request_id, "result": result}, stream)


def write_error(
    request_id: int | str | None,
    code: int,
    message: str,
    data: Any | None = None,
    stream: TextIO | None = None,
) -> None:
    """Write a JSON-RPC error response.

    Per the JSON-RPC 2.0 spec, parse errors and invalid-request errors **must**
    be emitted with ``id: null`` so the client knows the server couldn't
    extract one. ``None`` here is rendered as ``null`` in the response.

    Callers that have a request object should suppress this for notifications
    (where ``id`` was intentionally absent) — see ``server.serve`` for the
    notification check.
    """
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    _emit({"jsonrpc": "2.0", "id": request_id, "error": error}, stream)


def _emit(payload: dict[str, Any], stream: TextIO | None) -> None:
    out = stream if stream is not None else sys.stdout
    out.write(json.dumps(payload, separators=(",", ":")) + "\n")
    out.flush()
