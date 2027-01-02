"""A newspaper article for the split screen.

It shows who published it, its headline and a few of its words, on a page over the top half of the
frame, with a marker that goes over the words that matter.

It is a picture over the top half like any other (OVERLAYS.md, Memes): a PNG that moves once and
then stays, drawn here one time and kept in the edit. It is clear around its page, where the
pattern that its entry names shows, and moves. What it shows is a quotation: `source` lets no word
through that the article does not have.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import cache
from html import escape
from itertools import count
from pathlib import Path
from typing import TypeGuard

import cv2
import numpy as np
from pydantic import Field

from engine.video import captions
from engine.video.overlays import draw_svg, span
from engine.video.timeline import Timeline
from shared import Link, Links, Meme, Model, Overlay, Reel, os_differences, read
from shared.library import pattern_asset

# the name of every article's file begins so: is_article goes by it, and the page (doc.ts)
PREFIX = "article-"
READ_S = 3.0  # it is on screen this long at least
W, H = 1080, 960  # the top half of a frame 1080 px wide; all sizes below are of this page
# the caption lies on the lower edge: the card ends above it
CARD, PAD, TALLEST, MIDDLE = 972, 54, 840, 470
WIDE = CARD - 2 * PAD
# of the words that carry the marker: as large as fits. Below that nobody reads them on a phone
SIZES = range(84, 48, -2)
# the last two as OpenCV has them: blue first
INK, GREY, YELLOW, PLAIN = "#1a1a1a", "#6b6b6b", (77, 225, 255), (75, 160, 245)
# the marker starts once the page is in place, and goes this many px a second
WAIT_MS, STEP_MS, SPEED = 500, 40, 1400
# Georgia, by its weights, where macOS and Windows have it. Elsewhere the captions' font, which is
# always there
GEORGIA = [
    {400: f"{at}.ttf", 700: f"{at}{bold}.ttf"}
    for at, bold in (
        ("/System/Library/Fonts/Supplemental/Georgia", " Bold"),
        ("C:/Windows/Fonts/georgia", "b"),
    )
]
FONTS = next(
    (f for f in GEORGIA if all(Path(x).is_file() for x in f.values())),
    {400: str(captions.FONT), 700: str(captions.FONT)},
)
# of its em: OpenCV sizes a font by it, and an SVG by the em
FAMILY, ASCENT = ("Georgia", 0.917) if FONTS in GEORGIA else ("Geist", 1.005)

# what Claude is told of how to quote one
NEWS = """- An article is a quotation of a page that the user linked: word for word as it stands \
there. outlet: the newspaper that wrote it, not the site that repeats it. date: as "26 December \
2026". excerpt: the one sentence, or part of one, that shows what is said at that moment, 25 \
words at the most, with … where words are left out; "" when the headline alone shows it. \
highlight: the 2 to 7 words in a row that matter most, of the excerpt, or of the headline when \
there is no excerpt. It comes with the words of the video that it is about, and stays 3 to 8 \
seconds, best until a cut. Nothing else shows while it does, as that would lie over its words: \
what is there then goes out, or gets another moment. The article has to say what the presenter \
says there: where no moment of the video is about it, leave it out.
"""


class Article(Model):
    """What the page shows, word for word as it was published."""

    outlet: str = Field(pattern=r"\w", max_length=40)
    date: str = Field("", max_length=30)
    headline: str = Field(pattern=r"\w", max_length=180)
    excerpt: str = Field("", max_length=220)  # none: the headline carries the marker
    highlight: str = Field(pattern=r"\w")  # words of the excerpt, or of the headline without one


def is_article(o: Overlay) -> TypeGuard[Meme]:
    """Whether an overlay is a news article."""
    return isinstance(o, Meme) and Path(o.asset).name.startswith(PREFIX)


def on_patterns(overlays: Iterable[Overlay], patterns: list[Path], before: int = 0) -> None:
    """Name the pattern that it lies on in each article that names none: the next one each time.

    before: how many articles the reel has already.
    """
    turn = count(before)
    for o in overlays:
        if patterns and is_article(o):
            o.pattern = o.pattern or pattern_asset(patterns[next(turn) % len(patterns)])


def too_short(start: float, end: float) -> bool:
    """Whether nobody can read it in that time, which are seconds of the reel."""
    return end - start < READ_S - 0.05


def covered(tl: Timeline, overlays: list[Overlay]) -> list[tuple[Overlay, Meme, str]]:
    """What shows while an article does, and lies over its words.

    Each with that article, and why it does not do, for Claude.
    """
    on = [(o, *when) for o in overlays if (when := span(tl, o))]
    return [
        (
            o,
            page,
            f"it shows from {a:.1f} to {b:.1f} s, over the words of the article that is there "
            f"from {c:.1f} to {d:.1f} s",
        )
        for page, c, d in on
        if is_article(page)
        for o, a, b in on
        if o is not page and a < d - 1e-6 and c < b - 1e-6
    ]


def links_of(reel: Reel) -> list[Link]:
    """The news articles that the user linked for this reel."""
    return read(reel.links, Links).links


def _plain(text: str) -> str:
    """Its words alone, to compare: curly or straight, capitals or not, they are the same."""
    return f" {' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', text).lower()))} "


def source(a: Article, pages: dict[str, str], own: str = "") -> str:
    """The address of the page that has all these words, or "" when the user wrote them (own).

    A ValueError says which are nowhere.
    """
    said = [
        x
        for x in (a.outlet, a.headline, *re.split(r"\[?(?:…|\.{3})\]?", a.excerpt))
        if _plain(x).strip()
    ]
    missing = {
        url: [x for x in said if _plain(x) not in _plain(text) + _plain(own)]
        for url, text in {**pages, "": ""}.items()
    }
    url = min(missing, key=lambda u: len(missing[u]))
    if not (pages.get(url, "") + own).strip():
        raise ValueError(
            f"there are no words to quote from {url or 'without its link'}: ask for the article "
            "first, and do what its answer says"
        )
    if missing[url]:
        raise ValueError(
            f"not in the article word for word: {missing[url][0]!r}. Copy it from there as it "
            "stands, with … where words are left out"
        )
    return url


def note(a: Article, url: str) -> str:
    """What its entry says of it: who published it, when, and where it is read."""
    return f"From {a.outlet}{f', {a.date}' * bool(a.date)}. {url}".rstrip()


@cache
def _wide(words: str, weight: int) -> float:
    """How wide they are set, in ems."""
    return (
        cv2.getTextSize(
            (0, 0),
            words,
            (0, 0),
            cv2.FontFace(os_differences.plain(FONTS[weight])),
            round(1000 * ASCENT),
        )[2]
        / 1000
    )


def _lines(text: str, size: float, weight: int) -> list[list[tuple[int, str, float]]]:
    """The text in lines as wide as the card.

    Of each word: where it is in the text, itself, and its x.
    """
    lines: list[list[tuple[int, str, float]]] = [[]]
    x = 0.0
    for m in re.finditer(r"\S+", text):
        wide = _wide(m[0], weight) * size
        if lines[-1] and x + wide > WIDE:
            lines.append([])
            x = 0.0
        lines[-1].append((m.start(), m[0], x))
        x += wide + (_wide("a b", weight) - _wide("ab", weight)) * size
    return lines


def draw(a: Article, clear: bool = False) -> bytes:
    """The page as a PNG that moves: the marker goes over the highlight, once.

    clear: nothing is around the card, as the pattern of its entry shows there. Else a plain
    colour is.
    """
    text, weight = (a.excerpt, 400) if a.excerpt else (a.headline, 700)
    marked = re.search(r"\W+".join(map(re.escape, re.findall(r"\w+", a.highlight))), text, re.I)
    if not marked:
        raise ValueError(
            f"the highlight {a.highlight!r} is not in the "
            f"{'excerpt' if a.excerpt else 'headline'}, word for word"
        )
    svg, y = [], 0.0  # of the card, from its upper edge

    def put(
        words: str, x: float, line: float, size: float, weight: int, colour: str = INK
    ) -> None:
        svg.append(
            f'<text x="{PAD + x:.1f}" y="{line:.1f}" font-size="{size:g}" font-weight="{weight}" '
            f'fill="{colour}">{escape(words)}</text>'
        )

    # who, and when: on one line
    row = min(36, WIDE / (_wide(a.outlet, 700) + _wide(a.date, 400) + 1))
    y = PAD + 34
    put(a.outlet, 0, y, row, 700)
    put(a.date, WIDE - _wide(a.date, 400) * row, y, row, 400, GREY)
    svg.append(f'<rect x="{PAD}" y="{y + 22}" width="{WIDE}" height="2" fill="#d6d6d6"/>')
    y += 50
    if a.excerpt:
        for line in _lines(a.headline, 42, 700):
            for _, word, x in line:
                put(word, x, y + 38, 42, 700)
            y += 51
        y += 20
    for size in SIZES:
        lines, step = _lines(text, size, weight), size * (1.3 if a.excerpt else 1.2)
        if y + len(lines) * step + PAD <= TALLEST and all(
            x + _wide(word, weight) * size <= WIDE for line in lines for _, word, x in line
        ):
            break
    else:
        raise ValueError("it is too long to be read on a phone: a shorter excerpt")

    def at(line: list[tuple[int, str, float]], i: int) -> float:
        """The x of a letter of the text, which is on this line."""
        start, word, x = next(w for w in reversed(line) if w[0] <= i)
        return x + _wide(word[: i - start], weight) * size if i > start else x

    marks = []  # x, y, width and height on the card
    for line in lines:
        base = y + step / 2 + 0.34 * size
        for _, word, x in line:
            put(word, x, base, size, weight)
        first = max(marked.start(), line[0][0])
        last = min(marked.end(), line[-1][0] + len(line[-1][1]))
        if first < last:
            marks.append(
                (
                    PAD + at(line, first) - 6,
                    base - 0.82 * size,
                    at(line, last) - at(line, first) + 12,
                    1.1 * size,
                )
            )
        y += step
    y += PAD - 6
    left, top = (W - CARD) / 2, MIDDLE - y / 2

    def page(inside: str) -> np.ndarray:
        """What is drawn of it: colour times alpha, then alpha (0-1)."""
        pic = draw_svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
            f'font-family="{FAMILY}"><filter id="s"><feDropShadow dx="0" dy="8" '
            f'stdDeviation="16" flood-opacity="0.4"/></filter><g transform="translate({left} '
            f'{top})">{inside}</g></svg>',
            skip_system_fonts=True,
            font_files=list(FONTS.values()),
        ).astype(np.float32)
        pic[..., 3] /= 255
        pic[..., :3] *= pic[..., 3:]
        return pic

    def lay(img: np.ndarray, pic: np.ndarray) -> np.ndarray:
        return pic + img * (1 - pic[..., 3:])

    ground = np.zeros((H, W, 4), np.float32)
    if not clear:
        ground[:] = (*PLAIN, 1)
    ground = lay(
        ground, page(f'<rect width="{CARD}" height="{y}" rx="24" fill="#fff" filter="url(#s)"/>')
    )
    words, whole = page("".join(svg)), sum(m[2] for m in marks)
    steps, frames = max(8, round(whole / SPEED * 1000 / STEP_MS)), []
    for k in range(steps + 1):
        img, ink = ground.copy(), whole * k / steps
        for mx, my, mw, mh in marks:
            if ink > 0:
                x0, y0 = round(left + mx), round(top + my)
                cv2.rectangle(
                    img, (x0, y0), (round(x0 + min(ink, mw)), round(y0 + mh)), (*YELLOW, 1), -1
                )
            ink -= mw
        img = lay(img, words)
        if clear:  # a PNG has the colour as it is, not times alpha
            alpha = img[..., 3:]
            img = np.concatenate([img[..., :3] / np.maximum(alpha, 1e-3), alpha * 255], 2)
        frames.append(np.clip(img[..., : 3 + clear], 0, 255).round().astype(np.uint8))
    moving = cv2.Animation()
    moving.frames = frames
    moving.durations = [WAIT_MS] + [STEP_MS] * (steps - 1) + [1000]
    moving.loop_count = 1
    return cv2.imencodeanimation(".png", moving)[1].tobytes()
