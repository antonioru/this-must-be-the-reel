"""The pen that draws a reel's icons in the look their owner chose.

Lumpy shapes in a few flat colours under a brush-pen line of uneven width, a little texture from
short ticks, and a cream paper edge so that the icon reads over any footage. Nothing is geometric:
every line is shaken a little, the same way every run (the name given to a Hand is its seed).
SKILL.md says when to use it; hand_examples.py draws fifteen icons with it, and hand_examples.png
shows them.

    # one Hand an icon
    h = Hand("cup")
    # round and lumpy: filled, then gone round with the pen
    h.blob(rounded(40, 60, 150, 150, 26), AMBER)
    # with corners: each side a stroke of its own
    h.poly([(60, 20), (170, 24), (150, 60), (80, 60)], CREAM)
    # a stroke through the points
    h.line([(190, 90), (232, 112), (190, 150)])
    # hand lettering
    write(h, "TO GO", 70, 110, 34)
    # how wide and how high it came out, its paper edge included
    print(h.size())
    # the file's text, in a box that just holds what was drawn
    svg = h.svg()

All it has. A point is (x, y) in the SVG's own units, y downwards. A colour is one of the eight
named below, or None for a shape that is only gone round.

Shapes:

h.blob(points, colour)
    Round and lumpy, through the points. circle(cx, cy, rx, ry) and rounded(x, y, w, h, r) give the
    points of a round shape and of a round box.
h.poly(corners, colour)
    Straight sides, each a stroke that runs a little past its corners.
h.sides(runs, colour)
    Corners too, but each side bends through its own points: a blade, a flame.
h.band(points, wide, colour)
    A fat line with inked sides: a road, the shaft of an arrow.
heart(h, cx, cy, s)
    A heart, 52 s wide.

Strokes:

h.line(points, w)
    A brush stroke through the points, w wide (the pen's own 7 if left out).
h.dash(x, y, angle, length, w, colour)
    A short tick about x, y. In degrees: 0 lies along x, 90 upright.
h.dot(x, y, r, colour)
    A small round spot with no line round it: an eye, a cheek, a rivet.

Words:

write(h, text, x, y, size)
    Capitals, digits and ! ? + - . : % $, `size` high, from their top left.
span(text, size)
    How wide write() draws them.

Placing, the file, and by hand:

with h.turned(x, y, angle, scale):
    What is drawn inside is moved to x, y, turned (clockwise) and scaled: draw a thing about 0, 0
    and put it where it goes.
h.svg(), h.size()
    The file, and how wide and how high what was drawn is.
h.shake(spline(points)), h.fill(line, colour), h.ink(line, w)
    The steps the shapes are made of.

The pen is 7 wide unless you say so: 5 for a small shape inside a larger one, 3 to 4 for a tick of
texture, 8 or more for a mark that has to carry on its own. The paper edge is 6 wide all round: a
gap under 12 between two parts, or inside a loop, fills with paper, and a small mark that stands
apart becomes a scrap of its own. Draw an icon about as wide (h.size()) as it shows in pixels of
the 720 wide frame, its `width` x 720, and the pen and the edge come out about as wide in every
icon of the reel: the examples are shown at 0.85 to 1.35 pixels a unit.

It checks itself: .venv/bin/python .claude/skills/creative-analysis/hand.py
"""

from __future__ import annotations

import zlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import numpy as np
from numpy.typing import ArrayLike

INK = "#2a211d"
CREAM = "#f7f3ee"
AMBER = "#fdb50c"
ORANGE = "#f8690e"
PURPLE = "#917cbb"
BROWN = "#7d6d62"
PINK = "#eb3e87"
RED = "#f82140"
STEP = 2.0  # units between the points of a line


