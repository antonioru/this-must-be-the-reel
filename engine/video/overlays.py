"""Overlays: the icons, texts and memes over the talking head.

Each one is an entry of the edit's overlays.json (shared's Icon, Text and Meme: what, when, where,
how it comes in) and this module draws what the entries say. It knows no particular icon, text,
meme or moment: a new overlay is a new entry, with an SVG or PNG for an icon and a GIF or PNG for a
meme, never new code. How to write one: engine/video/OVERLAYS.md.

pictures
    Drawn by resvg: an icon's SVG at the size it shows, as sharp at 4K, and a text as an SVG in the
    captions' style, its emoji in their own colours. A PNG is read as it is.
places
    By the presenter's head: the face the analysis found (the edit's faces.json), through the
    framing and zoom of the shot on screen. `above` and `overlapping` keep still from one cut to
    the next; `tracking` keeps its place beside the face, in face widths, and grows with it. Or
    along a `path` of its own, for what goes with a hand: places in the recording, through the same
    framing and zoom.
moments
    From the words it goes with, whatever take says them, until the next cut, the end of its scene
    or other words: it moves and lasts with the reel. Words near a cut count as on it (NEAR_S).
motion
    In by its entrance (a slide from an edge of the frame, or a fade), out by a fade or at once.
confetti
    A burst from behind an icon as it lands.
memes
    A GIF, read by ffmpeg, or a still PNG, over its layout's part of the frame (AREA), which it
    covers. Over the top half, it pushes the picture down until the face is in the middle of the
    lower half; the caption goes up to its edge. Where its picture is clear, its pattern shows:
    a picture side by side, which moves to the lower right all the time (DRIFT).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from functools import cached_property, partial
from itertools import accumulate
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import cv2
import numpy as np
import resvg_py

from engine import ffmpeg
from engine.analysis.framing import base_window
from shared import Faces, Icon, Meme, Overlay, Overlays, SoundEffect, Text, name_of

from . import captions
from .timeline import Timeline, TimelineShot, crop_at, reel_time, spoken

log = logging.getLogger(__name__)

# the top of the head above the face box, in face heights: 0.17-0.26 measured, with the presenter's
# cap on
CROWN = 0.25
GAP = 0.02  # between the head and an overlay above it, as a share of the frame's height
# how far into its entrance an overlay is in place (a slide, within 1 %): when its confetti bursts
LANDED = 0.8
# words this near a cut are on it: what comes in or goes with them does so on the cut, not a few
# frames beside it. By which moment of them counts: asked for the cut, one further away will do
NEAR_S = dict(start=0.25, end=0.25, cut=1.0)
# an overlay that goes with the next cut stays this long, to be read: a cut before that is not the
# one
READ_S = 1.0
# an overlay stays whole and this far from the frame's edges, as a share of its width and height
MARGIN = 0.05
# The face is known 5 times a second: each frame takes their mean, weighted by a Gaussian this wide
# (s) around it. As close to the head as straight lines between them (6 px off, on a frame 720 px
# wide), without their jolts: the speed changes by 1.5 px a frame at most, not 8
SMOOTH_S = 0.13

# ---------- pictures ----------

# the system's own emoji: on macOS those of the reference reels. ponytail: the usual places. Where
# there is none of them, a text cannot have an emoji
EMOJI_FONT, EMOJI_FILE = next(
    (
        f
        for f in (
            ("Apple Color Emoji", "/System/Library/Fonts/Apple Color Emoji.ttc"),
            ("Segoe UI Emoji", "C:/Windows/Fonts/seguiemj.ttf"),
            ("Noto Color Emoji", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"),
            ("Noto Color Emoji", "/usr/share/fonts/noto/NotoColorEmoji.ttf"),
            (
                "Noto Color Emoji",
                "/usr/share/fonts/google-noto-color-emoji-fonts/NotoColorEmoji.ttf",
            ),
        )
        if Path(f[1]).is_file()
    ),
    ("Geist", ""),
)
FONTS = [str(captions.FONT), str(captions.GREEK)] + [EMOJI_FILE] * bool(EMOJI_FILE)
OUTLINE = 0.243  # the captions' outline: 5 px each side of 41 px type, in ems
# a run of emoji: keycaps, anything asked for as an emoji (U+FE0F), the symbol blocks, and what
# joins two into one
EMOJI = re.compile(
    "((?:[0-9#*]\ufe0f?\u20e3|.\ufe0f|[\u2300-\u2bff\U0001f000-\U0001faff]|"
    "[\u200d\U000e0020-\U000e007f])+)"
)


def trim(img: np.ndarray) -> np.ndarray:
    """A BGRA picture without its empty margins."""
    x, y, w, h = cv2.boundingRect(img[..., 3])
    if not w:
        raise ValueError("there is nothing to see in it")
    return img[y : y + h, x : x + w]


def draw_svg(svg: str, **how: Any) -> np.ndarray:
    """Draw an SVG as a picture (BGRA). A ValueError when it cannot be drawn."""
    try:
        # without it, each length in mm or pt is 0
        png = bytes(resvg_py.svg_to_bytes(svg_string=svg, dpi=96, **how))
    except ValueError:  # its own words are about XML
        raise ValueError("it is not a picture that can be drawn") from None
    return ffmpeg.decoded(png)


def file_of(e: Icon | Meme | SoundEffect, edit: Path) -> Path:
    """The file an entry names. Without one, the check and the render say so in the same words."""
    if not (edit / e.asset).is_file():
        raise ValueError(f"there is no file {e.asset} in this reel")
    return edit / e.asset


# resvg looks at a whole square of pixels for each pixel of a sticker's edge: minutes for one icon
# at 4K. The same square done across and then down takes seconds, and comes out within a pixel of
# it.
MORPHOLOGY = re.compile(r"<feMorphology\b[^<>]*/>")


def quick_edges(svg: str) -> str:
    """The SVG with the edges of its stickers drawn in seconds (see MORPHOLOGY)."""

    def across_then_down(m: re.Match) -> str:
        # not in MORPHOLOGY: a stranger's file could keep that busy for hours
        if not (radius := re.search(r'\sradius="([\d.]+)"', m[0])):
            return m[0]
        across, down = (
            re.sub(r'\sradius="[^"]*"', f' radius="{r}"', m[0])
            for r in (f"{radius[1]} 0.001", f"0.001 {radius[1]}")
        )
        # without `in`: what comes before
        return re.sub(r'\sresult="[^"]*"', "", across) + re.sub(r'\sin="[^"]*"', "", down)

    return MORPHOLOGY.sub(across_then_down, svg)


MOST_PX = 25_000_000  # drawn at a time: that takes about 0.25 GB of memory


def _drawn(svg: str, px: int) -> np.ndarray:
    """An SVG drawn px wide, its margins not counted: a first drawing shows how much they take."""
    page = draw_svg(svg, width=px, height=MOST_PX // px)
    ph, pw = page.shape[:2]
    wide, most = round(px * pw / trim(page).shape[1]), int((MOST_PX * pw / ph) ** 0.5)
    if wide <= most:
        return trim(draw_svg(svg, width=wide))
    # a small logo on a large, empty page: all of that, at this size, takes gigabytes. So an outer
    # page shows only the part with the logo, and as sharp: first all of it, then nearer, and then
    # as near as can be
    with suppress(ValueError):
        before, root, rest = re.split(r"(<(?:\w+:)?svg\b[^<>]*>)", svg, maxsplit=1)
        own = (
            re.sub(r"""\s(?:x|y|width|height)\s*=\s*(?:"[^"]*"|'[^']*')""", "", root)[:-1]
            + f' width="{pw}" height="{ph}"'
        )
        if "viewBox" not in root:  # its units are pixels then
            width = re.search(r"""\swidth\s*=\s*["']([\d.]+)(?:px)?["']""", root)
            if not width:
                raise ValueError("it does not say how wide it is")
            n = float(width[1])
            own += f' viewBox="0 0 {n} {n * ph / pw}"'
        x, y, w, h = 0, 0, pw, ph
        for wide in (pw, px, px, px + 2):
            part = draw_svg(
                f'{before}<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" '
                f'width="{wide}" height="{wide * h / w}">'
                f"{own}>{rest}</svg>",
                width=wide,
                height=MOST_PX // wide,
            )
            unit, (a, b, c, d) = w / part.shape[1], cv2.boundingRect(part[..., 3])
            # with a pixel of room round it
            x, y, w, h = x + (a - 1) * unit, y + (b - 1) * unit, (c + 2) * unit, (d + 2) * unit
        return trim(part)
    return trim(draw_svg(svg, width=most))  # as large as it can be


