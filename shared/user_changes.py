"""Your own cuts and shots (Shots), over the planned ones: with_own_shots."""

from __future__ import annotations

import itertools
import logging
import math
import re
from collections.abc import Sequence
from pathlib import Path

from .base import read
from .cut import Cut, CutScene, Played, Shots, Smoothness, Spelled
from .scenes import CaptionWord, Crop, CutKind, PlannedShot, Scenes, SceneTake, runs, zoom_at

log = logging.getLogger(__name__)

# a shot shorter than this is a sliver: none is left between a planned cut and an edge of yours
# near it
SNAP_S = 0.1


class NothingLeftError(ValueError):
    """The cuts of the user leave out every scene."""


def _part(s: PlannedShot, start: float, end: float, cut: CutKind) -> PlannedShot:
    """A shot from start to end only, as it looks then.

    A zoom is cut short, or joined midway, not hurried.
    """
    z = s.start if s.zoom_from is None else s.zoom_from
    to = (
        zoom_at(s.crop, s.crop_end, (end - z) / max(1e-6, s.end - z))
        if s.crop_end and end > z
        else None
    )
    return s.model_copy(
        update=dict(start=start, end=end, cut=cut, crop_end=to, zoom_from=z if to else None)
    )


def _over(shots: list[PlannedShot], own: PlannedShot) -> list[PlannedShot]:
    """A take's shots, with `own` in place of what they show during it.

    Time that was cut out stays out: over a shortened pause, `own` plays on both sides.
    """
    edges = [t for s in shots for t in (s.start, s.end)]
    a, b = (
        min((e for e in edges if abs(e - t) < SNAP_S), key=lambda e: abs(e - t), default=t)
        for t in (own.start, own.end)
    )
    if a == b:  # too short to move: as written
        a, b = own.start, own.end
    out: list[PlannedShot] = []
    spans: list[list[float]] = []  # what `own` covers: one span in each clip
    for s in shots:
        x, y = max(a, s.start), min(b, s.end)
        if x >= y:
            out.append(s)
            continue
        if s.start < x:
            out.append(_part(s, s.start, x, s.cut))
        if y < s.end:
            out.append(_part(s, y, s.end, "split"))
        if spans and spans[-1][1] == x:
            spans[-1][1] = y
        else:
            spans.append([x, y])
    out += [_part(own, x, y, "pause" if k else own.cut) for k, (x, y) in enumerate(spans)]
    return sorted(out, key=lambda s: s.start)


def _without(shots: list[PlannedShot], a: float, b: float) -> list[PlannedShot]:
    """A take's shots without the time from a to b.

    A sliver of a shot that this leaves goes to the shot next to it, or is left out too where there
    is none.
    """
    before = [s if s.end <= a else _part(s, s.start, a, s.cut) for s in shots if s.start < a]
    after = [s if s.start >= b else _part(s, b, s.end, "pause") for s in shots if s.end > b]
    if before and before[-1].end == a and a - before[-1].start < SNAP_S:
        left = before.pop()
        if before and before[-1].end == left.start:
            before[-1] = before[-1].model_copy(update={"end": a})
    if after and after[0].start == b and after[0].end - b < SNAP_S:
        left = after.pop(0)
        if after and after[0].start == left.end:
            after[0] = after[0].model_copy(update={"start": b, "cut": "pause"})
    return before + after


# where the framing puts the eyes (shares of the output), when the plan does not say: the
# engine's default
EYES = (0.52, 0.44)


def _zoomed(c: Crop, drift: Sequence[float], zoom: float) -> Crop:
    """The crop at another zoom.

    drift: how far its centre goes with 1 / zoom, so that the eyes keep their place.
    """
    d = 1 / c.zoom - 1 / zoom
    return Crop(zoom=max(1.0, zoom), x=c.x + drift[0] * d, y=c.y + drift[1] * d)