def spline(pts: ArrayLike, closed: bool = False) -> np.ndarray:
    """A smooth line through the points (Catmull-Rom), a point every STEP units.

    Two points: a straight line.
    """
    p = np.asarray(pts, float)
    q = (
        np.vstack([p[-1], p, p[:2]])
        if closed
        else np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    )
    out = []
    for a, b, c, e in zip(q, q[1:], q[2:], q[3:]):
        t = np.linspace(0, 1, max(2, int(np.linalg.norm(c - b) / STEP)), endpoint=False)[:, None]
        out.append(
            0.5
            * (
                2 * b
                + (c - a) * t
                + (2 * a - 5 * b + 4 * c - e) * t**2
                + (3 * b - a - 3 * c + e) * t**3
            )
        )
    return np.vstack(out) if closed else np.vstack([*out, p[-1]])


def circle(
    cx: float, cy: float, rx: float, ry: float | None = None, n: int = 9, turn: float = 0.0
) -> np.ndarray:
    """The points of a round shape, for a blob."""
    a = np.linspace(0, 2 * np.pi, n, endpoint=False) + turn
    return np.stack([cx + rx * np.cos(a), cy + (ry or rx) * np.sin(a)], 1)


def rounded(x: float, y: float, w: float, h: float, r: float) -> np.ndarray:
    """The points of a box with round corners, for a blob."""
    k = r * 0.3
    return np.array(
        [
            (x + r, y),
            (x + w / 2, y),
            (x + w - r, y),
            (x + w - k, y + k),
            (x + w, y + r),
            (x + w, y + h / 2),
            (x + w, y + h - r),
            (x + w - k, y + h - k),
            (x + w - r, y + h),
            (x + w / 2, y + h),
            (x + r, y + h),
            (x + k, y + h - k),
            (x, y + h - r),
            (x, y + h / 2),
            (x, y + r),
            (x + k, y + k),
        ],
        float,
    )


def _d(p: np.ndarray) -> str:
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p)


def _along(p: np.ndarray) -> np.ndarray:
    return np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])