def draw_icon(file: Path, px: int) -> np.ndarray:
    """An SVG drawn px wide, or a PNG."""
    data = file.read_bytes()
    if file.suffix.lower() != ".svg":
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED) if data else None
        if img is None:
            raise ValueError("it is not a PNG")
        if img.dtype != np.uint8:
            img = (img / 257).astype(np.uint8)  # 16 bits a channel
        if img.ndim == 2 or img.shape[2] < 4:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA if img.ndim == 2 else cv2.COLOR_BGR2BGRA)
        return trim(img)
    return _drawn(quick_edges(data.decode(errors="replace")), px)


def draw_text(text: str, px: int, colour: str = "#fff") -> np.ndarray:
    """A text drawn px wide.

    resvg shapes a line in one font and garbles a flag or a joined emoji among words, so the words
    and the emoji are drawn apart, on one baseline, and set side by side.
    """

    # each its x, font and words
    def draw(em: float, width: float, *texts: tuple[float, str, str]) -> np.ndarray:
        return draw_svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width * em}" height="{2 * em}" '
            f'fill="{colour}" stroke="#000" stroke-width="{OUTLINE * em}" '
            f'stroke-linejoin="round" paint-order="stroke" font-size="{em}" font-weight="800">'
            + "".join(
                f'<text x="{x * em}" y="{1.4 * em}" font-family="{font}">{escape(words)}</text>'
                for x, font, words in texts
            )
            + "</svg>",
            skip_system_fonts=True,
            font_files=FONTS,
        )

    def line(em: float) -> np.ndarray:
        parts, before = [], None
        for run in EMOJI.split(text):
            if not run.strip():
                before = before and before + run
                continue
            img = draw(
                em, len(run) + 2, (1, EMOJI_FONT if EMOJI.fullmatch(run) else "Geist", run.strip())
            )
            x, _, w, _ = cv2.boundingRect(img[..., 3])
            if before:
                gap = 0.2 if before[-1].isspace() or run[0].isspace() else 0.03
                parts.append(np.zeros((img.shape[0], round(gap * em), 4), np.uint8))
            parts.append(img[:, x : x + w])
            before = run
        return trim(np.concatenate(parts, 1))

    # a character neither font has would be drawn as an empty box, the same as the last one here,
    # which no font has
    chars = [c for c in dict.fromkeys(text) if not c.isspace()] + ["\U0010fffd"]
    cells = np.split(
        draw(32, 3 * len(chars), *((3 * i + 1, "Geist", c) for i, c in enumerate(chars))),
        len(chars),
        1,
    )
    if none := " ".join(c for c, cell in zip(chars[:-1], cells) if (cell == cells[-1]).all()):
        raise ValueError(
            f"there is no {none} in the captions' font"
            + (
                " or among the emoji: use an emoji, or an icon"
                if EMOJI_FILE
                else ", and this computer has no emoji: use an icon"
            )
        )
    return line(100 * px / line(100).shape[1])


