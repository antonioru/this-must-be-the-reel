"""The boundaries of a recording: every place where something ends or begins, and why we think so.

Every decision records its evidence. A boundary's confidence is the probability-like strength of
the evidence for the decision that was taken; anything under Settings.review_below is flagged
instead of being silently trusted.
"""

from __future__ import annotations

import math

import numpy as np

from engine.config import Settings
from engine.script import BREAK_PHRASE, BREAK_SENTENCE
from shared import Boundary, Take

from .attempts import RETAKE_MIN_BACK, Transition, transition
from .recording import Recording

BREAKS = ("none", "phrase", "sentence", "paragraph")


def find_boundaries(
    recording: Recording,
    takes: list[Take],
    passages: dict[str, tuple[int, int]],
    attempts: list[list[int]],
    joins: list[Transition],
    gap_s: float,
    settings: Settings,
) -> list[Boundary]:
    """Find all of them, in the order of the recording.

    attempts: the tokens of each take. joins: the transitions inside takes. gap_s: how long a
    silence separates takes.
    """
    found = [
        *_between_takes(recording, takes, passages, attempts, gap_s, settings.review_below),
        *_inside_takes(recording, joins, gap_s, settings.review_below),
        *_pauses(recording, takes, settings.min_pause_s),
        *_between_sentences(recording, takes),
        *_camera_cuts(recording),
    ]
    return sorted(found, key=lambda b: (b.start, b.kind))


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def _evidence(
    between: Transition, gap_s: float, face_shift: float = 0.0, cut: bool = False
) -> float:
    """Strength of the evidence that a new take starts here (0..1)."""
    long = gap_s if between.opens >= BREAK_PHRASE else 2 * gap_s
    p_pause = _sigmoid((between.pause_s - long) / (0.15 * long))
    p_restart = 0.0
    if between.jump < 0:
        far = -between.jump >= RETAKE_MIN_BACK
        p_restart = 0.6 if far and between.opens >= BREAK_SENTENCE else 0.4 if far else 0.15
    p_remark = 0.5 if between.remark else 0.0
    # a camera cut: recording paused
    p_picture = 0.8 if cut else 0.25 * max(0.0, min(1.0, (face_shift - 0.03) / 0.1))
    return 1 - (1 - p_pause) * (1 - p_restart) * (1 - p_remark) * (1 - p_picture)


def _face_shift(recording: Recording, before: Take, after: Take) -> float:
    """How far the face moved between two takes, in shares of the frame; 0 when nobody can tell."""
    last, first = recording.face_near(before.end), recording.face_near(after.start)
    if not (last and first and last.found and first.found):
        return 0.0
    return float(np.hypot(first.cx - last.cx, first.cy - last.cy))


def _between_takes(
    recording: Recording,
    takes: list[Take],
    passages: dict[str, tuple[int, int]],
    attempts: list[list[int]],
    gap_s: float,
    review_below: float,
) -> list[Boundary]:
    """Where one take ends and the next one starts."""
    out: list[Boundary] = []
    for i, (before, after) in enumerate(zip(takes, takes[1:])):
        reached = before.script_tokens[1]
        between = transition(recording, attempts[i], attempts[i + 1], reached)
        if set(before.groups) & set(after.groups):
            subtype = "retake"
        elif between.jump < 0:
            subtype = "earlier_passage"
        elif between.jump > 0 and passages[after.groups[0]][0] > reached + 1:
            subtype = "skip_ahead"
        else:
            subtype = "next_passage"
        shift = _face_shift(recording, before, after)
        cut = bool(recording.camera_cuts(before.asr_end, after.asr_start))
        confidence = _evidence(between, gap_s, shift, cut)
        silence = recording.silence(before.asr_end, after.asr_start)
        extra = " ".join(recording.tokens[k].token for k in between.extra)
        end = max(before.end, after.start)
        out.append(
            Boundary(
                kind="take",
                subtype=subtype,
                start=before.end,
                end=end,
                frame=recording.source.frame_at((before.end + end) / 2),
                confidence=round(confidence, 3),
                before=before.id,
                after=after.id,
                needs_review=confidence < review_below,
                evidence={
                    "pause_s": round(between.pause_s, 2),
                    "gap_s": round(after.asr_start - before.asr_end, 2),
                    "silence_s": round(silence, 2),
                    "script_jump": between.jump,
                    "break_at_restart": BREAKS[between.opens],
                    "offscript_between": extra or None,
                    "camera_cut": cut,
                    "face_shift": round(shift, 3),
                    "gap_motion": round(recording.motion(before.end, after.start) or 0.0, 2),
                    "take_gap_s": gap_s,
                },
            )
        )
    return out