class Hand:
    """A pen, for one icon. Its name is the seed of how it shakes."""

    def __init__(self, name: str, wobble: float = 2.0, pen: float = 7.0) -> None:
        self.rng = np.random.default_rng(zlib.crc32(name.encode()))
        self.wobble = wobble
        self.pen = pen
        self.out: list[str] = []
        # what a pen's width is times, inside something drawn larger or smaller: see turned
        self.k = 1.0
        # where what is drawn now lands on the page; all it covers
        self.m, self.lo, self.hi = np.eye(3), None, None

    # ---------- how a hand moves ----------

    def _noise(
        self,
        s: np.ndarray,
        length: float,
        waves: tuple[float, float] = (120, 52),
        closed: bool = False,
    ) -> np.ndarray:
        """Smooth noise along a line, about -1 to 1.

        A few waves of these lengths, each begun anywhere.
        """
        out = np.zeros_like(s)
        for k, lam in enumerate(waves):
            f = (
                max(1, round(length / lam)) / length
                if closed
                else 1 / (lam * self.rng.uniform(0.8, 1.25))
            )
            out += 0.6**k * np.sin(2 * np.pi * (f * s + self.rng.random()))
        return out / sum(0.6**k for k in range(len(waves)))

    @staticmethod
    def _normals(p: np.ndarray, closed: bool) -> np.ndarray:
        t = np.roll(p, -1, 0) - np.roll(p, 1, 0) if closed else np.gradient(p, axis=0)
        t = t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
        return np.stack([-t[:, 1], t[:, 0]], 1)

    def shake(
        self, p: np.ndarray, closed: bool = False, amp: float | None = None, pinned: bool = False
    ) -> np.ndarray:
        """The line as a hand draws it: off its course by amp units here and there.

        pinned: not at its two ends.
        """
        s = _along(p)
        length = s[-1] + (np.linalg.norm(p[0] - p[-1]) if closed else 0)
        off = (
            (self.wobble if amp is None else amp) * self.k * self._noise(s, length, closed=closed)
        )
        if pinned:
            off = off * np.clip(np.sin(np.pi * s / max(s[-1], 1e-9)), 0, 1) ** 0.5
        return p + self._normals(p, closed) * off[:, None]

    # ---------- what it leaves ----------

    def _seen(self, p: np.ndarray) -> None:
        """Keeps count of what the page holds: these points, where they land on it."""
        q = p @ self.m[:2, :2].T + self.m[:2, 2]
        self.lo = q.min(0) if self.lo is None else np.minimum(self.lo, q.min(0))
        self.hi = q.max(0) if self.hi is None else np.maximum(self.hi, q.max(0))

    def fill(self, p: np.ndarray, colour: str, holes: Sequence[np.ndarray] = ()) -> None:
        """The inside of a closed line, in a colour.

        holes: closed lines inside it that stay empty.
        """
        self._seen(p)
        self.out.append(
            f'<path d="{_d(p)}Z{"".join(_d(q) + "Z" for q in holes)}" fill="{colour}" '
            'fill-rule="evenodd"/>'
        )

    def ink(
        self, p: np.ndarray, w: float | None = None, closed: bool = False, colour: str = INK
    ) -> None:
        """A brush-pen stroke along the line.

        Its width comes and goes, and it thins out where the pen lands and lifts. `closed`: it ends
        a little past where it began, as a pen that goes round does.
        """
        w = (self.pen if w is None else w) * self.k
        if closed:
            p = np.vstack([p, p[: max(2, int(10 / STEP))]])
        s = _along(p)
        ends = np.minimum(1, np.minimum(s, s[-1] - s) / max(min(12.0, s[-1] / 3), 1e-9))
        width = w * (1 + 0.3 * self._noise(s, s[-1], (80, 34))) * (0.3 + 0.7 * ends**0.6)
        width = width * (1 + 0.06 * self._noise(s, s[-1], (9, 5)))  # a brush's ragged edge
        n = self._normals(p, False) * width[:, None] / 2
        edge = np.vstack([p + n, (p - n)[::-1]])
        self._seen(edge)
        self.out.append(f'<path d="{_d(edge)}Z" fill="{colour}"/>')

    def blob(
        self,
        pts: ArrayLike,
        colour: str | None = None,
        w: float | None = None,
        ink: bool = True,
        holes: Sequence[np.ndarray] = (),
    ) -> np.ndarray:
        """A round, lumpy shape through the points: filled, then gone round with the pen."""
        pts = np.asarray(pts, float)
        # a small shape is not shaken out of its form
        amp = min(self.wobble, 0.05 * float(np.ptp(pts, 0).max()))
        p = self.shake(spline(pts + self.rng.normal(0, amp * 0.5, pts.shape), True), True, amp)
        if colour:
            self.fill(p, colour, holes)
        if ink:
            self.ink(p, w, True)
        return p

    def sides(
        self,
        runs: Sequence[ArrayLike],
        colour: str | None = None,
        w: float | None = None,
        over: float = 3.0,
        ink: bool = True,
    ) -> None:
        """A shape with corners whose sides may bend.

        Each run of points is one side, from a corner to the next, where the next run begins. Each
        side is a stroke of its own that runs a little past its corners, as a hand draws a box.
        """
        lines = [self.shake(spline(r), pinned=True) for r in runs]
        if colour:
            self.fill(np.vstack(lines), colour)
        for side in lines if ink else ():
            a, b = (side[0] - side[1]) / STEP, (side[-1] - side[-2]) / STEP
            self.ink(
                np.vstack(
                    [
                        side[0] + a * over * self.rng.uniform(0.3, 1.3),
                        side,
                        side[-1] + b * over * self.rng.uniform(0.3, 1.3),
                    ]
                ),
                w,
            )

    def poly(
        self,
        pts: ArrayLike,
        colour: str | None = None,
        w: float | None = None,
        over: float = 3.0,
        ink: bool = True,
    ) -> None:
        """A shape with corners and straight sides, drawn as sides() draws them."""
        pts = np.asarray(pts, float)
        pts = pts + self.rng.normal(0, self.wobble * 0.5, pts.shape)  # no two corners alike
        self.sides([[a, b] for a, b in zip(pts, np.roll(pts, -1, 0))], colour, w, over, ink)

    def band(self, pts: ArrayLike, wide: float, colour: str) -> None:
        """A fat line through the points: filled, its two sides inked, and its beginning."""
        c = self.shake(spline(pts))
        n = self._normals(c, False) * wide / 2
        self.fill(np.vstack([c + n, (c - n)[::-1]]), colour)
        self.ink(c + n)
        self.ink(c - n)
        self.ink(spline([(c + n)[0], (c - n)[0]]))

    def line(
        self, pts: ArrayLike, w: float | None = None, colour: str = INK, amp: float | None = None
    ) -> None:
        """A brush stroke through the points, w wide (the pen's own width if left out).

        amp: how far it may stray.
        """
        self.ink(self.shake(spline(pts), amp=amp), w, colour=colour)

    def dash(
        self, x: float, y: float, angle: float, length: float, w: float = 4.0, colour: str = INK
    ) -> None:
        """A short tick, for texture: its middle at x, y, `length` long and w wide.

        angle is in degrees: 0 lies along x and 90 stands upright. It is never quite the angle or
        the length asked for.
        """
        a = np.radians(angle + self.rng.normal(0, 6))
        v = np.array([np.cos(a), np.sin(a)]) * length * self.rng.uniform(0.8, 1.2) / 2
        self.ink(spline([(x, y) - v, (x, y) + v]), w, colour=colour)

    def dot(self, x: float, y: float, r: float, colour: str = INK) -> None:
        """A small round spot of colour, r its radius, with no line round it.

        An eye, a cheek, a rivet.
        """
        self.blob(circle(x, y, r, n=6, turn=self.rng.random() * 6), colour, ink=False)

    @contextmanager
    def turned(self, x: float, y: float, angle: float = 0.0, scale: float = 1.0) -> Iterator[None]:
        """Move what is drawn inside to x, y, turned by `angle` degrees, and scale it.

        Clockwise, as the page shows it. Draw a thing about 0, 0 and put it where it goes. The pen
        is not scaled: one pen draws the large and the small, so a line is as wide inside as
        outside.
        """
        c, s = np.cos(np.radians(angle)) * scale, np.sin(np.radians(angle)) * scale
        start, m = len(self.out), self.m
        self.k, self.m = self.k / scale, m @ np.array([[c, -s, x], [s, c, y], [0.0, 0.0, 1.0]])
        yield
        self.k, self.m = self.k * scale, m
        self.out[start:] = [
            f'<g transform="translate({x} {y}) rotate({angle}) '
            f'scale({scale})">{"".join(self.out[start:])}</g>'
        ]

    def size(self, edge: float = 6.0) -> tuple[float, float]:
        """How wide and how high what was drawn is, its paper edge included.

        The frame shows that width as the overlay's `width` x 720 pixels.
        """
        w, h = self.hi - self.lo + 2 * edge
        return float(w), float(h)

    def svg(self, edge: float = 6.0) -> str:
        """The icon's file: what was drawn, in a box that just holds it.

        It is on a paper edge `edge` units wide (0: none), so that it reads over any footage.
        """
        body = "".join(self.out)
        if edge:
            body = (
                '<defs><filter id="paper" x="-30%" y="-30%" width="160%" height="160%">'
                f'<feMorphology in="SourceAlpha" operator="dilate" radius="{edge}" result="fat"/>'
                f'<feFlood flood-color="{CREAM}"/><feComposite in2="fat" operator="in" '
                'result="edge"/><feMerge><feMergeNode in="edge"/><feMergeNode '
                'in="SourceGraphic"/></feMerge></filter></defs><g '
                f'filter="url(#paper)">{body}</g>'
            )
        (x, y), (w, h) = self.lo - edge - 2, self.hi - self.lo + 2 * edge + 4
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x:.1f} {y:.1f} {w:.1f} '
            f'{h:.1f}">{body}</svg>\n'
        )


