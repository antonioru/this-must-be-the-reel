"""The other look that a reel's icons can have: 8-bit.

Its pen takes the calls of hand.py's Hand (its first lines list them) and puts what they draw on a
grid of squares: the same function draws a mug by hand or in 8-bit.

    # all from here, nothing from hand
    from styles import AMBER, CREAM, Pixel, rounded

    # drawn as with a Hand, but for three things
    h = Pixel("mug")
    mug(h)
    # 1. lettering is the pen's own: h.write(text, x, y, size, pen, colour)
    h.write("TO GO", 70, 110, 35)
    # 2. so is how wide that comes out
    h.span("TO GO", 35)
    # 3. the file is a PNG, sharp at 4K: there is no h.svg()
    h.save("output/edit/overlays/mug.png")

    # how wide and how high it came out, its edge included
    print(h.size())
    # the same as an array (BGRA), 1 pixel a unit, for cv2.imwrite: to look at it
    h.picture()
    # a scene's frame (BGR): the page from 0, 0 to 720, 640 in that colour, with what was drawn
    h.frame(720, 640, "#f1e6d2")

The eight colours keep their names, and have shades of their own here. A line in INK along the edge
of the shape drawn just before is that shape's outline: it has one dark line, whatever was asked.
style_8-bit.jpg shows the icons of hand_examples.py in it.

It checks itself, and draws style_8-bit.jpg again:

    .venv/bin/python .claude/skills/creative-analysis/styles.py
    .venv/bin/python .claude/skills/creative-analysis/styles.py pictures
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import cv2
import hand
import numpy as np
from hand import AMBER, BROWN, CREAM, INK, ORANGE, PINK, PURPLE, RED, Hand, circle, heart, spline  # noqa: F401
from numpy.typing import ArrayLike

# pixels a unit in a file: at 4K, three times the frame that icons are drawn for, that is a little
# to spare
SHARP = 4


def rounded(x: float, y: float, w: float, h: float, r: float) -> np.ndarray:
    """hand.rounded, with its points evenly apart, so that a line through them runs true."""
    a = np.radians(np.arange(0, 91, 6))
    p = np.vstack(
        [
            np.stack([cx + r * np.cos(a + t), cy + r * np.sin(a + t)], 1)
            for cx, cy, t in (
                (x + w - r, y + h - r, 0),
                (x + r, y + h - r, np.pi / 2),
                (x + r, y + r, np.pi),
                (x + w - r, y + r, -np.pi / 2),
            )
        ]
    )
    return _even(np.vstack([p, p[:1]]), max(3.0, 0.4 * r))[:-1]


def _even(p: np.ndarray, step: float) -> np.ndarray:
    """The line through the points, with points `step` apart or a little less."""
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    t = np.linspace(0, s[-1], max(2, int(np.ceil(s[-1] / step)) + 1))
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1)


def _bgr(colour: str) -> np.ndarray:
    return np.array([int(colour[i : i + 2], 16) for i in (5, 3, 1)], np.float32)


Size = int | tuple[int, ...] | None  # of the arrays that a generator gives


class _Still:
    """The chance in a hand that does not shake."""

    def normal(
        self, loc: float = 0.0, scale: float = 1.0, size: Size = None
    ) -> float | np.ndarray:
        return loc if size is None else np.full(size, loc, float)

    def uniform(self, a: float = 0.0, b: float = 1.0, size: Size = None) -> float | np.ndarray:
        return self.normal((a + b) / 2, 0, size)

    def random(self, size: Size = None) -> float | np.ndarray:
        return self.normal(0.5, 0, size)


class Mark:
    """One thing that was drawn.

    A shape (its closed lines, the outer one first), or a stroke along one line, w wide.
    """

    def __init__(self, colour: str, lines: list[np.ndarray], w: float = 0.0) -> None:
        self.colour, self.lines, self.w = colour, lines, w
        self.edged = 0.0  # a shape's: how wide the line round it is
        self.points = np.vstack(lines)


class Pixel(Hand):
    """8-bit: all of it lands on a grid of squares.

    With one dark line round each shape, a light side and a dark one, and a white edge. It keeps
    what is drawn as marks, and paints them all, from back to front, when asked.
    """

    CELL = 7  # units a square
    COLOURS = {
        INK: "#1d1430",
        CREAM: "#fff8ea",
        AMBER: "#ffb400",
        ORANGE: "#ff6b1a",
        PURPLE: "#8b6cf0",
        BROWN: "#96643c",
        PINK: "#ff4f9a",
        RED: "#ee1c3c",
    }
    # each letter's five rows of squares
    FONT = {
        "A": ".##. #..# #### #..# #..#",
        "B": "###. #..# ###. #..# ###.",
        "C": ".### #... #... #... .###",
        "D": "###. #..# #..# #..# ###.",
        "E": "### #.. ##. #.. ###",
        "F": "### #.. ##. #.. #..",
        "G": ".### #... #.## #..# .###",
        "H": "#..# #..# #### #..# #..#",
        "I": "# # # # #",
        "J": "..# ..# ..# #.# .#.",
        "K": "#..# #.#. ##.. #.#. #..#",
        "L": "#.. #.. #.. #.. ###",
        "M": "#...# ##.## #.#.# #...# #...#",
        "N": "#...# ##..# #.#.# #..## #...#",
        "O": ".##. #..# #..# #..# .##.",
        "P": "###. #..# ###. #... #...",
        "Q": ".##. #..# #..# #.#. .#.#",
        "R": "###. #..# ###. #.#. #..#",
        "S": ".### #... .##. ...# ###.",
        "T": "### .#. .#. .#. .#.",
        "U": "#..# #..# #..# #..# .##.",
        "V": "#...# #...# .#.#. .#.#. ..#..",
        "W": "#...# #...# #.#.# ##.## #...#",
        "X": "#.# #.# .#. #.# #.#",
        "Y": "#.# #.# .#. .#. .#.",
        "Z": "#### ...# .##. #... ####",
        "0": ".##. #.## ##.# #..# .##.",
        "1": ".# ## .# .# .#",
        "2": "###. ...# .##. #... ####",
        "3": "###. ...# .##. ...# ###.",
        "4": "#..# #..# #### ...# ...#",
        "5": "#### #... ###. ...# ###.",
        "6": ".##. #... ###. #..# .##.",
        "7": "#### ...# ..#. .#.. .#..",
        "8": ".##. #..# .##. #..# .##.",
        "9": ".##. #..# .### ...# .##.",
        "!": "# # # . #",
        "?": "##. ..# .#. ... .#.",
        "'": "# # . . .",
        ",": ".. .. .. .# #.",
        "+": "... .#. ### .#. ...",
        "-": "... ... ### ... ...",
        ".": ". . . . #",
        ":": ". # . # .",
        "%": "#..# ...# .##. #... #..#",
        "$": ".### #.#. .##. .#.# ###.",
    }

    def __init__(self, name: str) -> None:
        super().__init__(name, 0)
        self.marks, self.rng = [], _Still()

    # ---------- what is drawn ----------

    def fill(self, p: np.ndarray, colour: str, holes: Sequence[np.ndarray] = ()) -> None:
        """Fill a closed line, but for its `holes`."""
        self._seen(p)
        self.marks.append(Mark(colour, [self._page(np.vstack([q, q[:1]])) for q in (p, *holes)]))

    def ink(
        self, p: np.ndarray, w: float | None = None, closed: bool = False, colour: str = INK
    ) -> None:
        """Draw a stroke along a line, `w` wide.

        One along the shape before it is that one's edge.
        """
        self._seen(p)
        q = self._page(np.vstack([p, p[:1]]) if closed else p)
        w = self.pen if w is None else w
        last = self.marks[-1] if self.marks else None
        if last and not last.w and colour == INK:
            off = np.sqrt(((q[::6, None] - last.points[None, ::2]) ** 2).sum(-1).min(1))
            if np.quantile(off, 0.8) < 2.6:  # it runs along the shape before it
                last.edged = max(last.edged, w)
                return
        self.marks.append(Mark(colour, [q], w))

    def _page(self, p: ArrayLike) -> np.ndarray:
        return _even(np.asarray(p, float) @ self.m[:2, :2].T + self.m[:2, 2], 0.5)

    @contextmanager
    def turned(self, x: float, y: float, angle: float = 0.0, scale: float = 1.0) -> Iterator[None]:
        """Move what is drawn inside to x, y, turned by `angle` degrees, and scale it."""
        c, s = np.cos(np.radians(angle)) * scale, np.sin(np.radians(angle)) * scale
        was = self.k, self.m
        self.k = self.k / scale
        self.m = self.m @ np.array([[c, -s, x], [s, c, y], [0.0, 0.0, 1.0]])
        yield
        self.k, self.m = was

    # ---------- the picture ----------

    def picture(self, scale: float = 1.0) -> np.ndarray:
        """What was drawn, `scale` pixels a unit, without margins: BGRA."""
        out = self._drawn(scale, self.lo, self.hi)
        x, y, w, h = cv2.boundingRect(out[..., 3])
        return out[y : y + h, x : x + w]

    def frame(self, w: int, h: int, background: str) -> np.ndarray:
        """The page from 0, 0 to w, h, painted in `background`, with what was drawn on it: BGR."""
        page = np.zeros(2), np.array([w, h], float)
        out = self._drawn(
            1,
            *(
                page
                if self.lo is None
                else (np.minimum(self.lo, page[0]), np.maximum(self.hi, page[1]))
            ),
        )
        x, y = -self.at.astype(int)
        out = out[y : y + h, x : x + w].astype(np.float32)
        a = out[..., 3:] / 255
        return (out[..., :3] * a + _bgr(background) * (1 - a)).round().astype(np.uint8)

    def size(self, edge: float | None = None) -> tuple[float, float]:
        """How wide and how high what was drawn is."""
        h, w = self.picture().shape[:2]
        return float(w), float(h)

    def save(self, file: str | Path) -> None:
        """Write the picture as a PNG."""
        if not cv2.imwrite(str(file), self.picture(SHARP)):
            raise OSError(f"{file} cannot be written")

    def svg(self, edge: float | None = None) -> str:
        """Refuse: this style has no SVG."""
        raise TypeError("8-bit is a PNG: h.save('….png')")

    # ---------- how it is painted ----------

    def _tone(self, m: Mark) -> np.ndarray:
        return _bgr(self.COLOURS.get(m.colour, m.colour))

    def _drawn(self, scale: float, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
        """The page from lo to hi and a margin round it, `scale` pixels a unit: BGRA.

        self.at is where it begins.
        """
        # squares. Always odd: a half one is rounded to the even one beside it
        n, room = self.CELL, 3 + 2 * int(max([0, *(m.w for m in self.marks)]) // 17)
        self.at = (np.floor(lo / n) - room) * n
        w, h = np.ceil((hi - self.at) / n + room).astype(int)
        self.grid = np.full((h, w, 4), (255, 255, 255, 0), np.uint8)
        for m in self.marks:
            self._letter(m) if hasattr(m, "rows") else self._stroke(m) if m.w else self._shape(m)
        there = self.grid[..., 3]
        self.grid[cv2.dilate(there, np.ones((3, 3), np.uint8)) > there] = 255
        k = max(1, round(n * scale))
        return self.grid.repeat(k, 0).repeat(k, 1)

    def _dab(self, where: np.ndarray, colour: np.ndarray) -> None:
        self.grid[where] = (*np.asarray(colour).round().astype(int).tolist(), 255)

    def _shape(self, m: Mark) -> None:
        n, (h, w), colour = self.CELL, self.grid.shape[:2], self._tone(m)
        a, b = ((f(m.lines[0], 0) - self.at) / n for f in (np.min, np.max))
        half = 0.5 if m.edged else 0.0  # its line lies half outside it
        # whole squares: its sides are straight, and it is the same left and right
        lo, hi = np.round(a - half), np.round(b + half)
        # a dot is a square, wherever it falls: two eyes are alike
        if not m.edged and (b - a).max() < 3.2:
            k = max(1, round(float((b - a).mean())))
            lo = np.round((a + b - k) / 2)
            hi = lo + k
            x, y = lo.astype(int)
            on = np.zeros((h, w), bool)
            on[y : y + k, x : x + k] = True
            return self._dab(on, colour)
        hi = np.maximum(hi, lo + 1)
        lines = [
            ((p - self.at) / n - a) / np.maximum(b - a, 1e-6) * (hi - lo) + lo for p in m.lines
        ]
        fine = np.zeros((h * 8, w * 8), np.uint8)
        cv2.fillPoly(
            fine, [np.round(p * 128 - 8).astype(np.int32) for p in lines], 1, cv2.LINE_8, 4
        )
        on = (
            cv2.resize(fine.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)
            >= (0.5 if (hi - lo).min() > 2 else 0.3)
        ).astype(np.uint8)
        if not m.edged:
            return self._dab(on > 0, colour)
        inside = cv2.erode(on, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)), borderValue=0)
        if inside.sum() < 0.24 * on.sum():  # little would be left of it within its line
            return self._shape(Mark(m.colour, m.lines))
        self._dab(on > 0, _bgr(self.COLOURS[INK]))
        self._dab(inside > 0, colour)
        if inside.sum() > 14:
            # the squares by its lower right side, then by its upper left
            for d, tone, k in ((-1, "#3b1a5c", 0.28), (1, "#ffffff", 0.45)):
                by = cv2.warpAffine(inside, np.float32([[1, 0, d], [0, 1, d]]), (w, h))
                self._dab(inside > by, colour * (1 - k) + _bgr(tone) * k)

    def _stroke(self, m: Mark) -> None:
        p = ((m.lines[0] - self.at) / self.CELL - 0.5).astype(np.float32)
        # few corners: no steps back and forth on the way
        p = cv2.approxPolyDP(p[:, None], 0.45, False)[:, 0]
        on = np.zeros(self.grid.shape[:2], np.uint8)
        cv2.polylines(
            on,
            [np.round(p).astype(np.int32)],
            False,
            1,
            max(1, round(m.w / self.CELL)),
            cv2.LINE_8,
        )
        self._dab(on > 0, self._tone(m))

    def _letter(self, m: Mark) -> None:
        h, w = m.rows.shape
        x, y = np.round((m.points.mean(0) - self.at) / self.CELL - (w / 2, h / 2)).astype(int)
        on = np.zeros(self.grid.shape[:2], bool)
        on[y : y + h, x : x + w] = m.rows
        self._dab(on, self._tone(m))

    def write(
        self,
        text: str,
        x: float,
        y: float,
        size: float = 40,
        pen: float = 6.0,
        colour: str = INK,
        gap: float | None = None,
    ) -> float:
        """Letters five squares high: 35 units, or 70 or 105 for a `size` nearer to these."""
        for c in text.upper():
            rows, k = self._rows(c, size)
            if rows is not None:
                h, w = rows.shape
                corners = np.array(
                    [(x, y), (x + w * k, y), (x + w * k, y + h * k), (x, y + h * k)], float
                )
                self._seen(corners)
                m = Mark(colour, [corners @ self.m[:2, :2].T + self.m[:2, 2]])
                m.rows = rows
                self.marks.append(m)
            x += (2 if rows is None else rows.shape[1] + round(self._times(size))) * k
        return x

    def _times(self, size: float) -> int:
        return max(1, round(size / self.k / 5 / self.CELL))

    def _rows(self, c: str, size: float) -> tuple[np.ndarray | None, float]:
        """A letter's squares, and how many units wide each is here."""
        if c == " ":
            return None, self._times(size) * self.CELL * self.k
        if c not in self.FONT:
            raise ValueError(f"there is no {c!r} in 8-bit: it has {''.join(self.FONT)}")
        rows = np.array([[s == "#" for s in row] for row in self.FONT[c].split()])
        t = self._times(size)
        return rows.repeat(t, 0).repeat(t, 1), self.CELL * self.k

    def span(self, text: str, size: float = 40, gap: float | None = None) -> float:
        """How wide the words come out."""
        t = self._times(size)
        return (
            (sum(2 if c == " " else len(self.FONT[c].split()[0]) + 1 for c in text.upper()) - 1)
            * t
            * self.CELL
            * self.k
        )


