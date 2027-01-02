"""What Claude draws and what it makes a sound of, where it has no shell.

It is a list of shapes, of moving parts or of tones, checked, and made here by the pens of the
creative-analysis skill (hand.py, styles.py) and by numpy. Nothing in a list is code, and every
number in it has its limits.

drawing
    Shapes, from the back to the front: an icon, in the reel's style.
scene
    Parts with their steps in time: a GIF of 25 frames a second, on a page of its layout's size.
sound
    Tones and noise, each with its moment: a WAV.
"""

from __future__ import annotations

import subprocess
import sys
import time
import wave
from contextlib import suppress
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Annotated, Any, Literal, Self

import cv2
import numpy as np
from pydantic import AllowInfNan, Field, TypeAdapter, ValidationError, model_validator

from engine import ffmpeg
from engine.video.overlays import draw_svg
from shared import ROOT, Model, writing

FPS, RATE = 25, 48000
LAYOUTS = {"top-half": (720, 640), "full-screen": (720, 1280)}
# units: an icon is no larger, and a part of a scene goes no further off its page
ICON, OUTSIDE = 600, 800
# units: how long one line can be, and all lines of a picture. The fullest of the skill's examples
# has 7000
LINE, LINES = 8000, 100_000
LONG = 600  # seconds that the drawing of a scene can take

_Number = Annotated[float, AllowInfNan(False)]
_At = Annotated[_Number, Field(ge=-1500, le=1500)]
_Far = Annotated[_Number, Field(ge=1, le=1500)]
_Turn = Annotated[_Number, Field(ge=-3600, le=3600)]
_Size = Annotated[_Number, Field(ge=0.02, le=10)]
_Points = list[tuple[_At, _At]] | None

# a Hand or a Pixel: the skill's pens are loaded while the program runs (load_pens)
Pen = Any
# what a step holds, whole: numbers, words, and lists and dicts of them
Json = Any


@cache
def load_pens() -> ModuleType:
    """styles.py of the creative-analysis skill: a pen for each style that icons are drawn in."""
    # where hand.py is too, which it imports
    sys.path.append(str(ROOT / "engine/creative/skill"))
    import styles  # type: ignore[import-not-found]  # a file of the skill, not a package

    return styles


class Shape(Model):
    """One shape of a drawing: the one of these that is given."""

    circle: tuple[_At, _At, _Far, _Far] | None = None
    box: tuple[_At, _At, _Far, _Far, _Far] | None = None
    blob: _Points = Field(None, min_length=3, max_length=60)
    poly: _Points = Field(None, min_length=3, max_length=60)
    line: _Points = Field(None, min_length=2, max_length=60)
    band: _Points = Field(None, min_length=2, max_length=60)
    dash: tuple[_At, _At, _Turn, _Far] | None = None
    heart: tuple[_At, _At, _Far] | None = None
    dot: tuple[_At, _At, _Far] | None = None
    write: tuple[Annotated[str, Field(min_length=1, max_length=20)], _At, _At, _Far] | None = None
    group: Group | None = None
    color: Literal["ink", "cream", "amber", "orange", "purple", "brown", "pink", "red", "none"] = (
        "ink"
    )
    wide: float | None = Field(None, ge=2, le=200)  # of a line, a band and a dash
    pen: float | None = Field(None, ge=2, le=40)  # of the line round a shape

    @model_validator(mode="after")
    def _one(self) -> Self:
        if len(given := self.model_dump(exclude={"color", "wide", "pen"}, exclude_none=True)) != 1:
            raise ValueError(
                "a shape is one of circle, box, blob, poly, line, band, dash, heart, dot, write "
                "or group"
            )
        if self.color == "none" and not given.keys() & {"circle", "box", "blob", "poly"}:
            raise ValueError("only a circle, a box, a blob or a poly can have no colour")
        if (
            p := given.get("blob") or given.get("poly") or given.get("line") or given.get("band")
        ) and np.ptp(p, 0).max() < 2:
            raise ValueError("its points are all in one place")
        return self