def heart(
    h: Hand, cx: float, cy: float, s: float = 1.0, colour: str = RED, w: float | None = 5.0
) -> None:
    """A heart about 52 s wide: two strokes, from the dip at its top down to its point."""
    half = np.array([(0, -9), (9, -21), (23, -18), (26, -2), (13, 14), (0, 25)], float) * s
    a, b = (h.shake(spline(half * (k, 1) + (cx, cy)), amp=0.8 * s, pinned=True) for k in (-1, 1))
    h.fill(np.vstack([a, b[::-1]]), colour)
    if w:
        h.ink(a, w)
        h.ink(b, w)


# each one: how wide it is, then its strokes, on a square 1 high. True: a round stroke. One point:
# a dot
LETTERS = {
    "A": (0.9, [(False, [(0, 1), (0.48, 0), (1, 1)]), (False, [(0.2, 0.62), (0.8, 0.62)])]),
    "B": (
        0.78,
        [
            (False, [(0, 0), (0, 1)]),
            (True, [(0, 0), (0.62, 0.03), (0.88, 0.25), (0.62, 0.47), (0, 0.48)]),
            (True, [(0, 0.48), (0.7, 0.5), (1, 0.75), (0.7, 0.98), (0, 1)]),
        ],
    ),
    "C": (
        0.85,
        [(True, [(0.97, 0.2), (0.55, 0), (0.1, 0.25), (0.05, 0.72), (0.5, 1), (0.97, 0.82)])],
    ),
    "D": (
        0.85,
        [
            (False, [(0, 0), (0, 1)]),
            (True, [(0, 0), (0.62, 0.06), (1, 0.5), (0.62, 0.94), (0, 1)]),
        ],
    ),
    "E": (0.7, [(False, [(1, 0), (0, 0), (0, 1), (1, 1)]), (False, [(0, 0.5), (0.8, 0.5)])]),
    "F": (0.68, [(False, [(1, 0), (0, 0), (0, 1)]), (False, [(0, 0.5), (0.78, 0.5)])]),
    "G": (
        0.9,
        [
            (
                True,
                [
                    (0.95, 0.2),
                    (0.55, 0),
                    (0.1, 0.25),
                    (0.05, 0.7),
                    (0.5, 1),
                    (0.95, 0.82),
                    (0.97, 0.52),
                    (0.55, 0.52),
                ],
            )
        ],
    ),
    "H": (
        0.82,
        [(False, [(0, 0), (0, 1)]), (False, [(1, 0), (1, 1)]), (False, [(0, 0.5), (1, 0.5)])],
    ),
    "I": (0.12, [(False, [(0.5, 0), (0.5, 1)])]),
    "J": (
        0.62,
        [(True, [(0.9, 0), (0.9, 0.35), (0.9, 0.7), (0.66, 0.97), (0.3, 0.98), (0.02, 0.74)])],
    ),
    "K": (
        0.8,
        [
            (False, [(0, 0), (0, 1)]),
            (False, [(0.95, 0), (0.05, 0.56)]),
            (False, [(0.32, 0.4), (1, 1)]),
        ],
    ),
    "L": (0.65, [(False, [(0, 0), (0, 1), (1, 1)])]),
    "M": (1.1, [(False, [(0, 1), (0.04, 0), (0.5, 0.7), (0.96, 0), (1, 1)])]),
    "N": (0.85, [(False, [(0, 1), (0, 0), (1, 1), (1, 0)])]),
    "O": (
        0.9,
        [
            (
                True,
                [
                    (0.5, 0),
                    (0.05, 0.3),
                    (0.1, 0.8),
                    (0.5, 1),
                    (0.95, 0.7),
                    (0.9, 0.2),
                    (0.52, 0.0),
                ],
            )
        ],
    ),
    "P": (
        0.75,
        [
            (False, [(0, 1), (0, 0)]),
            (True, [(0, 0), (0.7, 0.04), (1, 0.28), (0.7, 0.53), (0, 0.55)]),
        ],
    ),
    "Q": (
        0.9,
        [
            (
                True,
                [
                    (0.5, 0),
                    (0.05, 0.3),
                    (0.1, 0.8),
                    (0.5, 1),
                    (0.95, 0.7),
                    (0.9, 0.2),
                    (0.52, 0.0),
                ],
            ),
            (False, [(0.6, 0.72), (1.02, 1.08)]),
        ],
    ),
    "R": (
        0.8,
        [
            (False, [(0, 1), (0, 0)]),
            (True, [(0, 0), (0.7, 0.04), (0.95, 0.27), (0.7, 0.5), (0, 0.52)]),
            (False, [(0.35, 0.52), (1, 1)]),
        ],
    ),
    "S": (
        0.72,
        [
            (
                True,
                [
                    (0.92, 0.18),
                    (0.52, 0),
                    (0.1, 0.2),
                    (0.3, 0.47),
                    (0.78, 0.6),
                    (0.92, 0.82),
                    (0.5, 1),
                    (0.05, 0.84),
                ],
            )
        ],
    ),
    "T": (0.8, [(False, [(0, 0), (1, 0)]), (False, [(0.5, 0), (0.5, 1)])]),
    "U": (
        0.82,
        [(True, [(0, 0), (0, 0.4), (0.04, 0.75), (0.5, 1), (0.96, 0.75), (1, 0.4), (1, 0)])],
    ),
    "V": (0.85, [(False, [(0, 0), (0.5, 1), (1, 0)])]),
    "W": (1.1, [(False, [(0, 0), (0.24, 1), (0.5, 0.35), (0.76, 1), (1, 0)])]),
    "X": (0.8, [(False, [(0, 0), (1, 1)]), (False, [(1, 0), (0, 1)])]),
    "Y": (0.8, [(False, [(0, 0), (0.5, 0.5), (1, 0)]), (False, [(0.5, 0.5), (0.5, 1)])]),
    "Z": (0.78, [(False, [(0, 0), (1, 0), (0, 1), (1, 1)])]),
    "0": (
        0.72,
        [
            (
                True,
                [
                    (0.5, 0),
                    (0.06, 0.28),
                    (0.06, 0.74),
                    (0.5, 1),
                    (0.94, 0.72),
                    (0.94, 0.26),
                    (0.52, 0),
                ],
            )
        ],
    ),
    "1": (0.3, [(False, [(0, 0.25), (0.7, 0), (0.7, 1)])]),
    "2": (
        0.7,
        [
            (True, [(0.05, 0.25), (0.45, 0), (0.9, 0.25), (0.5, 0.65), (0.05, 1)]),
            (False, [(0.05, 1), (1, 1)]),
        ],
    ),
    "3": (
        0.68,
        [
            (True, [(0.05, 0.14), (0.5, 0), (0.92, 0.22), (0.5, 0.47)]),
            (True, [(0.5, 0.47), (0.98, 0.7), (0.52, 1), (0.02, 0.86)]),
        ],
    ),
    "4": (0.75, [(False, [(0.72, 1), (0.72, 0), (0, 0.68), (1, 0.68)])]),
    "5": (
        0.7,
        [
            (False, [(0.9, 0), (0.12, 0), (0.06, 0.44)]),
            (True, [(0.06, 0.44), (0.5, 0.36), (0.95, 0.62), (0.6, 0.98), (0.04, 0.88)]),
        ],
    ),
    "6": (
        0.72,
        [
            (
                True,
                [
                    (0.86, 0.06),
                    (0.4, 0.1),
                    (0.08, 0.5),
                    (0.2, 0.92),
                    (0.6, 1),
                    (0.94, 0.74),
                    (0.62, 0.48),
                    (0.12, 0.62),
                ],
            )
        ],
    ),
    "7": (0.7, [(False, [(0, 0), (1, 0), (0.36, 1)])]),
    "8": (
        0.7,
        [
            (
                True,
                [
                    (0.5, 0.47),
                    (0.12, 0.24),
                    (0.5, 0),
                    (0.88, 0.24),
                    (0.5, 0.47),
                    (0.06, 0.74),
                    (0.5, 1),
                    (0.94, 0.74),
                    (0.5, 0.47),
                ],
            )
        ],
    ),
    "9": (
        0.72,
        [
            (
                True,
                [
                    (0.9, 0.36),
                    (0.5, 0.52),
                    (0.08, 0.3),
                    (0.42, 0),
                    (0.86, 0.14),
                    (0.92, 0.5),
                    (0.6, 0.94),
                    (0.14, 0.96),
                ],
            )
        ],
    ),
    "!": (0.14, [(False, [(0.5, 0), (0.5, 0.66)]), (False, [(0.5, 0.95)])]),
    "?": (
        0.62,
        [
            (True, [(0.04, 0.22), (0.45, 0), (0.92, 0.22), (0.56, 0.5), (0.48, 0.7)]),
            (False, [(0.48, 0.95)]),
        ],
    ),
    "'": (0.12, [(False, [(0.6, 0), (0.4, 0.24)])]),
    ",": (0.16, [(False, [(0.6, 0.88), (0.2, 1.14)])]),
    "+": (0.6, [(False, [(0, 0.52), (1, 0.52)]), (False, [(0.5, 0.2), (0.5, 0.84)])]),
    "-": (0.5, [(False, [(0, 0.55), (1, 0.55)])]),
    ".": (0.14, [(False, [(0.5, 0.95)])]),
    ":": (0.14, [(False, [(0.5, 0.34)]), (False, [(0.5, 0.9)])]),
    "%": (
        0.95,
        [
            (False, [(0.84, 0), (0.16, 1)]),
            (True, [(0.2, 0.0), (0.0, 0.18), (0.2, 0.38), (0.4, 0.2), (0.22, 0.0)]),
            (True, [(0.8, 0.62), (0.6, 0.8), (0.8, 1.0), (1.0, 0.82), (0.82, 0.62)]),
        ],
    ),
    "$": (
        0.72,
        [
            (
                True,
                [
                    (0.92, 0.18),
                    (0.52, 0),
                    (0.1, 0.2),
                    (0.3, 0.47),
                    (0.78, 0.6),
                    (0.92, 0.82),
                    (0.5, 1),
                    (0.05, 0.84),
                ],
            ),
            (False, [(0.5, -0.14), (0.5, 1.14)]),
        ],
    ),
}


