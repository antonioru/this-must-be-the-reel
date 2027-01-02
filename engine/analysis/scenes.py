"""The two files the page works on, derived from analysis.json.

scenes.json (output/analysis)
    Every scene (a passage of the script, as attempted in the recording) with its usable takes;
    false starts and incomplete attempts are listed apart under `excluded`. Each take carries its
    own cut and framing: clips (long pauses shortened), shots (where the picture cuts and how each
    is framed), its automatic speed and its captions' words (caption_words.py). With them, the
    sound the analysis proposes (voice_sound.py), which the edit starts with.
cut.json (output/edit)
    The take and speed of each scene, with the take's shots and words: what the render plays.
    Automatic until the user saves their own.

Cuts are planned by cuts.py and framed by framing.py, each take on its own, so any take the user
picks plays exactly as planned. Speed: each take's pace is measured in syllables per second of its
clips, and every scene is sped up (1x to 1.2x) towards language.pace(), the reference reels'.

Re-running the analysis rewrites scenes.json and the automatic choices (with the shots as now
planned), but keeps every pick and speed the user saved that still matches a take, and the take
that they cut something out of; if one no longer does, the old cut is kept as a backup. Of
shots.json it takes out the edges whose take is no more, and keeps a backup too.
"""

from __future__ import annotations

import logging
from contextlib import suppress
from pathlib import Path

import numpy as np

from engine import language
from engine.config import FramingSettings
from shared import (
    Analysis,
    Cut,
    CutScene,
    FaceSample,
    Reel,
    Scene,
    Scenes,
    SceneTake,
    Shots,
    Sound,
    TakeGroup,
    load,
    now,
    put,
    read,
    save,
    select,
    take_of,
)

from . import caption_words, cuts, framing
from .match_script import SAID
from .passages import skipped
from .takes import COMPLETE

log = logging.getLogger(__name__)

MAX_SPEED = 1.2  # inclusive: 1.2 is allowed, 1.21 is not


def speed_for(pace: float) -> float:
    """The speed that brings a pace to language.pace(), within 1..MAX_SPEED."""
    return round(min(MAX_SPEED, max(1.0, language.pace() / pace)), 2) if pace else 1.0


def build(
    a: Analysis,
    faces: list[FaceSample],
    env: np.ndarray,
    fs: FramingSettings,
    sound: Sound | None = None,
) -> Scenes:
    """The scenes of an analysis: their takes, scored, with the shots and the captions of each."""
    takes = {t.id: t for t in a.takes}
    words = a.transcript.words
    marks, seen = cuts.marks(a), framing.Faces(faces)
    w, h, thr = a.source.width, a.source.height, a.audio.speech_threshold_db
    scenes = []
    for g in a.groups:
        rows = []
        for c in g.candidates:
            flags = c.flags + [f for f in takes[c.take].flags if f not in c.flags]
            clips, plan = cuts.plan(
                words,
                c.words[0],
                c.words[1],
                env,
                thr,
                marks,
                cuts.LAST_END_S if g is a.groups[-1] else cuts.END_S,
            )
            runtime = sum(b - a for a, b in clips)
            pace = (
                cuts.syllables(" ".join(x.text for x in words[c.words[0] : c.words[1] + 1]))
                / runtime
            )
            speed = speed_for(pace)
            rows.append(
                SceneTake(
                    take=c.take,
                    start=c.start,
                    end=c.end,
                    text=c.text,
                    coverage=c.coverage,
                    fidelity=c.fidelity,
                    score=c.score,
                    rank=c.rank,
                    criteria=c.criteria,
                    pace=round(pace, 2),
                    speed=speed,
                    clips=clips,
                    shots=framing.frame(plan, seen, fs, w, h, speed, flags),
                    words=caption_words.words(a, c.words[0], c.words[1], env),
                    flags=flags,
                )
            )
        flags = g.flags + [r.reason for r in a.review if r.ref in g.sentences]
        usable = [r for r in rows if r.coverage >= COMPLETE]
        if not usable:
            usable = [r for r in rows if takes[r.take].kind != "false_start"] or rows
            flags.append("no complete take: every take misses part of the script")
        keep = {r.take for r in usable}
        excluded = [r for r in rows if r.take not in keep]
        for r in excluded:
            r.reason = (
                "false start"
                if takes[r.take].kind == "false_start"
                else f"incomplete ({r.coverage:.0%} of the scene)"
            )
        scenes.append(
            Scene(
                id=g.id,
                paragraphs=g.paragraphs,
                sentences=g.sentences,
                script_text=g.script_text,
                auto=_pick(a, g, usable),
                takes=usable,
                excluded=excluded,
                flags=flags,
            )
        )
    return Scenes(
        generated_at=now(),
        analysis="analysis.json",
        source=a.source,
        output=framing.OUTPUT,
        eye_target=(fs.eye_x, fs.eye_y),
        pace_target=language.pace(),
        max_speed=MAX_SPEED,
        scenes=scenes,
        sound=sound or Sound(),
    )


