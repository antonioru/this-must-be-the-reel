"""How each shot is framed: one static crop at one of the reference reels' framing levels.

The references are cut from one static camera by digital crops: the face is 29-35% of the frame
width in a medium shot, 35-46% close (the most used level, 48-73% of the time), 46-55% tight and
55-68% in an ECU; the eye line sits at 43-45% of the height (ECU ~41%) with the presenter right of
centre (eyes at 52-65% of the width), not re-centred from shot to shot. A crop never moves inside a
shot, except in 0-3 digital zooms per reel, centred on the face and ending on a hard cut. About a
third of the cuts punch in (face x1.15 or more), a third punch out and a third keep the framing.

So here:
- a shot gets one crop, from the median of its own face samples: the zoom that gives the face its
  level's width and the place that puts the eyes on the eye target, as near as the frame allows.
  Nothing follows the presenter inside a shot, so no nod or detector jitter can move the picture
  (the face box's width and height move together, so its width tracks distance, not head turns);
- a scene opens medium and ends close (or on a beat), so a cut from one take to another changes the
  framing, which hides the jump in pose; in between, medium and close are chosen so that cut types
  come near thirds and close holds about CLOSE_SHARE of the time. A split (no time removed) always
  changes the framing; a shortened pause may keep it. Where the splits leave no such choice
  (three shots joined by splits must go medium, close, medium), the shortest pair of split shots is
  merged;
- a framing is held: medium and close are also chosen so that neither stays for less than HOLD_S
  before the next change, where the cuts allow it. A shorter one reads as a zoom in and out at once
  (cuts.py holds a beat as long);
- a cut that keeps the level keeps the crop as well unless, under it, the eyes would land more than
  HOLD_X / HOLD_Y from where they were or the face change size by more than HOLD_W: small moves
  never re-frame;
- a scene's last shot, when close and at least ZOOM_MIN_S long, pushes in by ZOOM over its last
  ZOOM_S on an ease-in curve (averaging ~0.6% a frame, as fast as the references' linear zoom),
  centred on the eyes, and ends on the cut to the next scene.
"""

from __future__ import annotations

import itertools

import numpy as np

from engine.config import FramingSettings
from shared import Crop, FaceSample, PlannedShot

from .cuts import HOLD_S, UnframedShot

OUTPUT = (720, 1280)  # the references' canvas
FACE = {"medium": 0.33, "close": 0.41, "tight": 0.50, "ecu": 0.60}  # face width / frame width
RANK = {"medium": 0, "close": 1, "tight": 2, "ecu": 3}
ECU_EYE_Y = 0.41
CLOSE_SHARE = 0.62  # of the time outside beats
HOLD_X, HOLD_Y, HOLD_W = 0.04, 0.03, 0.10
ZOOM_MIN_S = 3.0
ZOOM, ZOOM_S = 1.27, 1.6  # close (41%) to the top of tight (52%), in the edit's seconds
MAX_FREE = 14  # shots chosen by exhaustive search; longer takes alternate


class Faces:
    """Eye midpoint and face width of every face sample that found a face."""

    def __init__(self, faces: list[FaceSample]) -> None:
        found = [f for f in faces if f.found]
        self.t = np.array([f.t for f in found])
        self.v = np.array([(f.ex, f.ey, f.w) for f in found]).reshape(-1, 3)

    def at(self, a: float, b: float) -> np.ndarray | None:
        """Median (eye x, eye y, face width) over [a, b], or of the two samples nearest to it."""
        if not len(self.t):
            return None
        m = np.flatnonzero((self.t >= a) & (self.t <= b))
        if not len(m):
            m = np.argsort(np.abs(self.t - (a + b) / 2))[:2]
        return np.median(self.v[m], axis=0)


def levels(shots: list[UnframedShot]) -> list[str] | None:
    """Medium or close for each shot that is not a beat (beats are ecu or tight).

    None if the splits leave no way to open medium and end close.
    """
    free = [i for i, c in enumerate(shots) if not c.beat]
    dur = np.array([c.end - c.start for c in shots])
    free_t = max(1e-6, float(dur[free].sum()))

    def ok(lv: list[str]) -> bool:
        if len(lv) > 1 and (lv[0] == "close" or lv[-1] == "medium"):  # opens medium, ends close
            return False
        return not any(c.kind == "split" and lv[i] == lv[i - 1] for i, c in enumerate(shots) if i)

    def cost(lv: list[str]) -> float:
        types = [int(np.sign(RANK[b] - RANK[a])) for a, b in zip(lv, lv[1:])]
        if lv[0] == "medium":
            types.insert(0, -1)  # the cut into the scene, from the previous scene's close end
        close = float(dur[[i for i in free if lv[i] == "close"]].sum()) / free_t
        n = max(1, len(types))
        held = [
            float(dur[list(g)].sum())
            for _, g in itertools.groupby(range(len(lv)), key=lv.__getitem__)
        ]
        # outweighs the rest: either keep a framing or don't cut to it
        short = sum(t < HOLD_S for t in held) if len(held) > 1 else 0
        return (
            10 * short
            + abs(close - CLOSE_SHARE)
            + sum(abs(types.count(k) / n - 1 / 3) for k in (-1, 0, 1)) / 2
        )

    base = [c.beat for c in shots]
    if len(free) > MAX_FREE:  # ponytail: alternate; search in windows if takes ever get this long
        lv = list(base)
        for n, i in enumerate(free):
            lv[i] = "medium" if n % 2 == 0 else "close"
        if lv[-1] == "medium":
            lv[-1] = "close"
        return lv
    best: tuple[float, list[str]] | None = None
    for combo in itertools.product(("medium", "close"), repeat=len(free)):
        lv = list(base)
        for i, level in zip(free, combo):
            lv[i] = level
        if ok(lv) and (best is None or cost(lv) < best[0]):
            best = (cost(lv), lv)
    return best[1] if best else None