def span(text: str, size: float = 40, gap: float = 0.24) -> float:
    """How wide write() draws the words, first stroke to last.

    To centre them, or to size the card they go on.
    """
    return (
        sum(size * 0.45 if c == " " else (LETTERS[c][0] + gap) * size for c in text.upper())
        - gap * size
    )


def write(
    h: Hand,
    text: str,
    x: float,
    y: float,
    size: float = 40,
    pen: float = 6.0,
    colour: str = INK,
    gap: float = 0.24,
) -> float:
    """Hand lettering: capitals `size` units high from x, y (their top left), in a pen `pen` wide.

    Returns where the next letter would begin: a gap (`gap` of the size) past the last one.
    """
    text = text.upper()
    unknown = "".join(sorted(set(text) - set(LETTERS) - {" "}))
    if unknown:
        raise ValueError(f"write() has no strokes for {unknown!r}: it knows {''.join(LETTERS)}")
    for c in text:
        if c == " ":
            x += size * 0.45
            continue
        wide, strokes = LETTERS[c]
        dy = h.rng.normal(0, size * 0.03)  # no two letters stand alike
        for smooth, pts in strokes:
            p = np.array(pts, float) * (wide * size, size) + (x, y + dy)
            if len(p) == 1:
                h.dot(*p[0], pen * 0.58, colour)
                continue
            line = spline(p) if smooth else np.vstack([spline([a, b]) for a, b in zip(p, p[1:])])
            h.ink(h.shake(line, amp=0.6), pen, colour=colour)
        x += (wide + gap) * size
    return x


