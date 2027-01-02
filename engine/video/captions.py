"""The captions in the reel: its words, set in pages and drawn like the reference reels' captions.

Which words they are is worked out with the takes (engine/analysis/caption_words.py), and
render.timeline puts each of them to when it plays in the reel, through the cut and the speed.

pages
    1-3 words and at most MAX_CHARS characters on one line; a new page after a sentence, after a
    clause once the page has two words, after a pause (GAP_S), at a change of take, and before a
    page runs over MAX_PAGE_S. A page appears LEAD_S before its first word's sound and stays until
    the next page when the gap is under BRIDGE_S (back to back, like 70% of the references' page
    changes).
Painter
    One centred line of Geist ExtraBold (OFL, assets/), white with a black outline, sized and
    placed as measured on the references: 29 px caps on a baseline at 920 px and a 5 px outline on
    720x1280; punctuation and the script's casing kept; no highlight. Two things the references
    don't do, asked for: a page narrower than half the frame is drawn up to 25% larger, until it is
    that wide (GROW, WIDE), to read better; and each page fades in and slides up 8 px into place
    over 0.15 s, easing out (ANIM_S, SLIDE), then leaves at once.
"""

from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np

from engine import language
from shared import CaptionWord, Model, os_differences

MAX_WORDS, MAX_CHARS = 3, 16
GAP_S = 0.35  # a longer pause between two words starts a new page
MAX_PAGE_S = 2.2
LEAD_S = 0.05  # a page appears this long before its first word's sound
BRIDGE_S = 0.6  # a shorter gap to the next page is bridged: no blank frames between them
# otherwise a page stays this long after its last word (the references: +0.01-0.04 s)
TAIL_S = 0.04
MIN_PAGE_S = 0.35
SENTENCE = re.compile(r"[.!?][\"')\]\u201d\u2019\u201c\u00bb\u00ab]*$")
CLAUSE = re.compile(r"[,;:\u2014\u2013][\"')\]\u201d\u2019\u201c\u00bb\u00ab]*$")
FONT = Path(__file__).parents[1] / "assets/Geist-ExtraBold.ttf"
GREEK = next(
    (
        f
        for f in map(
            Path,
            (  # the system's, as Geist has no Greek letters
                "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                "C:/Windows/Fonts/arialbd.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
            ),
        )
        if f.is_file()
    ),
    FONT,
)
CAP_EM = 0.705  # Geist ExtraBold's cap height, in ems
# a page narrower than WIDE of the frame is drawn up to GROW larger, until it is that wide
GROW, WIDE = 1.25, 0.5
# a page fades in and slides up into place over ANIM_S, from SLIDE of the height below
ANIM_S, SLIDE = 0.15, 8 / 1280


class Page(Model):
    """A caption as it is on screen: one line, from start to end."""

    text: str
    start: float  # reel seconds
    end: float


# a word, when it starts and ends in the reel (s), its scene
Placed = tuple[CaptionWord, float, float, str]


def pages(placed: list[Placed]) -> list[Page]:
    """The words at their reel times, in pages."""
    groups: list[list[Placed]] = []
    for w in placed:
        g = groups[-1] if groups else None
        if g and not (
            len(g) >= MAX_WORDS
            or len(" ".join(x[0].text for x in g + [w])) > MAX_CHARS
            or SENTENCE.search(g[-1][0].text)
            or (CLAUSE.search(g[-1][0].text) and len(g) >= 2)
            or w[1] - g[-1][2] > GAP_S
            or w[2] - g[0][1] > MAX_PAGE_S
            or w[3] != g[-1][3]
        ):
            g.append(w)
        else:
            groups.append([w])
    out: list[Page] = []
    for k, g in enumerate(groups):
        start = max(g[0][1] - LEAD_S, out[-1].end if out else 0.0)
        end = g[-1][2]
        nxt = groups[k + 1][0][1] - LEAD_S if k + 1 < len(groups) else None
        end = nxt if nxt is not None and nxt - end < BRIDGE_S else end + TAIL_S
        out.append(
            Page(
                text=" ".join(x[0].text for x in g),
                start=round(start, 3),
                end=round(max(end, start + MIN_PAGE_S), 3),
            )
        )
    return out