def base_window(src_w: int, src_h: int) -> tuple[float, float]:
    """The largest window of the output's aspect: its width and height.

    Both are fractions of the source.
    """
    bw = min(1.0, src_h * OUTPUT[0] / OUTPUT[1] / src_w)
    return bw, bw * src_w / src_h * OUTPUT[1] / OUTPUT[0]


def crop(
    face: np.ndarray,
    level: str,
    fs: FramingSettings,
    src_w: int,
    src_h: int,
    eyes: tuple[float, float] | None = None,
    zoom: float | None = None,
) -> Crop:
    """The crop that gives the face its level's width (or `zoom`), with the eyes on the target.

    Or at `eyes`, shares of the output. As near as the frame allows.
    """
    ex, ey, fw = face
    bw, bh = base_window(src_w, src_h)
    z = float(np.clip(zoom or FACE[level] * bw / max(fw, 1e-3), 1.0, fs.max_zoom))
    tx, ty = eyes or (fs.eye_x, ECU_EYE_Y if level == "ecu" else fs.eye_y)
    cw, ch = bw / z, bh / z
    x0, y0 = float(np.clip(ex - tx * cw, 0, 1 - cw)), float(np.clip(ey - ty * ch, 0, 1 - ch))
    return Crop(zoom=round(z, 4), x=round(x0 + cw / 2, 4), y=round(y0 + ch / 2, 4))


def lands(face: np.ndarray, c: Crop, src_w: int, src_h: int) -> tuple[float, float, float]:
    """Where the eyes land under a crop (shares of the output) and the face's width on screen."""
    ex, ey, fw = face
    bw, bh = base_window(src_w, src_h)
    cw, ch = bw / c.zoom, bh / c.zoom
    return (ex - c.x + cw / 2) / cw, (ey - c.y + ch / 2) / ch, fw / cw


def frame(
    shots: list[UnframedShot],
    faces: Faces,
    fs: FramingSettings,
    src_w: int,
    src_h: int,
    speed: float,
    flags: list[str],
) -> list[PlannedShot]:
    """The framing of each shot of a take, at the speed that the take plays."""
    shots = list(shots)
    while (lv := levels(shots)) is None:
        pairs = [
            i
            for i, c in enumerate(shots)
            if i and c.kind == "split" and not c.beat and not shots[i - 1].beat
        ]
        if not pairs:  # ponytail: never seen; open close rather than fail
            lv = ["close" if not c.beat else c.beat for c in shots]
            break
        i = min(pairs, key=lambda i: shots[i].end - shots[i - 1].start)
        a, b = shots[i - 1], shots[i]
        shots[i - 1 : i + 1] = [UnframedShot(a.start, b.end, a.kind, a.beat, a.note)]
    whole = faces.at(shots[0].start, shots[-1].end)
    if whole is None:
        whole = np.array([0.5, 0.45, FACE["medium"]])
        flags.append("no face found: framed as if centred")
    out: list[PlannedShot] = []
    prev = whole
    for i, (c, level) in enumerate(zip(shots, lv)):
        f = faces.at(c.start, c.end)
        f = whole if f is None else f
        cr = crop(f, level, fs, src_w, src_h)
        # same level: keep the crop if it still fits
        if i and level == lv[i - 1] and out[-1].crop_end is None:
            x, y, w = lands(f, out[-1].crop, src_w, src_h)
            px, py, _ = lands(prev, out[-1].crop, src_w, src_h)
            if (
                abs(x - px) <= HOLD_X
                and abs(y - py) <= HOLD_Y
                and abs(w / FACE[level] - 1) <= HOLD_W
            ):
                cr = out[-1].crop
        out.append(
            PlannedShot(start=c.start, end=c.end, cut=c.kind, level=level, crop=cr, note=c.note)
        )
        prev = f
    last = out[-1]
    if len(out) > 1 and last.level == "close" and (last.end - last.start) / speed >= ZOOM_MIN_S:
        # the eyes stay put while the crop closes in
        x, y, _ = lands(prev, last.crop, src_w, src_h)
        end = crop(prev, "tight", fs, src_w, src_h, eyes=(x, y), zoom=last.crop.zoom * ZOOM)
        if end.zoom > last.crop.zoom * 1.1:
            last.crop_end, last.zoom_from = end, round(last.end - ZOOM_S * speed, 3)
            last.note = (last.note + "; " if last.note else "") + "push-in, ends on the cut"
    return out