if __name__ == "__main__":  # the smallest check that fails when the pen breaks
    import cv2
    import resvg_py

    p = [(0, 0), (30, 40), (80, 10)]
    for closed in (False, True):  # a line goes through its points
        line = spline(p, closed)
        assert all(np.abs(line - q).sum(1).min() < 1e-9 for q in p), closed

    def sample(name: str) -> Hand:
        """A little of everything."""
        h = Hand(name)
        h.blob(circle(50, 50, 40), AMBER)
        h.poly([(0, 0), (90, 0), (90, 60), (0, 60)], CREAM)
        h.band(p, 12, RED)
        h.sides([[(10, 80), (40, 70), (70, 90)], [(70, 90), (40, 112), (10, 80)]], PINK)
        h.line(p)
        h.dash(10, 10, 30, 12)
        h.dot(20, 20, 5)
        heart(h, 50, 50)
        with h.turned(120, 20, 30, 2):
            h.blob(rounded(0, 0, 40, 30, 8), PURPLE)
        assert h.k == 1 and (h.m == np.eye(3)).all()
        return h

    h = sample("check")
    svg = h.svg()
    assert "nan" not in svg.lower()
    assert svg == sample("check").svg() != sample("other").svg(), (
        "a name draws its own icon, the same every time"
    )

    # the file's box is what the page shows, the turned part too: nothing is cut off, and size() is
    # what the frame shows `width` x 720 pixels wide
    box = [float(v) for v in svg.split('viewBox="')[1].split('"')[0].split()]
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=round(box[2] * 4)))
    ys, xs = np.nonzero(
        cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)[..., 3] > 8
    )
    shown = ((xs.max() - xs.min() + 1) / 4, (ys.max() - ys.min() + 1) / 4)
    assert np.abs(np.subtract(shown, h.size())).max() < 1.5 and min(xs.min(), ys.min()) > 0, (
        shown,
        h.size(),
    )

    def widest(scale: float) -> float:
        """How wide a straight line of 6 shows, drawn in something scaled."""
        g = Hand("pen")
        with g.turned(0, 0, 0, scale):
            g.ink(spline([(0, 0), (200, 0)]), 6)
        ys = np.array(
            [float(v.split()[1]) for v in g.out[0].split('d="M')[1].split("Z")[0].split("L")]
        )
        return np.ptp(ys) * scale

    # paths: 1 decimal
    assert abs(widest(2) - widest(1)) < 0.5 < widest(1), "the pen is as wide in something scaled"

    # lettering: every sign has strokes that draw, and span() is what write() covers
    g = Hand("words")
    words = "".join(LETTERS) + " ok"
    end = write(g, words, 10, 10, 30)
    assert (
        abs(end - 10 - 0.24 * 30 - span(words, 30)) < 1e-9 and "nan" not in "".join(g.out).lower()
    )
    assert abs(g.hi[0] - g.lo[0] - span(words, 30)) < 12, "and about what the page holds of them"
    try:
        write(g, "caf\u00e9", 0, 0)
        raise AssertionError("a sign without strokes is refused")
    except ValueError as e:
        assert "\u00c9" in str(e)
    print("ok")