def _calm(
    shots: list[PlannedShot],
    words: list[CaptionWord],
    how: Smoothness,
    eyes: tuple[float, float],
    window: tuple[float, float],
) -> list[PlannedShot]:
    """A take's planned shots as smooth as `how` says.

    A framing holds the eyes at one place of the screen, so the centre of a crop goes with 1 /
    zoom: a closer or wider one is worked out from the planned one, without looking at the faces
    again.
    """
    widest = min(s.crop.zoom for s in shots)
    out: list[PlannedShot] = []
    for s in shots:
        c, end = s.crop, s.crop_end
        drift = [
            (getattr(end, a) - getattr(c, a)) / (1 / c.zoom - 1 / end.zoom)
            if end and end.zoom > c.zoom
            else (e - 0.5) * b
            for a, e, b in zip("xy", eyes, window)
        ]
        zoom = widest * (c.zoom / widest) ** how.closeups
        far = zoom * (end.zoom / c.zoom) ** how.zooms if end else zoom
        crop, last = _zoomed(c, drift, zoom), out[-1] if out else None
        if (
            last
            and last.end == s.start
            and not last.crop_end
            and abs(crop.zoom / last.crop.zoom - 1) < 0.02
        ):
            crop = last.crop  # no time goes and it comes no closer: no cut to see
        moves = far > zoom * 1.02
        out.append(
            s.model_copy(
                update=dict(
                    crop=crop,
                    crop_end=_zoomed(c, drift, far) if moves else None,
                    zoom_from=s.zoom_from if moves else None,
                )
            )
        )
    for a, b in zip(out, out[1:]):
        gap = b.start - a.end
        if gap <= 1e-3 or not how.pauses:
            continue
        more = min(how.pauses, gap) / 2
        said = (
            max((w.end for w in words if w.start < a.end), default=a.start),
            min((w.start for w in words if w.end > b.start), default=b.end),
        )
        if more < 0:  # never into a word
            a.end = max(a.end + more, min(a.end, said[0] + 0.02))
            b.start = min(b.start - more, max(b.start, said[1] - 0.02))
        else:
            a.end, b.start = round(a.end + more, 3), round(b.start - more, 3)
            if b.start - a.end < 2e-3:  # all of it is back: one clip
                b.start = a.end
    return out


def take_of(
    takes: Sequence[CutScene | SceneTake], e: Played | CutScene
) -> CutScene | SceneTake | None:
    """The take that an edge, or a scene of an older cut, is about: the one it covers most of.

    It covers no less than half of either.
    """

    def shared(t: CutScene | SceneTake) -> float:
        return min(t.shots[-1].end, e.end) - max(t.shots[0].start, e.start)

    t = max((t for t in takes if t.shots), key=shared, default=None)
    return (
        t
        if t and shared(t) >= min(e.end - e.start, t.shots[-1].end - t.shots[0].start) / 2
        else None
    )


def _within(shots: list[PlannedShot], a: float, b: float) -> list[PlannedShot]:
    """A take's shots from a to b: its first and last ones longer, or what is outside gone."""
    shots = _without(_without(shots, -math.inf, a), b, math.inf)
    if not shots:
        return shots
    shots[0] = shots[0].model_copy(update={"start": min(a, shots[0].start), "cut": "start"})
    shots[-1] = shots[-1].model_copy(update={"end": max(b, shots[-1].end)})
    return shots


def _keep(shots: list[PlannedShot], k: Played) -> None:
    """Give a take back what `k` has of its pauses.

    It goes to the shot before the pause, or, from its other end, to the one after it.
    """
    for x, y in zip(shots, shots[1:]):
        a, b = max(k.start, x.end), min(k.end, y.start)
        if b - a < 1e-3:
            continue
        if a > x.end and b == y.start:
            y.start = a
        else:
            x.end = b


def _plain(word: str) -> str:
    """A caption word as it is compared: no capitals, and no punctuation but an apostrophe."""
    return re.sub(r"[^\w']|_", "", word.casefold().replace("\u2019", "'"))


def respelled(words: list[CaptionWord], how: list[Spelled]) -> list[CaptionWord]:
    """Captions with the spellings of your own (Shots.spelled), each in turn.

    Where words in a row read `wrong`, they read `right`, with the punctuation that was around
    them. As many words as before keep their times; more or fewer share the time of all, by their
    length. `heard` says what stood there, as it does where a caption follows the script.
    """
    for s in how:
        wrong, right, out, k = [_plain(w) for w in s.wrong.split()], s.right.split(), [], 0
        n = len(wrong) if right and all(wrong) else 0
        full = [_plain(w) for w in right]
        # "700" to "700 dollars"
        grows = full != wrong and any(full[i : i + n] == wrong for i in range(len(full) - n + 1))
        while n and k < len(words):
            # it reads right already: no more dollars
            if grows and [_plain(w.text) for w in words[k : k + len(full)]] == full:
                out += words[k : k + len(full)]
                k += len(full)
                continue
            old = words[k : k + n]
            if [_plain(w.text) for w in old] != wrong:
                out.append(words[k])
                k += 1
                continue
            new, same, a, b = right.copy(), len(right) == n, old[0].start, old[-1].end
            if new[0][0].isalnum():
                new[0] = re.split(r"\w", old[0].text)[0] + new[0]
            if new[-1][-1].isalnum():
                new[-1] += re.split(r"\w", old[-1].text)[-1]
            ends = list(itertools.accumulate(len(x) for x in new))
            for i, text in enumerate(new):
                was = (
                    old[i].heard or old[i].text
                    if same
                    else " ".join(w.heard or w.text for w in old)
                )
                out.append(
                    CaptionWord(
                        text=text,
                        start=old[i].start
                        if same
                        else round(a + (b - a) * (ends[i] - len(text)) / ends[-1], 2),
                        end=old[i].end if same else round(a + (b - a) * ends[i] / ends[-1], 2),
                        heard=was if _plain(was.replace(" ", "")) != _plain(text) else None,
                    )
                )
            k += n
        words = out if n else words
    return words