def _picture(o: Icon | Text, px: int, edit: Path) -> np.ndarray:
    """The overlay's picture, px wide: colour times alpha (0-255), then alpha (0-1)."""
    img = draw_icon(file_of(o, edit), px) if isinstance(o, Icon) else draw_text(o.text, px)
    if img.shape[1] != px:
        img = cv2.resize(
            img,
            (px, max(1, round(img.shape[0] * px / img.shape[1]))),
            interpolation=cv2.INTER_AREA if img.shape[1] > px else cv2.INTER_CUBIC,
        )
    out = img.astype(np.float32)
    out[..., 3] /= 255
    out[..., :3] *= out[..., 3:]
    return out


# ---------- memes ----------

# the part of the frame each layout covers: its centre, its width and its height, as shares of the
# frame
AREA = {
    "full-screen": (0.5, 0.5, 1, 1),
    "top-half": (0.5, 0.25, 1, 0.5),
    "centred": (0.5, 0.5, 0.76, 0.32),
}
# from a caption's place up to the top half's edge
SEAM = captions.Painter.BASELINE - captions.Painter.CAP / 2 - 0.5
# how far a meme's pattern goes in a second, to the right and down, as shares of its own width:
# it is back where it began after 25 s. Slow, as it is behind words that somebody reads
DRIFT = (0.04, 0.04)


def _on_white(img: np.ndarray) -> np.ndarray:
    """A picture in three colours (BGR): what is transparent in it is white."""
    if img.shape[2] == 3:
        return img
    a = img[..., 3:] / 255
    return (img[..., :3] * a + 255 * (1 - a)).round().astype(np.uint8)


