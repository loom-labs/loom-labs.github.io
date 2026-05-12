"""``vision.*`` — image utilities exposed as MCP tools.

The only tool today is ``vision.sample_strip``: it loads an image strip from
the workspace disk, slices it at ``count`` equal intervals along its long
axis, and returns the slices as MCP ``image`` content blocks. The agent
client forwards those blocks straight into the next user message so a VLM
(e.g. ``chompute-advanced``) can describe each scene.

Pillow is imported lazily so the rest of the MCP server keeps running when
the ``[vision]`` extra isn't installed — calling the tool without it raises
a clear error the dispatcher converts to a JSON-RPC error.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chompute.mcp.tools.filesystem import PathTraversalError

MAX_FRAMES = 32
MIN_FRAMES = 1
PNG_MIME = "image/png"


class VisionNotInstalledError(RuntimeError):
    """Raised when a vision method is called but Pillow is not available."""


class StripTooSmallError(ValueError):
    """Raised when the strip's long axis is smaller than the requested count."""


@dataclass(frozen=True)
class ImageBlock:
    """An MCP ``image`` content block — base64 data plus its MIME type."""

    data: str
    mime_type: str

    def to_mcp(self) -> dict[str, Any]:
        return {"type": "image", "data": self.data, "mimeType": self.mime_type}


class VisionTool:
    """Per-workspace image utilities rooted at ``workspace_dir``."""

    def __init__(self, workspace_dir: Path) -> None:
        self._root = workspace_dir.resolve()

    def sample_strip(self, path: str, count: int) -> list[ImageBlock]:
        """Slice ``path`` into ``count`` equal crops along its long axis.

        Treats incoming paths as workspace-relative (``/`` is the workspace
        root). Returns one PNG-encoded ``ImageBlock`` per slice in order.
        """
        if count < MIN_FRAMES or count > MAX_FRAMES:
            raise ValueError(f"count must be between {MIN_FRAMES} and {MAX_FRAMES}, got {count}")
        image_module = _require_pillow()
        # ``with Image.open(...)`` so the underlying file descriptor closes
        # deterministically. A long-lived MCP subprocess can call
        # sample_strip many times before GC, and leaving handles open until
        # collection would slowly exhaust the FD limit.
        with image_module.open(self._resolve(path)) as raw:
            strip = raw.convert("RGB")
        horizontal = strip.width >= strip.height
        span = strip.width if horizontal else strip.height
        if count > span:
            raise StripTooSmallError(
                f"strip is {span}px on its long axis — cannot sample {count} frames"
            )
        step = span / count
        blocks: list[ImageBlock] = []
        for i in range(count):
            lo = round(i * step)
            hi = round((i + 1) * step)
            box = (lo, 0, hi, strip.height) if horizontal else (0, lo, strip.width, hi)
            blocks.append(_encode_png(strip.crop(box)))
        return blocks

    def _resolve(self, path: str) -> Path:
        # Mirror :class:`FilesystemTool._resolve` so MCP clients get the same
        # ``PathTraversalError`` → ``INVALID_PARAMS`` mapping on escape attempts
        # rather than a generic ``ValueError`` → ``INTERNAL_ERROR``.
        rel = path.lstrip("/")
        absolute = (self._root / rel).resolve()
        if self._root not in absolute.parents and absolute != self._root:
            raise PathTraversalError(f"path '{path}' escapes workspace root")
        if not absolute.exists():
            raise FileNotFoundError(f"image not found: {path}")
        return absolute


def _require_pillow() -> Any:
    try:
        from PIL import Image
    except ImportError as exc:
        raise VisionNotInstalledError(
            "Pillow is not installed — install the vision extra: `pip install '.[vision]'`"
        ) from exc
    return Image


def _encode_png(frame: Any) -> ImageBlock:
    buf = io.BytesIO()
    frame.save(buf, format="PNG")
    return ImageBlock(
        data=base64.b64encode(buf.getvalue()).decode("ascii"),
        mime_type=PNG_MIME,
    )
