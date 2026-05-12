"""Generate a 5-scene horizontal image strip for the VLM demo.

Produces a 1280x256 PNG with five 256x256 panels, each a different stylised
scene (sunrise, beach, forest, city, night sky). Drop the result onto the
workspace disk (``~/.chompute/workspaces/<name>/disk/strip.png``) and call
the ``vision.sample_strip`` MCP tool against it — see [README.md](README.md)
for the runbook. Replace with your own strip for real demos.

Requires Pillow: ``uv pip install '.[vision]'``.
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

from PIL import Image, ImageDraw

FRAME_PX = 256
NUM_FRAMES = 5


def _sunrise(draw: ImageDraw.ImageDraw) -> None:
    for y in range(FRAME_PX):
        t = y / FRAME_PX
        r = int(255 * (1 - t * 0.4))
        g = int(180 * (1 - t * 0.2) + 60 * t)
        b = int(120 + 80 * t)
        draw.line([(0, y), (FRAME_PX, y)], fill=(r, g, b))
    draw.ellipse((150, 60, 220, 130), fill=(255, 220, 90))


def _beach(draw: ImageDraw.ImageDraw) -> None:
    draw.rectangle((0, 0, FRAME_PX, 140), fill=(135, 206, 235))
    draw.rectangle((0, 140, FRAME_PX, 200), fill=(64, 164, 223))
    draw.rectangle((0, 200, FRAME_PX, FRAME_PX), fill=(238, 214, 175))
    for cx, cy, r in [(40, 60, 14), (120, 40, 20), (200, 70, 12)]:
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255))


def _forest(draw: ImageDraw.ImageDraw) -> None:
    draw.rectangle((0, 0, FRAME_PX, FRAME_PX), fill=(34, 90, 34))
    rng = random.Random(42)
    for _ in range(60):
        x = rng.randint(0, FRAME_PX)
        y = rng.randint(0, FRAME_PX)
        h = rng.randint(40, 90)
        draw.polygon(
            [(x, y), (x - 12, y + h), (x + 12, y + h)],
            fill=(20 + rng.randint(0, 30), 90 + rng.randint(0, 60), 30),
        )


def _city(draw: ImageDraw.ImageDraw) -> None:
    draw.rectangle((0, 0, FRAME_PX, FRAME_PX), fill=(30, 30, 50))
    rng = random.Random(7)
    x = 0
    while x < FRAME_PX:
        w = rng.randint(28, 56)
        h = rng.randint(80, 200)
        draw.rectangle((x, FRAME_PX - h, x + w, FRAME_PX), fill=(50, 50, 80))
        for wy in range(FRAME_PX - h + 12, FRAME_PX - 6, 18):
            for wx in range(x + 6, x + w - 6, 12):
                if rng.random() < 0.55:
                    draw.rectangle((wx, wy, wx + 6, wy + 8), fill=(255, 220, 120))
        x += w + 2


def _night(draw: ImageDraw.ImageDraw) -> None:
    draw.rectangle((0, 0, FRAME_PX, FRAME_PX), fill=(8, 10, 30))
    rng = random.Random(99)
    for _ in range(120):
        x = rng.randint(0, FRAME_PX - 1)
        y = rng.randint(0, FRAME_PX - 1)
        s = rng.choice([1, 1, 1, 2])
        draw.rectangle((x, y, x + s, y + s), fill=(240, 240, 255))
    draw.ellipse((180, 30, 220, 70), fill=(220, 220, 230))


_SCENES = [_sunrise, _beach, _forest, _city, _night]


def build_strip() -> Image.Image:
    """Compose the 5 panels side-by-side into one horizontal strip."""
    strip = Image.new("RGB", (FRAME_PX * NUM_FRAMES, FRAME_PX), (0, 0, 0))
    for i, painter in enumerate(_SCENES):
        panel = Image.new("RGB", (FRAME_PX, FRAME_PX), (0, 0, 0))
        painter(ImageDraw.Draw(panel))
        strip.paste(panel, (i * FRAME_PX, 0))
    return strip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).parent / "strip.png",
        help="Output path (default: ./strip.png next to this script).",
    )
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    build_strip().save(args.out)
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