def _inside_takes(
    recording: Recording, joins: list[Transition], gap_s: float, review_below: float
) -> list[Boundary]:
    """In-take joins that were *not* made into take boundaries (repairs, long pauses)."""
    out: list[Boundary] = []
    for join in joins:
        start = recording.last_word(join.before).end
        end = max(start, recording.first_word(join.after).start)
        confidence = 1 - _evidence(join, gap_s)
        out.append(
            Boundary(
                kind="speech",
                subtype="repair" if join.jump < 0 else "continuation",
                start=start,
                end=end,
                frame=recording.source.frame_at((start + end) / 2),
                confidence=round(confidence, 3),
                before=recording.tokens[join.before].take,
                after=recording.tokens[join.after].take,
                needs_review=confidence < review_below,
                evidence={
                    "pause_s": round(join.pause_s, 2),
                    "script_jump": join.jump,
                    "offscript_words": len(join.extra),
                    "note": "kept inside one take",
                },
            )
        )
    return out


def _pauses(recording: Recording, takes: list[Take], min_pause_s: float) -> list[Boundary]:
    """Where nobody speaks for a while."""
    take_of = {i: t.id for t in takes for i in range(t.words[0], t.words[1] + 1)}
    out: list[Boundary] = []
    for before, after in zip(recording.words, recording.words[1:]):
        start, end = before.end, after.start
        if end - start < min_pause_s:
            continue
        silence = recording.silence(start, end)
        one, other = take_of.get(before.i), take_of.get(after.i)
        out.append(
            Boundary(
                kind="speech",
                subtype="pause",
                start=start,
                end=end,
                frame=recording.source.frame_at((start + end) / 2),
                confidence=1.0 if silence >= 0.5 * min_pause_s else 0.7,
                before=one,
                after=other,
                evidence={
                    "silence_s": round(silence, 2),
                    "inside_take": one if one == other else None,
                },
            )
        )
    return out


def _between_sentences(recording: Recording, takes: list[Take]) -> list[Boundary]:
    """Script boundaries realised inside takes."""
    words = recording.words
    paragraph = {s.id: s.paragraph for s in recording.script.sentences}
    out: list[Boundary] = []
    for take in takes:
        for before, after in zip(take.segments, take.segments[1:]):
            start, end = words[before.words[1]].end, words[after.words[0]].start
            same = paragraph[before.sentence] == paragraph[after.sentence]
            out.append(
                Boundary(
                    kind="script",
                    subtype="sentence" if same else "paragraph",
                    start=start,
                    end=max(start, end),
                    frame=recording.source.frame_at((start + end) / 2),
                    confidence=round(min(before.coverage, after.coverage), 3),
                    before=before.sentence,
                    after=after.sentence,
                    evidence={"take": take.id},
                )
            )
    return out


def _camera_cuts(recording: Recording) -> list[Boundary]:
    """Physical shot boundaries."""
    return [
        Boundary(
            kind="shot",
            subtype="cut",
            start=shot.start,
            end=shot.start,
            frame=shot.start_frame,
            confidence=1.0,
            before=None,
            after=shot.id,
            evidence={"detector": recording.visual.shot_detector},
        )
        for shot in recording.visual.shots[1:]
    ]
