"""Unit tests for JSON-RPC framing — parse error response with id=null."""

from __future__ import annotations

import io
import json

from chompute.mcp import jsonrpc


def test_parse_error_emits_response_with_null_id() -> None:
    out = io.StringIO()
    jsonrpc.write_error(None, jsonrpc.PARSE_ERROR, "parse error: bad json", stream=out)
    payload = json.loads(out.getvalue())
    assert payload["jsonrpc"] == "2.0"
    assert payload["id"] is None
    assert payload["error"]["code"] == jsonrpc.PARSE_ERROR


def test_read_requests_emits_parse_error_on_malformed_line(capsys) -> None:
    list(jsonrpc.read_requests(io.StringIO("{not valid json\n")))
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["id"] is None
    assert payload["error"]["code"] == jsonrpc.PARSE_ERROR


def test_write_result_still_skips_notifications() -> None:
    out = io.StringIO()
    jsonrpc.write_result(None, {"ok": True}, stream=out)
    # Notifications get no response on success.
    assert out.getvalue() == ""


def test_write_result_with_id_writes_payload() -> None:
    out = io.StringIO()
    jsonrpc.write_result(7, {"value": 1}, stream=out)
    payload = json.loads(out.getvalue())
    assert payload["id"] == 7
    assert payload["result"] == {"value": 1}