class Group(Model):
    """Shapes drawn about 0, 0, and put where they go."""

    x: _At = 0
    y: _At = 0
    turn: _Turn = 0
    size: _Size = 1
    shapes: list[Shape] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _flat(self) -> Self:
        if any(s.group for s in self.shapes):
            raise ValueError("a group has no group in it")
        return self


Shape.model_rebuild()
_Shapes = Annotated[list[Shape], Field(min_length=1, max_length=120)]
_SHAPES = TypeAdapter(_Shapes)

# what Claude is told of a request stands beside the format of its list
DRAW_REQUEST = """- {"do": "draw", "name": "coffee mug", "shapes": […]} draws an icon in the \
reel's style, and shows it. The same name again draws it anew. shapes: A list of shapes, from the \
back to the front, on a page of any place and about as many units wide as the icon shows in \
pixels of a frame 720 wide, x to the right and y down. A shape is one of: {"circle": [x, y, rx, \
ry]}, its middle and its radii; {"box": [x, y, width, height, r]}, with corners as round as r; \
{"blob": [[x, y], …]}, round and lumpy through the points; {"poly": [[x, y], …]}, with corners \
and straight sides; {"line": [[x, y], …], "wide": 8}, a stroke: for one wider than 30, take a \
band, a box or a blob; {"band": [[x, y], …], "wide": 24}, a fat line with a line along its sides; \
{"dash": [x, y, angle, length], "wide": 4}, a tick; {"heart": [x, y, width]}; {"dot": [x, y, r]}, \
with no line round it, as an eye or a cheek; {"write": ["GO", x, y, height]}, capitals and \
digits, from their upper left; {"group": {"x", "y", "turn", "size", "shapes"}}, shapes drawn \
about 0, 0 and put at x, y, turned by so many degrees and so many times as large. Each has a \
"color": ink, cream, amber, orange, purple, brown, pink or red, and none for a circle, a box, a \
blob or a poly that is only gone round. "pen" is how wide the line round a shape is: 7 when left \
out, 5 for a small shape, 4 for a tiny one."""


def _pen(style: str, name: str, room: list[float]) -> Pen:
    """A pen of a style that stops before a line that no picture needs.

    Sixty points to and fro, or a small thing made a hundred times as large, fill the memory long
    before their size can be looked at. `room`: how many units of line are left, for all the pens
    of one picture.
    """
    h = load_pens().STYLES[style](name)
    seen = h._seen
    sides = 2 if style == "hand" else 1  # a stroke by hand is a line all round it

    def so_far(p: np.ndarray) -> None:
        long = float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()) * max(1.0, 1 / h.k) / sides
        room[0] -= long
        if long > LINE:
            raise ValueError(f"a line in it is {long:.0f} units long, and one is at most {LINE}")
        if room[0] < 0:
            raise ValueError(f"all its lines together are more than {LINES} units long")
        seen(p)

    h._seen = so_far
    return h


def _draw(h: Pen, shapes: list[Shape]) -> None:
    """The shapes by a pen of the skill's."""
    pens = load_pens()
    by_hand = type(h) is pens.Hand
    for s in shapes:
        c = None if s.color == "none" else getattr(pens, s.color.upper())
        if s.circle:
            h.blob(pens.circle(*s.circle), c, s.pen)
        elif s.box:
            x, y, w, t, r = s.box
            h.blob(
                (pens.hand if by_hand else pens).rounded(x, y, w, t, min(r, w / 2, t / 2)),
                c,
                s.pen,
            )
        elif s.blob or s.poly:
            (h.blob if s.blob else h.poly)(s.blob or s.poly, c, s.pen)
        elif s.line:
            h.line(s.line, s.wide or 8, c)
        elif s.band:
            h.band(s.band, s.wide or 24, c)
        elif s.dash:
            h.dash(*s.dash, s.wide or 4, c)
        elif s.heart:
            pens.heart(h, *s.heart[:2], s.heart[2] / 52, c)
        elif s.dot:
            h.dot(*s.dot, c)
        elif s.group:
            with h.turned(s.group.x, s.group.y, s.group.turn, s.group.size):
                _draw(h, s.group.shapes)
        elif s.write:
            text, x, y, size = s.write
            if by_hand:
                pens.hand.write(h, text, x, y, size, size * 0.16, c)
            else:
                h.write(text, x, y, size, size * 0.16, c)