def _meme(file: Path, fps: float, n: int, clear: bool = False) -> list[np.ndarray]:
    """What a meme shows on each of the reel's next n frames, at its own pace and size.

    BGR; what is transparent in it is white, or stays so (BGRA) for its pattern to show: `clear`.
    Fewer than n when it is over before, as a still is after one. An article (news_article.py), a
    PNG that moves once, has all n: it stays as it ends.
    """
    if file.suffix.lower() == ".png":
        data = file.read_bytes()
        if b"acTL" in data[: max(0, data.find(b"IDAT"))]:
            moving = cv2.imdecodeanimation(np.frombuffer(data, np.uint8))[1]
            if moving.loop_count == 1 and moving.frames:
                frames = moving.frames if clear else [_on_white(f) for f in moving.frames]
                moves = [
                    f
                    for f, ms in zip(frames, moving.durations)
                    for _ in range(round(ms * fps / 1000))
                ]
                return [*moves, *[frames[-1]] * n][:n]
        img = draw_icon(file, 0)
        return [img if clear else _on_white(img)]
    head = file.read_bytes()[:10]
    if head[:3] != b"GIF":  # sites send WebP, or a web page, under that name
        raise ValueError("it is not a GIF, whatever its name says")
    w, h = int.from_bytes(head[6:8], "little"), int.from_bytes(head[8:], "little")
    # ponytail: what moves in it is all in memory, 2.8 MB for a frame of 720 x 1280; read it as it
    # plays if they get large
    r = ffmpeg.run(
        *("ffmpeg", "-v", "error", "-i", str(file), "-vf", f"fps={fps}"),
        *("-frames:v", str(n), *ffmpeg.FRAMES, "-"),
        check=False,
    )
    if not r.stdout:
        raise ValueError("it is not a GIF that ffmpeg can read")
    pics: list[np.ndarray] = []
    for pic in np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3):
        # one that stays is kept once
        pics.append(pics[-1] if pics and np.array_equal(pic, pics[-1]) else pic.copy())
    return pics