def with_own_shots[P: Cut | Scenes](plan: P, shots: Path) -> P:
    """The cut (or every take of the analysis) as it plays with the edit's own shots.

    Those are in `shots`, if there is such a file. It is as smooth as that says, each take from
    where to where it says and with the pauses that it keeps, without the stretches that it cuts
    out, and what is said in them. Then its shots take the place of what is planned for their
    stretch of the recording, and its captions are spelled as it says (respelled). A crop is kept
    inside the recording's frame.
    """
    yours, (w, h), src = read(shots, Shots), plan.output, plan.source
    takes: Sequence[CutScene | SceneTake] = (
        plan.scenes
        if isinstance(plan, Cut)
        else [t for s in plan.scenes for t in s.takes + s.excluded]
    )
    # the window at zoom 1 (see Crop), as shares of the frame
    bw = min(1, src.height * w / h / src.width)
    bh = bw * src.width / src.height * h / w

    def inside(c: Crop) -> None:
        mx, my = bw / c.zoom / 2, bh / c.zoom / 2
        c.x, c.y = min(max(c.x, mx), 1 - mx), min(max(c.y, my), 1 - my)

    if yours.smoothness != Smoothness():
        for t in takes:
            if t.shots:
                t.shots = _calm(
                    t.shots, t.words, yours.smoothness, getattr(plan, "eye_target", EYES), (bw, bh)
                )
                for c in (c for s in t.shots for c in (s.crop, s.crop_end) if c):
                    inside(c)
    # found before any is moved; None: its scene plays another take
    edges = [(e, take_of(takes, e)) for e in yours.edges]
    keeps = [
        (k, t)
        for k in yours.keeps
        for t in takes
        if any(x.end < k.end and k.start < y.start for x, y in zip(t.shots, t.shots[1:]))
    ]

    def said(w: CaptionWord, start: float, end: float) -> bool:
        return start <= (w.start + w.end) / 2 < end

    for e, whose in edges:
        if whose:
            t, a, b = whose, e.start, e.end
            t.shots = _within(t.shots, a, b)
            # it has the others, timed a little otherwise
            new = [w for w in e.words if said(w, a, b) and not said(w, t.start, t.end)]
            t.words = sorted([*(w for w in t.words if said(w, a, b)), *new], key=lambda w: w.start)
    for k, t in keeps:
        _keep(t.shots, k)  # what is heard in a pause is the word beside it, which the take has
    if yours.smoothness != Smoothness() or edges or keeps:
        for t in takes:
            if isinstance(t, SceneTake):
                t.clips = runs(t.shots)
    for i, gone in enumerate(yours.cuts):
        hit = [t for t in takes if any(s.start < gone.end and gone.start < s.end for s in t.shots)]
        if not hit:
            log.warning(
                "shots.json, cuts.%d: nothing plays %.2f-%.2f s of the recording (its scene "
                "plays another take?): nothing to cut out",
                i,
                gone.start,
                gone.end,
            )
        for t in hit:
            t.shots = _without(t.shots, gone.start, gone.end)
            t.words = [w for w in t.words if not said(w, gone.start, gone.end)]
            if isinstance(t, SceneTake):
                t.clips = runs(t.shots)
    if yours.cuts and not any(t.shots for t in takes):
        raise NothingLeftError("shots.json: its cuts leave nothing to play")
    for i, own in enumerate(yours.shots):
        for c in filter(None, (own.crop, own.crop_end)):
            inside(c)
        for t in takes:
            t.shots = _over(t.shots, own)
        # no part of it is on screen
        if not any(s.crop is own.crop for t in takes for s in t.shots):
            log.warning(
                "shots.json, shots.%d: nothing plays %.2f-%.2f s of the recording (its scene "
                "plays another take?): left out",
                i,
                own.start,
                own.end,
            )
    for t in takes if yours.spelled else []:
        t.words = respelled(t.words, yours.spelled)
    return plan