def _beside(h: Pen) -> float:
    """How far a line is painted past its middle, which is all that the pens of styles.py count.

    Their picture is so much larger, and its memory.
    """
    return 0.7 * max((m.w or m.edged for m in getattr(h, "marks", ())), default=0)


def drawing(style: str, name: str, shapes: list) -> tuple[str, bytes]:
    """What Claude drew, by the pen of a style: the file's ending, and the file.

    Nothing in it is Claude's own text.
    """
    pens, h = load_pens(), _pen(style, name, [LINES])
    _draw(h, _SHAPES.validate_python(shapes))
    if h.lo is None or (most := float(max(h.hi - h.lo))) < 2:
        raise ValueError("nothing is seen in it")
    if (most := most + 2 * _beside(h)) > ICON:
        raise ValueError(f"it is {most:.0f} units large, and an icon is at most {ICON}")
    return (
        (".svg", h.svg().encode())
        if style == "hand"
        else (".png", cv2.imencode(".png", h.picture(pens.SHARP))[1].tobytes())
    )


# ---------- a scene ----------


class Step(Model):
    """What is so from a second on. What a step does not say stays as it was in the step before."""

    at: Annotated[_Number, Field(ge=0, le=6)]
    x: _At | None = None
    y: _At | None = None
    turn: _Turn | None = None
    size: _Size | None = None
    draw: _Shapes | None = None


class Part(Model):
    """A part of a scene: what it looks like at each step, and when it is gone."""

    steps: list[Step] = Field(min_length=1, max_length=40)
    until: Annotated[_Number, Field(gt=0, le=6)] | None = None  # it is gone then

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.steps[0].draw is None:
            raise ValueError("its first step has no draw")
        if any(b.at <= a.at for a, b in zip(self.steps, self.steps[1:])):
            raise ValueError("each step comes later than the one before")
        return self


class Scene(Model):
    """An animated scene: its page, how long it lasts, and its parts from the back to the front."""

    layout: Literal["top-half", "full-screen"]
    seconds: Annotated[_Number, Field(ge=0.4, le=6)]
    page: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    parts: list[Part] = Field(min_length=1, max_length=40)


SCENE_REQUEST = """- {"do": "scene", "name": "loading", "layout": "top-half", "seconds": 2.4, \
"page": "#f1e6d2", "parts": […]} makes an animated scene in the reel's style, a GIF that shows as \
a meme, and shows eight of its frames. layout: top-half, a page 720 wide and 640 high, or \
full-screen, 720 and 1280. seconds: 0.4 to 6. page: its colour. parts: from the back to the \
front, each {"steps": [{"at": 0, "x": 360, "y": 300, "turn": 0, "size": 1, "draw": [shapes, as \
above, about 0, 0]}, …], "until": 2}. A part comes at its first step's second and stays, or is \
gone at its until. A step says only what is new from the step before, and between two steps all \
numbers move: x, y, turn and size, and those of the shapes too when both steps draw the same \
kinds of shapes in the same order (a bar that grows is a box with another width). Words and \
colours change at their step. To hold still, leave out further steps."""


def _between(a: Json, b: Json, k: float) -> Json:
    """What is `k` of the way from a to b: numbers move, in lists and shapes of one form.

    What has nothing between (words, colours, another drawing) stays as it is until b.
    """
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a + (b - a) * k
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and len(a) == len(b):
        return [_between(x, y, k) for x, y in zip(a, b)]
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        return {key: _between(a[key], b[key], k) for key in a}
    return a


