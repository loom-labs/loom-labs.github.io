"""Tests for ``chompute.mcp.tools.vision`` — the VisionTool slicing helper."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest

from chompute.mcp.tools.filesystem import PathTraversalError
from chompute.mcp.tools.vision import (
    StripTooSmallError,
    VisionTool,
)


def _write_strip(path: Path, size: tuple[int, int]) -> None:
    from PIL import Image

    Image.new("RGB", size, (0, 0, 0)).save(path)


def _decode_png(b64: str) -> tuple[int, int]:
    """Return (width, height) for a base64 PNG."""
    from PIL import Image

    return Image.open(io.BytesIO(base64.b64decode(b64))).size


def test_sample_strip_horizontal_yields_equal_crops(tmp_path: Path) -> None:
    strip = tmp_path / "h.png"
    _write_strip(strip, (1000, 200))

    blocks = VisionTool(tmp_path).sample_strip("h.png", 5)

    assert len(blocks) == 5
    for block in blocks:
        assert block.mime_type == "image/png"
        # 1000 / 5 = 200, full height.
        assert _decode_png(block.data) == (200, 200)


def test_sample_strip_vertical_slices_along_y(tmp_path: Path) -> None:
    strip = tmp_path / "v.png"
    _write_strip(strip, (200, 1000))

    blocks = VisionTool(tmp_path).sample_strip("v.png", 4)

    assert len(blocks) == 4
    for block in blocks:
        assert _decode_png(block.data) == (200, 250)


def test_sample_strip_accepts_leading_slash(tmp_path: Path) -> None:
    strip = tmp_path / "h.png"
    _write_strip(strip, (300, 100))

    blocks = VisionTool(tmp_path).sample_strip("/h.png", 3)
    assert len(blocks) == 3


def test_sample_strip_rejects_path_traversal(tmp_path: Path) -> None:
    """PathTraversalError matches FilesystemTool's behaviour so the MCP
    dispatcher maps the error to INVALID_PARAMS, not INTERNAL_ERROR."""
    outside = tmp_path.parent / "evil.png"
    _write_strip(outside, (200, 200))
    try:
        with pytest.raises(PathTraversalError, match="escapes workspace"):
            VisionTool(tmp_path).sample_strip("../evil.png", 2)
    finally:
        outside.unlink()


def test_sample_strip_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        VisionTool(tmp_path).sample_strip("ghost.png", 2)


def test_sample_strip_rejects_out_of_range_count(tmp_path: Path) -> None:
    strip = tmp_path / "h.png"
    _write_strip(strip, (1000, 200))
    tool = VisionTool(tmp_path)
    with pytest.raises(ValueError, match="count must be"):
        tool.sample_strip("h.png", 0)
    with pytest.raises(ValueError, match="count must be"):
        tool.sample_strip("h.png", 999)


def test_sample_strip_rejects_strip_too_small(tmp_path: Path) -> None:
    strip = tmp_path / "thin.png"
    # Long axis is 16px; ``count=20`` is within the global max (32) but
    # exceeds the strip's resolution, so StripTooSmallError fires.
    _write_strip(strip, (8, 16))
    with pytest.raises(StripTooSmallError):
        VisionTool(tmp_path).sample_strip("thin.png", 20)