def _pick(a: Analysis, g: TakeGroup, usable: list[SceneTake]) -> str:
    """The automatic pick: the best-ranked of the takes that leave out the least.

    What was said goes before a better picture or sound. What a take says twice, as it goes back in
    itself, counts as left out too, but for as much as the best-ranked take says twice. And one
    word is not worth a slip: more words that are in no script ("sorry, let me see") count as one.
    """
    heard = {
        c.take: [
            t.script_token if t.op in SAID else None
            for t in a.alignment
            if c.words[0] <= t.word <= c.words[1]
        ]
        for c in g.candidates
    }
    said = {take: [place for place in its if place is not None] for take, its in heard.items()}
    spoken = set().union(*said.values())
    lost = {take: len(skipped(a.script, spoken, set(its))) for take, its in said.items()}
    twice = {take: len(its) - len(set(its)) for take, its in said.items()}
    slips = {take: its.count(None) for take, its in heard.items()}
    best = min(usable, key=lambda r: r.rank).take

    def cost(take: str) -> int:
        return lost[take] + max(0, twice[take] - twice[best]) + (slips[take] > slips[best])

    return min(usable, key=lambda r: (cost(r.take), r.rank)).take


def _key(x: CutScene | SceneTake) -> tuple[float, ...]:
    # a choice is matched to a take by timing, which survives renumbering
    return round(x.start, 2), round(x.end, 2)


def _beside(path: Path) -> Path:
    """Where a file of the edit is kept before a new analysis changes it."""
    return path.with_name(f"{path.stem}.{now().replace(':', '-')}.json")


def _drop_edges(reel: Reel, yours: Shots, old: Cut, new: Scenes) -> None:
    """Take out the edges whose take is no more: it plays as planned.

    Over a part of that take, an edge would play the sentences beside it as well. Over a longer
    one, it would cut off what was put back in the script.
    """
    there = {_key(t) for s in new.scenes for t in s.takes + s.excluded}
    stay = [e for e in yours.edges if not (c := take_of(old.scenes, e)) or _key(c) in there]
    if gone := len(yours.edges) - len(stay):
        backup = _beside(reel.shots)
        save(backup, yours)
        yours.edges = stay
        save(reel.shots, yours)
        log.warning(
            "%d scene(s) that you made longer or shorter play as planned again, as the take "
            "changed; the old ends are in %s",
            gone,
            backup,
        )


def write(
    a: Analysis,
    faces: list[FaceSample],
    env: np.ndarray,
    fs: FramingSettings,
    reel: Reel,
    sound: Sound | None = None,
) -> Scenes:
    """Write scenes.json, and the edit's cut.json.

    The user's own picks stay in it where they still fit.
    """
    sc = build(a, faces, env, fs, sound)
    save(reel.scenes, sc)
    path = reel.cut
    picks = {s.id: s.auto for s in sc.scenes}
    speeds: dict[str, float] = {}
    if path.exists():
        mine: dict[tuple, CutScene | None]
        firm: list[CutScene] = []  # the scenes whose take stays, whichever is the best now
        yours = Shots()
        with suppress(ValueError):  # what is wrong in it is said where it is applied
            yours = read(reel.shots, Shots)
        try:
            old = load(path, Cut)
        except ValueError:
            mine = {("unreadable",): None}  # nothing can be kept: back it up below
        else:
            firm = [
                c
                for c in old.scenes
                # what you left out of a take would be back with another one
                if c.by == "user" or any(x.start < c.end and c.start < x.end for x in yours.cuts)
            ]
            mine = {_key(c): c for c in old.scenes if c in firm or c.speed_by == "user"}
            _drop_edges(reel, yours, old, sc)
        kept = 0
        for s in sc.scenes:
            ts = s.takes + s.excluded
            t = next((t for t in ts if (c := mine.get(_key(t))) and c in firm), None) or next(
                t for t in ts if t.take == s.auto
            )
            if c := mine.get(_key(t)):
                picks[s.id] = t.take
                if c.speed_by == "user" and not 1.0 <= c.speed <= sc.max_speed:
                    continue  # over today's limit: the automatic speed instead, and a backup below
                kept += 1
                if c.speed_by == "user":
                    speeds[s.id] = c.speed
        if kept < len(mine):
            backup = _beside(path)
            put(path, backup)
            log.warning(
                "%d of your %d saved choices no longer fit (the take changed, or the speed is "
                "over %sx); the old cut is in %s",
                len(mine) - kept,
                len(mine),
                sc.max_speed,
                backup,
            )
        elif kept:
            log.info("kept your %d saved choice(s)", kept)
    save(path, select(sc, picks, speeds))
    log.info(
        "%d scenes written to %s and %s (pace target %.1f syllables/s)",
        len(sc.scenes),
        reel.scenes,
        path,
        sc.pace_target,
    )
    return sc