def _states(part: Part) -> list[dict]:
    """Each step of a part, whole."""
    now: dict[str, Json] = {"x": 0.0, "y": 0.0, "turn": 0.0, "size": 1.0}
    out = []
    for step in part.steps:
        now = now | step.model_dump(exclude_none=True)
        out.append(now)
    return out


def _at(steps: list[dict], t: float) -> dict | None:
    """A part as it is at a second; None before it comes.

    From one step to the next it is quick at first and slows down.
    """
    i = sum(s["at"] <= t + 1e-6 for s in steps) - 1
    if i < 0:
        return None
    if i == len(steps) - 1:
        return steps[i] | {"at": 0}
    a, b = steps[i], steps[i + 1]
    return _between(a, b, 1 - (1 - (t - a["at"]) / (b["at"] - a["at"])) ** 3) | {"at": 0}


def _page(
    style: str, name: str, size: tuple[int, int], colour: str, parts: list[dict | None]
) -> np.ndarray:
    """One frame, BGR. Each part has a pen of its own, so that one that moves shakes no other."""
    w, t = size
    room: list[float] = [LINES]
    drawn = []
    for i, p in enumerate(parts):
        if p:
            h = _pen(style, f"{name}-{i}", room)
            with h.turned(p["x"], p["y"], p["turn"], p["size"]):
                for s in p["draw"]:
                    # its steps were right: on the way from one to the next the points of a line
                    # can meet, and it is not seen
                    with suppress(ValidationError):
                        _draw(h, [Shape.model_validate(s)])
            if h.lo is None:  # a blank
                continue
            far = OUTSIDE - _beside(h)
            if h.lo.min() < -far or h.hi[0] > w + far or h.hi[1] > t + far:
                raise ValueError(f"part {i + 1} goes more than {OUTSIDE} units off the page")
            drawn.append(h)
    if style == "hand":
        return draw_svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {t}" width="{w}" '
            f'height="{t}"><rect width="{w}" height="{t}" '
            f'fill="{colour}"/>{"".join(x for h in drawn for x in h.out)}</svg>'
        )[..., :3]
    page = load_pens().STYLES[style](name)
    page.marks = [m for h in drawn for m in h.marks]
    if drawn:
        page.lo, page.hi = np.min([h.lo for h in drawn], 0), np.max([h.hi for h in drawn], 0)
    return page.frame(w, t, colour)