class Painter:
    """Draws a page on a frame like the references' captions.

    One centred line, white with a black outline, caps CAP of the frame's height tall on a baseline
    at BASELINE, the outline OUTLINE of its width thick. A page narrower than WIDE of the frame is
    drawn larger, outline included, up to GROW, until it is that wide; the references keep one
    size, and larger short pages were asked for, to read better. A page too wide for the frame is
    drawn smaller.
    """

    CAP, BASELINE, OUTLINE = 29 / 1280, 920 / 1280, 5 / 720
    SS = 4  # drawn 4x larger and scaled down: smooth edges

    def __init__(self, width: int, height: int) -> None:
        self.w, self.h = width, height
        self.face = cv2.FontFace(os_differences.plain(GREEK if language.current == "el" else FONT))
        self.cache: dict[str, tuple[np.ndarray, np.ndarray, int, int]] = {}

    def _masks(self, text: str, scale: float) -> tuple[np.ndarray, np.ndarray, float]:
        """The glyphs and the outline (0-1, frame scale) at `scale` times the references' size.

        And where the baseline is in them.
        """
        size = round(scale * self.CAP * self.h / CAP_EM * self.SS)
        r = max(1, round(scale * self.OUTLINE * self.w * self.SS))
        pad = r + 2 * self.SS
        g = np.zeros((round(1.6 * size) + 2 * pad, len(text) * size + 2 * pad), np.uint8)
        base = pad + round(1.1 * size)
        cv2.putText(g, text, (pad, base), (255,), self.face, size)
        o = cv2.dilate(g, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        ys, xs = np.nonzero(o)
        y0, x0 = ys.min() // self.SS * self.SS, xs.min() // self.SS * self.SS
        y1, x1 = -(-(ys.max() + 1) // self.SS) * self.SS, -(-(xs.max() + 1) // self.SS) * self.SS

        def small(m: np.ndarray) -> np.ndarray:
            m = m[y0:y1, x0:x1]
            return (
                cv2.resize(
                    m, (m.shape[1] // self.SS, m.shape[0] // self.SS), interpolation=cv2.INTER_AREA
                ).astype(np.float32)[..., None]
                / 255
            )

        return small(g), small(o), (base - y0) / self.SS

    def __call__(self, img: np.ndarray, text: str, since: float = ANIM_S, up: float = 0) -> None:
        """Draw `text` as it shows `since` seconds after its page appeared.

        It fades in and slides up into place (ease-out) for ANIM_S, then it is still. `up`: how
        much higher than BASELINE it is (a meme is over the top half).
        """
        if text not in self.cache:
            g, o, base = self._masks(text, 1)
            scale = min(GROW, max(1, WIDE * self.w / g.shape[1]), 0.9 * self.w / g.shape[1])
            if scale != 1:
                g, o, base = self._masks(text, scale)
            self.cache[text] = (
                g,
                o,
                round(self.w / 2 - g.shape[1] / 2),
                round(self.BASELINE * self.h - base),
            )
        g, o, x, y = self.cache[text]
        e = 1 - (1 - min(1.0, max(0.0, since / ANIM_S))) ** 3  # how far in, eased out
        if e <= 0:
            return
        y += round(((1 - e) * SLIDE - up) * self.h)
        roi = img[y : y + g.shape[0], x : x + g.shape[1]].astype(np.float32)
        # white glyphs in their black outline (o covers g), e opaque
        roi = roi * (1 - o * e) + 255 * g * e
        img[y : y + g.shape[0], x : x + g.shape[1]] = roi.round().astype(np.uint8)


def srt(pages: list[Page]) -> str:
    """The pages as a subtitle file (SRT)."""

    def ts(t: float) -> str:
        ms = round(t * 1000)
        return (
            f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
        )

    return "".join(
        f"{k}\n{ts(p.start)} --> {ts(p.end)}\n{p.text}\n\n" for k, p in enumerate(pages, 1)
    )
