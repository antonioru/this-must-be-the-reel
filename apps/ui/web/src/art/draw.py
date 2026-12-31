"""Draws the magic wand once in each style that a reel's icons can have.

It is drawn by the pens that draw those icons (styles.py of the creative-analysis skill): wand.svg
is the hand-drawn one, wand-<style>.png the others. They are the samples beside "Icon style".

The page's own icons (logo.svg, upload.svg, sky.svg and the rest) are not drawn here: they are
written by hand, see docs/design.md.

Run: uv run python apps/ui/web/src/art/draw.py
"""

import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[4] / ".claude/skills/creative-analysis"))
from hand import AMBER, CREAM, INK, PINK, Hand, heart  # noqa: E402
from styles import STYLES  # noqa: E402


def star(r: float, inner: float = 0.45, n: int = 5) -> list[tuple[float, float]]:
    """The corners of a star about 0, 0 with `n` points."""
    a = [np.pi * i / n - np.pi / 2 for i in range(2 * n)]
    return [
        (
            np.cos(t) * r * (1 if i % 2 == 0 else inner),
            np.sin(t) * r * (1 if i % 2 == 0 else inner),
        )
        for i, t in enumerate(a)
    ]


def wand(h: Hand) -> None:
    """The magic wand, with a star, sparks and a heart."""
    with h.turned(62, 214, -45):
        h.poly([(0, -13), (150, -11), (150, 11), (0, 13)], INK)
        h.poly([(118, -12), (150, -11), (150, 11), (118, 12)], CREAM, 5)
    with h.turned(188, 82, 12):
        h.poly(star(66), AMBER)
    for x, y, a in ((84, 52, 40), (112, 24, 65), (232, 168, 40), (206, 188, 70)):
        h.dash(x, y, a, 24, 8)
    heart(h, 60, 112, 0.7, PINK, 5)


if __name__ == "__main__":
    for style, pen in STYLES.items():
        h = pen("wand")
        wand(h)
        if pen is Hand:
            (HERE / "wand.svg").write_text(h.svg())
            continue
        p = h.picture(2)
        # well above the size the page shows it at
        p = cv2.resize(
            p, (round(256 * p.shape[1] / p.shape[0]), 256), interpolation=cv2.INTER_AREA
        )
        cv2.imwrite(str(HERE / f"wand-{style}.png"), p, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    print(", ".join(STYLES))