def scene(style: str, name: str, to: Path, what: dict) -> list[tuple[float, np.ndarray]]:
    """The GIF of a scene. Gives eight of its frames, each with its second, to look at."""
    s = Scene.model_validate(what)
    size = LAYOUTS[s.layout]
    parts = [(p, _states(p)) for p in s.parts]
    count = max(1, round(s.seconds * FPS))
    was: list[dict | None] | None = None  # the parts on the frame that was drawn last
    picture: np.ndarray  # that frame
    shown: list[tuple[float, np.ndarray]] = []
    some = {round(i * (count - 1) / 7) for i in range(8)}
    until = time.monotonic() + LONG
    with writing(to) as part:
        ff = subprocess.Popen(
            [
                *("ffmpeg", "-v", "error", "-y", *ffmpeg.FRAMES),
                *("-s", f"{size[0]}x{size[1]}", "-r", str(FPS), "-i", "-"),
                *("-vf", "split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=none"),
                *("-f", "gif", str(part)),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with ff:
            assert ff.stdin  # it is a pipe
            for n in range(count):
                t = n / FPS
                now = [
                    None if p.until is not None and t >= p.until - 1e-6 else _at(steps, t)
                    for p, steps in parts
                ]
                if now != was:  # what stands still is drawn once
                    if time.monotonic() > until:
                        raise ValueError(
                            f"it is not drawn after {LONG // 60} minutes: put less in it, or let "
                            "less of it move"
                        )
                    was = now
                    picture = _page(style, name, size, s.page, now)
                ff.stdin.write(picture.tobytes())
                if n in some:
                    shown.append((t, picture))
        if ff.returncode:
            raise RuntimeError("ffmpeg could not write the scene")
    return shown


# ---------- a sound ----------


class Tone(Model):
    """A tone or a noise: its pitch, when it plays, how loud, and how it fades."""

    wave: Literal["sine", "square", "triangle", "saw", "noise"]
    # from, to. Of noise: its lowest and highest
    hz: tuple[
        Annotated[_Number, Field(ge=30, le=16000)], Annotated[_Number, Field(ge=30, le=16000)]
    ]
    at: Annotated[_Number, Field(ge=0, le=1.4)] = 0
    dur: Annotated[_Number, Field(ge=0.01, le=1.5)]
    loud: Annotated[_Number, Field(gt=0, le=1)] = 1
    attack: Annotated[_Number, Field(ge=0, le=0.5)] = 0.003  # seconds until it is at its loudest
    # it fades to nothing from there: the higher, the sooner
    fade: Annotated[_Number, Field(ge=0.5, le=8)] = 2


_TONES = TypeAdapter(Annotated[list[Tone], Field(min_length=1, max_length=12)])

SOUND_REQUEST = """- {"do": "sound", "name": "mug", "tones": […]} makes a short sound, a WAV. \
tones: one or a few together, each {"wave": "sine", "hz": [660, 990], "at": 0, "dur": 0.15, \
"loud": 1, "attack": 0.003, "fade": 2}. wave: sine, triangle, square, saw or noise. hz: from and \
to, or of noise its lowest and its highest. at and dur: seconds, 1.5 in all at most. loud: 0 to \
1, beside the others. attack: seconds until it is at its loudest; from there it fades to nothing, \
sooner with a higher fade (0.5 to 8)."""


def sound(to: Path, tones: list) -> float:
    """The WAV of a sound, and how many seconds it lasts."""
    given = _TONES.validate_python(tones)
    seconds = max(x.at + x.dur for x in given)
    if seconds > 1.5:
        raise ValueError(f"it lasts {seconds:.2f} s, and a sound at most 1.5")
    out = np.zeros(round(seconds * RATE) + 1)
    for x in given:
        n = max(2, round(x.dur * RATE))
        t = np.arange(n) / RATE
        if x.wave == "noise":
            noise = np.fft.rfft(np.random.default_rng(len(out)).normal(0, 1, n))
            hz = np.fft.rfftfreq(n, 1 / RATE)
            y = np.fft.irfft(np.where((hz >= min(x.hz)) & (hz <= max(x.hz)), noise, 0), n)
            y /= max(1e-9, np.abs(y).max())
        else:
            # as the ear hears it: even steps are even times
            turns = np.cumsum(np.geomspace(*x.hz, n)) / RATE
            y = {
                "sine": lambda p: np.sin(2 * np.pi * p),
                "square": lambda p: np.where(p % 1 < 0.5, 0.6, -0.6),
                "triangle": lambda p: 4 * np.abs(p % 1 - 0.5) - 1,
                "saw": lambda p: 1.2 * (p % 1) - 0.6,
            }[x.wave](turns)
        rise = np.minimum(1, t / x.attack) if x.attack else 1
        i = round(x.at * RATE)
        out[i : i + n] += (y * rise * (1 - np.arange(n) / (n - 1)) ** x.fade * x.loud)[
            : len(out) - i
        ]
    peak = np.abs(out).max()
    if peak < 1e-4:
        raise ValueError("nothing is heard in it")
    with wave.open(str(to), "wb") as f:
        f.setparams((1, 2, RATE, 0, "NONE", ""))
        f.writeframes((out / peak * 0.7 * 32767).astype("<i2").tobytes())
    return seconds
