"""The timeline of a reel: what plays on which frame of it, and when.

Worked out from the edit each time and never saved, as the edit is the one description of the reel.
The render draws it. And whatever has a place in the reel asks here when that is: the overlays, the
sound effects, and what Claude is told of the scenes.

Every shot is cut on the output's frame grid, so picture and sound stay in sync across any number
of cuts.
"""

from __future__ import annotations

import logging
from itertools import groupby

from pydantic import Field

from engine.script import normalize
from shared import Color, Crop, Cut, CutKind, Level, Model, Sound, Source, runs, zoom_at

from . import captions

log = logging.getLogger(__name__)

FPS = 25.0  # the references' frame rate


class TimelineShot(Model):
    """A shot of the cut on the output's frame grid."""

    scene: str
    take: str
    start: float  # source seconds, on the source's frame grid
    end: float  # start + frames * speed / fps
    speed: float
    frames: int  # output frames
    cut: CutKind
    level: Level
    crop: Crop
    crop_end: Crop | None = None
    zoom_from: float | None = None


class Timeline(Model):
    """What the renderer draws, shot after shot, worked out from the edit (never saved).

    A shot whose start is the previous one's end continues it (one clip, sound unbroken); any other
    start is a cut in time.
    """

    source: Source
    width: int
    height: int
    fps: float
    color: Color = Field(default_factory=Color)  # applied to every frame
    sound: Sound = Field(default_factory=Sound)  # applied to the whole reel's sound
    shots: list[TimelineShot]
    # each caption word, when it starts and ends in the reel (s), its scene
    words: list[captions.Placed] = []
    pages: list[captions.Page] = []  # the captions on screen, in order


def timeline(cut: Cut, color: Color | None = None, sound: Sound | None = None) -> Timeline:
    """The edit on the output's frame grid.

    Every shot of cut.json at its scene's speed, in output frames.
    """
    sfps = cut.source.fps
    out: list[TimelineShot] = []
    for s in cut.scenes:
        for a, b in runs(s.shots):
            # on the source's frame grid (every clip starts >= 0.05 s before its sound)
            a = round(a * sfps) / sfps
            frames = max(1, round((b - a) * FPS / s.speed))
            inner = [p for p in s.shots if p.end > a + 1e-3 and p.start < b - 1e-3]
            f0 = 0
            for j, p in enumerate(inner):
                f1 = (
                    frames
                    if j == len(inner) - 1
                    else min(frames, max(f0 + 1, round((p.end - a) * FPS / s.speed)))
                )
                out.append(
                    TimelineShot(
                        scene=s.scene,
                        take=s.take,
                        start=round(a + f0 * s.speed / FPS, 4),
                        end=round(a + f1 * s.speed / FPS, 4),
                        speed=s.speed,
                        frames=f1 - f0,
                        cut=p.cut,
                        level=p.level,
                        crop=p.crop,
                        crop_end=p.crop_end,
                        zoom_from=p.zoom_from,
                    )
                )
                f0 = f1
    tl = Timeline(
        source=cut.source,
        width=cut.output[0],
        height=cut.output[1],
        fps=FPS,
        color=color or Color(),
        sound=sound or Sound(),
        shots=out,
    )
    tl.words = placed(cut, tl)
    tl.pages = captions.pages(tl.words)
    return tl


def placed(cut: Cut, tl: Timeline) -> list[captions.Placed]:
    """Each caption word of the cut at the time it plays in the reel.

    Through the clip of its scene that plays its start, at that clip's speed. A start up to 0.4 s
    before a clip, in a pause the cut shortened, shows when the clip starts; an end past the
    clip's, when the clip ends.
    """
    # scene: [(source start, end, reel start, speed)]
    spans: dict[str, list[tuple[float, float, float, float]]] = {}
    t = 0.0
    for clip in clips(tl):
        # a take that plays on from one scene into the next is one clip of both
        for scene, part in groupby(clip, key=lambda s: s.scene):
            shots = list(part)
            n, v, a = sum(s.frames for s in shots), shots[0].speed, shots[0].start
            spans.setdefault(scene, []).append((a, a + n * v / tl.fps, t, v))
            t += n / tl.fps
    out: list[captions.Placed] = []
    for s in cut.scenes:
        if s.shots and not s.words:
            log.warning(
                "scene %s has no words for the captions (a cut.json made before them): run `reel "
                "analyze`",
                s.scene,
            )
        sp = spans.get(s.scene, [])
        for w in s.words:
            c = next((c for c in sp if c[0] - 0.02 <= w.start < c[1]), None) or next(
                (c for c in sp if 0 < c[0] - w.start <= 0.4), None
            )
            if c is None:
                log.warning(
                    "caption %r (%.2f s of the recording) is outside the cut of scene %s: left "
                    "out",
                    w.text,
                    w.start,
                    s.scene,
                )
                continue
            a, b, o, v = c
            st, en = (o + (min(max(x, a), b) - a) / v for x in (w.start, w.end))
            out.append((w, round(st, 3), round(max(en, st + 0.05), 3), s.scene))
    return out


def reel_time(tl: Timeline, at: float) -> float | None:
    """When the reel plays the recording's second `at`; None when the cut leaves it out.

    Like a caption (placed), a moment up to 0.4 s before a shot, in a pause the cut shortened,
    plays as the shot starts.
    """
    n, soon = 0, None
    for s in tl.shots:
        if s.start - 0.02 <= at < s.end:
            return n / tl.fps + max(0, at - s.start) / s.speed
        if soon is None and 0 < s.start - at <= 0.4:
            soon = n / tl.fps
        n += s.frames
    return soon


def spoken(tl: Timeline, words: str) -> list[tuple[float, float]]:
    """Every time the reel says these words one after the other (reel seconds).

    From when the first one starts to when the last one ends. Capitals and punctuation do not
    count.
    """
    want = normalize(words)
    said = [(tok, start, end) for w, start, end, _ in tl.words for tok in normalize(w.text)]
    return [
        (said[i][1], said[i + len(want) - 1][2])
        for i in range(len(said) - len(want) + 1)
        if want and [tok for tok, _, _ in said[i : i + len(want)]] == want
    ]


def clips(tl: Timeline) -> list[list[TimelineShot]]:
    """The shots grouped into clips, which play without a cut in time.

    A clip is a run of shots whose source spans touch.
    """
    runs: list[list[TimelineShot]] = []
    for s in tl.shots:
        if runs and abs(runs[-1][-1].end - s.start) < 1e-3 and runs[-1][-1].speed == s.speed:
            runs[-1].append(s)
        else:
            runs.append([s])
    return runs


def crop_at(s: TimelineShot, t: float) -> Crop:
    """The framing of a shot at a second of the recording: on its way, where the shot zooms."""
    if s.crop_end is None:
        return s.crop
    z0 = s.zoom_from if s.zoom_from is not None else s.start
    return zoom_at(s.crop, s.crop_end, (t - z0) / max(1e-6, s.end - z0))