def cover_area(pic: np.ndarray, w: int, h: int) -> np.ndarray:
    """The picture scaled until it covers w x h px, and cropped to that, alike on both sides.

    It is scaled as much in width as in height. As _picture gives it: colour times alpha, then
    alpha, which is 1 all over for a picture in three colours.
    """
    ph, pw = pic.shape[:2]
    k = max(w / pw, h / ph)
    # middle on middle
    m = np.array(
        [[k, 0, (w - 1 - k * (pw - 1)) / 2], [0, k, (h - 1 - k * (ph - 1)) / 2]], np.float32
    )
    clear = pic.shape[2] == 4
    if clear:  # times alpha before it is scaled: what is clear has no colour to bleed
        pic = pic.astype(np.float32)
        pic[..., 3] /= 255
        pic[..., :3] *= pic[..., 3:]
    # ponytail: nothing smooths a picture it makes smaller: fine down to half its size; INTER_AREA
    # first for larger stills
    out = cv2.warpAffine(pic, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if clear:
        return out
    return cv2.merge([out.astype(np.float32), np.ones((h, w), np.float32)])


def drift(seconds: float) -> tuple[float, float]:
    """How far a pattern has gone after so long, to the right and down: shares of its width."""
    return DRIFT[0] * seconds, DRIFT[1] * seconds


def _tile(edit: Path, name: str, px: int) -> np.ndarray:
    """A pattern of the edit as it is repeated: BGR, px wide. A ValueError when there is none."""
    if not (edit / name).is_file():
        raise ValueError(f"there is no file {name} in this reel")
    data = (edit / name).read_bytes()
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if img is None:
        raise ValueError(f"its pattern {name} is not a picture")
    return cv2.resize(
        img,
        (px, max(1, round(img.shape[0] * px / img.shape[1]))),
        interpolation=cv2.INTER_AREA if img.shape[1] > px else cv2.INTER_CUBIC,
    )


def _on_pattern(pic: np.ndarray, tile: np.ndarray, seconds: float) -> None:
    """Put its pattern behind a meme's picture, as far as it has gone after so long: in place.

    pic: as cover_area gives it. The tile goes on where it ends, in both directions, and between
    two pixels too: so it moves evenly, however slowly.
    """
    h, w = pic.shape[:2]
    high, wide = tile.shape[:2]
    right, down = (d * wide for d in drift(seconds))
    move = np.array([[1, 0, right % wide], [0, 1, down % high]], np.float32)
    ground = cv2.warpAffine(tile, move, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    pic[..., :3] += ground * (1 - np.clip(pic[..., 3:], 0, 1))
    pic[..., 3] = 1


# ---------- on the reel ----------


def span(tl: Timeline, o: Overlay) -> tuple[float, float] | None:
    """When o comes in and is gone (reel seconds, on the frame grid).

    None when its moment is not in the reel.
    """
    # the frames the shots start and end on
    cuts = list(accumulate((s.frames for s in tl.shots), initial=0))

    # of the scene on screen on frame n: the frames its shots start on, then its end
    def scene(n: float) -> list[int]:
        here = next(
            (s.scene for s, end in zip(tl.shots, cuts[1:]) if n < end - 1e-6), tl.shots[-1].scene
        )
        return sorted(
            {c for s, *both in zip(tl.shots, cuts, cuts[1:]) if s.scene == here for c in both}
        )

    # of words at t: the cut's, when they are near one
    def frame(t: float, cuts: list[int], event: str = "start") -> int:
        cut = min(cuts, key=lambda c: abs(c - t * tl.fps))
        return cut if abs(cut - t * tl.fps) <= NEAR_S[event] * tl.fps else round(t * tl.fps)

    a = None
    if o.at is not None:
        at = reel_time(tl, o.at)
        a = None if at is None else round(at * tl.fps)
    elif o.words is not None and (found := spoken(tl, o.words)[o.nth - 1 :]):
        start, end = found[0]
        # not on the next scene's cut
        a = frame(end if o.event == "end" else start, scene(start * tl.fps)[:-1], o.event)
    if a is None or a >= cuts[-1]:
        return None
    if o.until is None:
        assert o.dur is not None  # an overlay has the one or the other
        b = a + round(o.dur * tl.fps)
    elif o.until == "scene":
        b = scene(a)[-1]
    else:
        least = max(READ_S, o.enter_dur) * tl.fps
        # the next cut, or its scene's end
        b = min([scene(a)[-1], *(c for c in cuts if c >= a + least)])
        if o.until != "cut":  # the words, the first time they are said once it is in place
            said = (frame(t, cuts) for t, _ in spoken(tl, o.until))
            b = next((n for n in said if n >= a + o.enter_dur * tl.fps), b)
    return a / tl.fps, min(b, cuts[-1]) / tl.fps


class NotInReelError(Exception):
    """The moment of an overlay or a sound is not in the reel, so it is left out."""


def _where(o: Overlay) -> str:
    """What the place of an overlay goes by."""
    return o.layout if isinstance(o, Meme) else "along its path" if o.path else o.position


@dataclass(eq=False)
class Shown:
    """An overlay on the reel."""

    o: Overlay
    start: float  # reel seconds, on the frame grid
    end: float
    pics: list[np.ndarray]  # what its file shows, frame after frame: one, but for a GIF
    # how much larger than o.width it was drawn: tracking a head that comes closer, it stays sharp
    most: float
    tile: np.ndarray | None = None  # a meme's pattern, as wide as its part of the frame

    def __str__(self) -> str:
        """Say when it shows, where, and how it comes in."""
        return f"{self.start:.2f}-{self.end:.2f} s of the reel, {_where(self.o)}, {self.o.enter}"


class Drawer:
    """Draws the edit's overlays on the reel's frames.

    What cannot be drawn (no such picture, a file that is none) is an error here, before the render
    starts; an overlay on a moment the cut leaves out is only left out.
    """

    def __init__(self, tl: Timeline, overlays: Overlays, faces: Faces, edit: Path) -> None:
        self.tl, self.edit = tl, edit
        self.shots, n = [], 0  # the shots, with when each starts and ends in the reel
        for s in tl.shots:
            self.shots.append((n / tl.fps, (n + s.frames) / tl.fps, s))
            n += s.frames
        self.faces = np.array(faces.faces, np.float64).reshape(-1, 5).T
        self.shown: list[Shown] = []
        if overlays.overlays:
            self._need_face()
        for i, o in enumerate(overlays.overlays):
            name = f"overlays.{i} ({name_of(o)})"  # as the format's own errors count
            try:
                shown = self.add(o, partial(log.warning, "%s: %s", name))
            except NotInReelError as e:
                log.warning("%s: %s: left out", name, e)
            except (ValueError, OSError) as e:
                raise ValueError(f"{name}: {e}") from e
            else:
                log.info("%s: %s", name, shown)

    def add(self, o: Overlay, warn: Callable[[str], None]) -> Shown:
        """Add an overlay to those that are drawn. `warn` gets what is odd about it.

        A NotInReelError says that its moment is not in the reel, and a ValueError or an OSError
        why it cannot be drawn.
        """
        self._need_face()
        on = span(self.tl, o)
        if on is None:
            raise NotInReelError(
                f"{o.at:.2f} s of the recording is not in the cut (its scene plays another take?)"
                if o.words is None
                else f"{o.words!r} is not said {f'{o.nth} times ' if o.nth > 1 else ''}in the "
                "reel, or only as it ends"
            )
        start, end = on
        if o.until not in (None, "cut", "scene") and not any(
            t > start for t, _ in spoken(self.tl, o.until)
        ):
            warn(
                f"until {o.until!r}, which is not said after it comes in: it goes with the next "
                "cut"
            )
        most = 1.0
        if _where(o) == "tracking":
            widths = self._heads(start, end)[:, 2]
            most = float(widths.max() / widths[0])
        tile = None
        if isinstance(o, Meme):
            frames = round((end - start) * self.tl.fps)
            pics = _meme(file_of(o, self.edit), self.tl.fps, frames, o.pattern is not None)
            if o.pattern:
                tile = _tile(self.edit, o.pattern, round(AREA[o.layout][2] * self.tl.width))
        else:
            pics = [_picture(o, max(2, round(o.width * self.tl.width * most)), self.edit)]
        self.shown.append(Shown(o, start, end, pics, most, tile))
        return self.shown[-1]

    def _need_face(self) -> None:
        if not self.faces.size:
            raise ValueError("faces.json has no face to place the overlays by")

    @cached_property
    def relay(self) -> set[Shown]:
        """The top-half memes that take over from another one.

        Such a one begins on the frame where another one goes at once: it is in place on its first
        frame, and the picture stays down. With its entrance, the presenter would go up and come
        down on the cut.
        """
        tops = [p for p in self.shown if isinstance(p.o, Meme) and p.o.layout == "top-half"]
        return {p for p in tops for q in tops if not q.o.exit_dur and abs(q.end - p.start) < 1e-6}

    def _shot(self, t: float) -> tuple[float, float, TimelineShot]:
        return next((x for x in self.shots if x[0] - 1e-6 <= t < x[1] - 1e-6), self.shots[-1])

    def _view(self, t: float) -> tuple[float, np.ndarray, np.ndarray]:
        """What the frame of reel time t shows: a second of the recording, and its framing.

        The framing and zoom of its shot are what takes a place (x, y) of the recording's frame to
        the reel's (shares of each): k * place + d.
        """
        r0, _, s = self._shot(t)
        src = s.start + (t - r0) * s.speed
        c = crop_at(s, src)
        k = c.zoom / np.array(base_window(self.tl.source.width, self.tl.source.height))
        return src, k, 0.5 - k * (c.x, c.y)

    def head_at(self, t: float) -> tuple[float, float, float, float]:
        """The head on the frame at reel time t, as shares of the frame.

        The face's centre x and y and its width, and the top of the head.
        """
        src, k, d = self._view(t)
        far = (self.faces[0] - src) ** 2
        near = np.exp((far.min() - far) / (2 * SMOOTH_S**2))
        x, y, w, h = self.faces[1:] @ near / near.sum()
        (x, y), (w, h) = k * (x, y) + d, k * (w, h)
        return x, y, w, y - h * (0.5 + CROWN)

    def _heads(self, a: float, b: float) -> np.ndarray:
        return np.array([self.head_at(t) for t in np.arange(a, b - 1e-6, 1 / self.tl.fps)])

    def _rest(self, p: Shown, t: float) -> tuple[float, float, float, float, float]:
        """Where p rests on the frame of reel time t: its centre, width and height, and its scale.

        All but the scale are shares of the frame.
        """
        o = p.o
        if isinstance(o, Meme):
            return *AREA[o.layout], 1.0
        tracking = o.position == "tracking" and not o.path
        h, w = p.pics[0].shape[:2]
        h, w = h / p.most / self.tl.height, w / p.most / self.tl.width
        # its place: by the head as it appears when it tracks, or else over its whole time in this
        # shot, so that it can keep still: at the head's mean place, and above the highest the head
        # gets
        r0, r1, _ = self._shot(t)
        heads = (
            np.array([self.head_at(p.start)])
            if tracking
            else self._heads(max(p.start, r0), min(p.end, r1))
        )
        hx, hy, hw = heads[:, :3].mean(0)
        x = hx + o.offset[0]
        y = (hy if o.position == "overlapping" else heads[:, 3].min() - GAP - h / 2) + o.offset[1]
        k = 1.0
        if tracking:  # the same place beside the face, in face widths
            nx, ny, nw, _ = self.head_at(t)
            k = nw / hw
            x, y = nx + (x - hx) * k, ny + (y - hy) * k
        if o.path:  # not by the head
            src, scale, d = self._view(t)
            at, *place = np.array(o.path).T
            x, y = scale * [np.interp(src, at, v) for v in place] + d + o.offset
        w, h = w * k, h * k
        mx, my = min(0.5, MARGIN + w / 2), min(0.5, MARGIN + h / 2)
        return min(max(x, mx), 1 - mx), min(max(y, my), 1 - my), w, h, k

    def track(self, p: Shown) -> list[tuple[float, float, float, float, float, float]]:
        """The place of p while it shows, as shared.ShownEntry has it.

        Once in each shot, or every 0.1 s where it moves with something.
        """
        follows = not isinstance(p.o, Meme) and (p.o.path or p.o.position == "tracking")
        at = (
            np.arange(p.start, p.end, 0.1)
            if follows
            else [
                max(p.start, a)
                for a, b, _ in self.shots
                if a < p.end - 1e-6 and b > p.start + 1e-6
            ]
        )
        down = isinstance(p.o, Meme) and p.o.layout == "top-half"
        places = []
        for t in at:
            place = (t, *self._rest(p, t)[:4], self._room(p, t) if down else 0)
            second, x, y, w, h, lower = (round(float(v), 4) for v in place)
            places.append((second, x, y, w, h, lower))
        return places

    def _motion(self, p: Shown, t: float) -> tuple[float, float]:
        """How far p has come in on the frame of reel time t, and how much its end has left of it.

        It is already under way on its first frame, and 1 enter_dur later. Its end has left 1 of
        it, then down to 0.
        """
        return (
            1.0 if p in self.relay else min(1.0, (t - p.start + 1 / self.tl.fps) / p.o.enter_dur),
            min(1.0, (p.end - t) / p.o.exit_dur) if p.o.exit_dur else 1.0,
        )

    def pose(self, p: Shown, t: float) -> tuple[float, float, float, float]:
        """Where p is on the frame of reel time t: its centre, its scale and its opacity.

        The centre is in shares of the frame.
        """
        o, (x, y, w, h, k), (u, a) = p.o, self._rest(p, t), self._motion(p, t)
        if o.enter == "fade-in":
            return x, y, k, min(a, u)
        far = (1 - u) ** 3  # from just outside the frame, slowing down into place
        x += far * ({"left": -w / 2, "right": 1 + w / 2}.get(o.side, x) - x)
        y += far * ({"top": -h / 2, "bottom": 1 + h / 2}.get(o.side, y) - y)
        return x, y, k, a

    def _room(self, p: Shown, t: float) -> float:
        """How far down the picture goes under the top-half meme p, a share of its height.

        It is still from one cut to the next.
        """
        r0, r1, _ = self._shot(t)
        return min(max(0.75 - self._heads(max(p.start, r0), min(p.end, r1))[:, 1].mean(), 0), 0.5)

    def _make_room(self, img: np.ndarray, p: Shown, t: float) -> float:
        """Move the picture down, along with the meme p over its top half.

        Until the face is in the middle of the lower half. Returns how far the caption goes up
        meanwhile, to the edge of p: it would be on the eyes.
        """
        u, a = self._motion(p, t)
        moved = (1 - (1 - u) ** 3) * a
        down = round(moved * self._room(p, t) * len(img))
        # p covers what it uncovers
        img[:] = cv2.copyMakeBorder(img, down, 0, 0, 0, cv2.BORDER_REFLECT)[: len(img)]
        return moved * SEAM

    def __call__(self, img: np.ndarray, t: float) -> float:
        """Draws on img (BGR, in place) the overlays on screen on the frame of reel time t.

        Gives how much higher than usual the caption goes, as a share of the frame's height.
        """
        height, width = img.shape[:2]
        up = 0.0
        now = [p for p in self.shown if p.start - 1e-6 <= t < p.end - 1e-6]
        for p in now:  # the confetti first: behind every overlay
            if isinstance(p.o, Icon) and p.o.confetti:
                land = p.start + LANDED * p.o.enter_dur
                x, y, *_ = self.pose(p, land)
                _confetti(img, x * width, y * height, t - land, p.end - land, self.shown.index(p))
        for p in now:
            pic = p.pics[round((t - p.start) * self.tl.fps) % len(p.pics)]
            if isinstance(p.o, Meme):
                if p.o.layout == "top-half":
                    up = self._make_room(img, p, t)
                *_, w, h = AREA[p.o.layout]
                pic = cover_area(pic, round(w * width), round(h * height))
                if p.tile is not None:
                    _on_pattern(pic, p.tile, t - p.start)
            x, y, k, a = self.pose(p, t)
            _paste(img, pic, x * width, y * height, k / p.most, a)
        return up


def _paste(
    img: np.ndarray, pic: np.ndarray, x: float, y: float, scale: float, opacity: float
) -> None:
    """Draw pic on img, centred on (x, y) px.

    On whole pixels at its own size, as sharp as it was drawn, and between them when it is scaled,
    so it does not jump from one to the next.
    """
    h, w = pic.shape[0] * scale, pic.shape[1] * scale
    left, top = x - w / 2, y - h / 2
    if scale == 1:
        left, top = round(left), round(top)
    x0, y0 = max(0, int(np.floor(left))), max(0, int(np.floor(top)))
    x1, y1 = min(img.shape[1], int(np.ceil(left + w))), min(img.shape[0], int(np.ceil(top + h)))
    if x1 <= x0 or y1 <= y0:
        return  # still outside the frame
    part = cv2.warpAffine(
        pic,
        np.array([[scale, 0, left - x0], [0, scale, top - y0]], np.float32),
        (x1 - x0, y1 - y0),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    roi = img[y0:y1, x0:x1]
    roi[...] = np.clip(
        roi * (1 - opacity * part[..., 3:]) + opacity * part[..., :3], 0, 255
    ).round()


# ---------- confetti ----------

# how many, how fast they leave, how large they are (on a frame 720 px wide)
PIECES, SPEED, SIZE = 100, 34, 2.0
COLOURS = [
    tuple(bytes.fromhex(c)[::-1])
    for c in ("26ccff", "a25afd", "ff5e7e", "88ff5a", "fcff42", "ffa62d", "ff36ff")
]


def _confetti(img: np.ndarray, x: float, y: float, age: float, life: float, seed: int) -> None:
    """A burst of confetti from (x, y) px in every direction, `age` seconds old.

    It fades over its `life`. The colours and the motion are canvas-confetti's
    (https://github.com/catdad/canvas-confetti, ISC licence, (c) 2020 Kiril Vatev), its steps of
    1/60 s added up so that any frame can be drawn on its own.
    """
    if not 0 <= age < life:
        return
    # the same burst on every frame and render
    r, n = np.random.default_rng(seed).random((6, PIECES)), 60 * age
    # each step 0.9 of the last
    angle, far = 2 * np.pi * r[0], SPEED * (0.5 + r[1]) * (1 - 0.9**n) / (1 - 0.9)
    centre = np.array([np.cos(angle) * far, np.sin(angle) * far + 3 * n])  # and 3 px down a step
    wobble = 10 * r[2] + np.minimum(0.11, 0.05 + 0.1 * r[3]) * n
    tilt = np.pi * (0.25 + 0.5 * r[4]) + 0.1 * n
    a = 10 * np.cos(wobble)
    b = 10 * np.sin(wobble)
    c = (2 + r[5]) * np.cos(tilt)
    d = (2 + r[5]) * np.sin(tilt)
    # its four corners as it turns
    paper = SIZE * np.array([[0 * a, 0 * a], [a, d], [a + c, b + d], [c, b]])
    corners = (centre + paper) * img.shape[1] / 720 + np.array([[x], [y]])
    burst = img.copy()
    for k in range(PIECES):
        cv2.fillPoly(
            burst,
            [np.round(corners[:, :, k] * 16).astype(np.int32)],
            COLOURS[k % len(COLOURS)],
            cv2.LINE_AA,
            4,
        )
    cv2.addWeighted(burst, 1 - age / life, img, age / life, 0, dst=img)