STYLES = {"hand": Hand, "8-bit": Pixel}  # reel_ir.IconStyle


def examples(pen: type[Pixel]) -> list[np.ndarray]:
    """The fifteen icons of hand_examples.py as a pen draws them, in BGRA.

    As large as the 720 wide frame showed them.
    """
    import hand_examples as ex

    ex.rounded, ex.write, ex.span = rounded, lambda h, *a, **k: h.write(*a, **k), pen("").span
    out = []
    for make, width in ex.ICONS.items():
        h = pen(make.__name__)
        make(h)
        big = h.picture(2)
        out.append(
            cv2.resize(
                big,
                (round(width * 720), round(width * 720 * big.shape[0] / big.shape[1])),
                interpolation=cv2.INTER_AREA,
            )
        )
    return out


def sheet(pictures: list[np.ndarray], across: int = 4, gap: int = 30) -> np.ndarray:
    """Pictures in rows, on the colour of the reels' footage: BGR."""
    rows = [pictures[i : i + across] for i in range(0, len(pictures), across)]
    wide = max(sum(p.shape[1] + gap for p in r) for r in rows) + gap
    out = np.full(
        (sum(max(p.shape[0] for p in r) + gap for r in rows) + gap, wide, 3),
        (181, 95, 90),
        np.float32,
    )
    y = gap
    for r in rows:
        x, high = (wide - sum(p.shape[1] + gap for p in r) + gap) // 2, max(p.shape[0] for p in r)
        for p in r:
            at = out[y + (high - p.shape[0]) // 2 :, x:][: p.shape[0], : p.shape[1]]
            a = p[..., 3:] / 255
            at[:] = p[..., :3] * a + at * (1 - a)
            x += p.shape[1] + gap
        y += high + gap
    return out.round().astype(np.uint8)


if __name__ == "__main__":
    import sys
    import tempfile

    if sys.argv[1:] == ["pictures"]:  # the other one's is hand_examples.png
        page = cv2.resize(
            sheet(examples(Pixel)), None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA
        )
        cv2.imwrite(
            str(Path(__file__).with_name("style_8-bit.jpg")), page, [cv2.IMWRITE_JPEG_QUALITY, 80]
        )
        sys.exit()

    def sample() -> Pixel:
        """A little of everything."""
        h = Pixel("check")
        h.blob(circle(50, 50, 40), AMBER)
        h.poly([(0, 0), (90, 0), (90, 60), (0, 60)], CREAM)
        h.band([(0, 0), (30, 40), (80, 10)], 12, RED)
        h.sides([[(10, 80), (40, 70), (70, 90)], [(70, 90), (40, 112), (10, 80)]], PINK)
        h.line([(0, 0), (30, 40), (80, 10)])
        h.dash(10, 10, 30, 12)
        h.dot(20, 20, 5)
        heart(h, 50, 50)
        with h.turned(120, 20, 30, 2):
            h.blob(rounded(0, 0, 40, 30, 8), PURPLE, holes=[circle(20, 15, 6)[::-1]])
        assert h.k == 1 and (h.m == np.eye(3)).all()
        return h

    h = sample()
    one = h.picture()
    assert (one == sample().picture()).all(), "the same picture every time"
    assert one.shape[1::-1] == h.size() and one[..., 3].max() > 230, "size() is what shows"
    assert all(e.any() for e in (one[0, :, 3], one[-1, :, 3], one[:, 0, 3], one[:, -1, 3])), (
        "no margins: the frame shows it `width` wide"
    )
    assert 170 < h.size()[0] < 280 and 110 < h.size()[1] < 200, h.size()
    with tempfile.TemporaryDirectory() as d:
        h.save(f"{d}/x.png")
        file = cv2.imread(f"{d}/x.png", cv2.IMREAD_UNCHANGED)
    assert file.shape[2] == 4 and abs(file.shape[1] / SHARP - h.size()[0]) < 9, (
        "the file is the same picture, larger"
    )
    # a scene's frame: the whole page, whatever is drawn beyond it, and what stands still does not
    # move when something else does
    frames = []
    for x in (30, 260, 900):
        h = Pixel("scene")
        h.blob(rounded(20, 20, 60, 60, 8), AMBER)
        h.dot(x, 150, 12, RED)
        frames.append(h.frame(300, 200, "#336699"))
    assert (
        all(f.shape == (200, 300, 3) for f in frames)
        and (frames[2][195, 295] == (0x99, 0x66, 0x33)).all()
    )
    assert all(np.abs(f[:100, :110].astype(int) - frames[0][:100, :110]).max() < 3 for f in frames)
    assert (Pixel("empty").frame(30, 20, "#336699") == (0x99, 0x66, 0x33)).all()
    # lettering: every sign of the hand's, and span() is how wide it comes out
    h = Pixel("words")
    text = "".join(hand.LETTERS) + " ok"
    h.write(text, 10, 10, 35)
    assert abs(h.hi[0] - h.lo[0] - h.span(text, 35)) < 12, (h.hi[0] - h.lo[0], h.span(text, 35))
    h.picture()
    try:
        h.write("caf\u00e9", 0, 0)
        raise AssertionError("a sign without strokes is refused")
    except ValueError as e:
        assert "\u00c9" in str(e)
    try:
        h.svg()
        raise AssertionError("only the hand-drawn one has an SVG")
    except TypeError:
        pass
    print("ok")
