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
planned), but what the user chose for a scene holds: a pick, a speed, and the take that they
changed in shots.json. If one no longer does, the old cut is kept as a backup. Of shots.json it
takes out the edges that no longer fit, and keeps a backup too.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Sequence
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
    Played,
    Reel,
    Scene,
    Scenes,
    SceneTake,
    Shots,
    Sound,
    Stretch,
    TakeGroup,
    load,
    now,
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
    # the same take, whatever its number is now
    return round(x.start, 2), round(x.end, 2)


def _over(changes: Sequence[Stretch], c: CutScene) -> bool:
    """Whether the user changed something in this scene."""
    return any(x.start < c.end and c.start < x.end for x in changes)


def _keep(path: Path) -> Path:
    """Copy a file of the edit beside it, before a new analysis changes it.

    It stays where it is: when the new one cannot be written, the next analysis finds it.
    """
    backup = path.with_name(f"{path.stem}.{now().replace(':', '-')}.json")
    shutil.copyfile(path, backup)
    return backup


def _held(sc: Scenes, old: list[CutScene], yours: Shots) -> tuple[Cut, int]:
    """The new cut with what the user chose in the last one, and how many choices no longer fit.

    A choice is about the take that has most of its time, or a part of it: another sentence put
    back in the script makes the take longer, or divides it. But a take that says all of a scene
    goes before one that says a part, also where the user did not touch it: a choice for a scene
    that left the script would land on another one, as its take says some words of that too.
    """
    changes = [*yours.cuts, *yours.edges, *yours.keeps, *yours.shots]
    mine = [c for c in old if "user" in (c.by, c.speed_by) or _over(changes, c)]
    others = [c for c in old if c not in mine]
    # with another take, what you cut out would be back: it stays as if you had picked it
    firm = [c for c in mine if c.by == "user" or _over(yours.cuts, c)]
    picks = {s.id: s.auto for s in sc.scenes}
    speeds: dict[str, float] = {}
    kept = set()
    for scene in sc.scenes:
        fits = [(c, t) for c in mine if (t := take_of(scene.takes, c))]
        if not fits and not any(take_of(scene.takes, c) for c in others):
            fits = [(c, t) for c in firm if (t := take_of(scene.excluded, c))]
        if not fits:
            continue
        choice, take = fits[0]
        picks[scene.id] = take.take
        if choice.speed_by == "user":
            if not 1.0 <= choice.speed <= sc.max_speed:
                continue  # over today's limit: the automatic speed
            speeds[scene.id] = choice.speed
        kept.add(choice.scene)
    return select(sc, picks, speeds), len(mine) - len(kept)


def _fitting(edges: list[Played], old: list[CutScene], new: Cut) -> list[Played]:
    """The edges without those that reach into a take that did not play before.

    Over a part of the take that the user made longer or shorter, an edge would play the sentences
    beside it as well. Over a longer one, it would cut off what was put back in the script. And
    over another scene, the sentence that the user made theirs longer for would play twice.
    """
    was = {_key(c) for c in old}
    others = [c for c in new.scenes if _key(c) not in was]
    fit = []
    for edge in edges:
        its = take_of(old, edge)
        other = next((c for c in others if _over([edge], c)), None)
        if its and other:
            log.warning(
                "scene %s of the last cut plays as planned again, not %.2f-%.2f s of the "
                "recording: scene %s plays another take there now",
                its.scene,
                edge.start,
                edge.end,
                other.scene,
            )
        else:
            fit.append(edge)
    return fit


def write(
    a: Analysis,
    faces: list[FaceSample],
    env: np.ndarray,
    fs: FramingSettings,
    reel: Reel,
    sound: Sound | None = None,
) -> Scenes:
    """Write scenes.json, and the edit's cut.json: what the user chose holds where it fits."""
    sc = build(a, faces, env, fs, sound)
    save(reel.scenes, sc)
    old: list[CutScene] = []
    yours = Shots()
    unreadable = 0
    if reel.cut.exists():
        with suppress(ValueError):  # what is wrong in it is said where it is applied
            yours = read(reel.shots, Shots)
        try:
            old = load(reel.cut, Cut).scenes
        except ValueError:
            unreadable = 1  # nothing can be kept
    cut, lost = _held(sc, old, yours)
    edges = _fitting(yours.edges, old, cut)
    # the cut goes last, as it says what the choices are about: whatever stops this before, the
    # next analysis finds all of them
    if lost + unreadable:
        backup = _keep(reel.cut)
        log.warning(
            "%d of your saved choices no longer fit (the take is no more, or the speed is over "
            "%sx); the old cut is in %s",
            lost + unreadable,
            sc.max_speed,
            backup,
        )
    if edges != yours.edges:
        backup = _keep(reel.shots)
        log.warning("shots.json as it was is in %s", backup)
        yours.edges = edges
        save(reel.shots, yours)
    save(reel.cut, cut)
    log.info(
        "%d scenes written to %s and %s (pace target %.1f syllables/s)",
        len(sc.scenes),
        reel.scenes,
        reel.cut,
        sc.pace_target,
    )
    return sc
