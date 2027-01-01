"""Takes: each attempt at the script with its measurements, and what a person should look at.

`build` is the whole way from the alignment: the attempts (attempts.py), the passages that they
repeat (passages.py), and the boundaries between all of these (boundaries.py).
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass

import numpy as np

from engine.config import Settings
from engine.language import filler
from shared import (
    AlignedToken,
    AudioAnalysis,
    Boundary,
    OffScript,
    ReviewItem,
    Script,
    Source,
    SpeechSegment,
    Take,
    TakeGroup,
    TakeMetrics,
    TakeSegment,
    VisualAnalysis,
    Word,
)

from . import loudness
from .attempts import Transition, find_attempts, learn_gap
from .boundaries import find_boundaries
from .match_script import SAID
from .passages import compare, find_passages
from .recording import Recording

log = logging.getLogger(__name__)

# ponytail: tuned on two recordings of one presenter, as the constants of attempts.py
CONTINUOUS_S = 0.3  # word gaps below this are not pauses
# The share of the script's words that must be said in takes: under it, the script is not this
# recording's. On the two recordings measured, their own scripts were said 99.7 % and 100 %; eight
# other texts (another reel's script, plain English prose) 3-34 %, in pieces of a few words that
# only chance put there.
# ponytail: one share for every case, so a recording of under half of its script is stopped too
# (cut the script down to what was recorded); make it a setting if that comes up.
MIN_SCRIPT_SAID = 0.5
COMPLETE = 0.85  # the share of a passage that is said in an attempt that counts as a whole one


@dataclass
class Detection:
    """What the take detector found."""

    take_gap_s: float
    take_gap_source: str
    alignment: list[AlignedToken]
    takes: list[Take]
    groups: list[TakeGroup]
    boundaries: list[Boundary]
    speech_segments: list[SpeechSegment]
    off_script: list[OffScript]
    review: list[ReviewItem]


def build(
    script: Script,
    words: list[Word],
    alignment: list[AlignedToken],
    env: np.ndarray,
    audio: AudioAnalysis,
    source: Source,
    visual: VisualAnalysis,
    settings: Settings,
) -> Detection:
    """Find the takes, their passages and their boundaries in what was heard."""
    recording = Recording(script, words, alignment, env, audio, source, visual)
    gap_s, gap_source = learn_gap(words, settings)
    log.info("take gap %.2fs (%s)", gap_s, gap_source)
    attempts, joins = find_attempts(recording, gap_s)
    attempts.sort(key=lambda attempt: attempt[0])
    said = len(set().union(*(recording.places(attempt) for attempt in attempts)))
    n = len(script.tokens)
    # before anything is made of it: passages nobody said stop scenes.py
    if said < MIN_SCRIPT_SAID * n:
        raise ValueError(
            f"{script.path} is not this recording's script, or less than half of it was recorded: "
            f"only {said} of its {n} words ({said / n:.0%}) were found in the recording"
        )
    passages, members = find_passages(recording, attempts)
    takes = _takes(recording, attempts, joins, passages, members)
    groups = [
        compare(recording, name, passage, [(takes[i], attempts[i]) for i in members[name]])
        for name, passage in passages.items()
    ]
    boundaries = find_boundaries(recording, takes, passages, attempts, joins, gap_s, settings)
    return Detection(
        take_gap_s=gap_s,
        take_gap_source=gap_source,
        alignment=recording.tokens,
        takes=takes,
        groups=groups,
        boundaries=boundaries,
        speech_segments=_speech_segments(words, settings.min_pause_s),
        off_script=_off_script(recording),
        review=_review(recording, takes, groups, boundaries),
    )


# ---- the takes ----


def _takes(
    recording: Recording,
    attempts: list[list[int]],
    joins: list[Transition],
    passages: dict[str, tuple[int, int]],
    members: dict[str, list[int]],
) -> list[Take]:
    """Make a take of each attempt, and mark its words as its own in the alignment."""
    spans = [(recording.tokens[a[0]].word, recording.last_index(a[-1])) for a in attempts]
    names = [f"T{i + 1:02d}" for i in range(len(attempts))]
    for name, (first, last) in zip(names, spans):  # words inside a take's span included
        for k, token in enumerate(recording.tokens):
            if first <= token.word <= last:
                recording.tokens[k] = token.model_copy(update={"take": name})
    repairs = Counter(recording.tokens[join.before].take for join in joins if join.jump < 0)
    takes = []
    for i, name in enumerate(names):
        its = {g: passages[g] for g, those in members.items() if i in those}
        takes.append(_take(recording, name, attempts[i], spans[i], its, repairs[name]))
    for take, following in zip(takes, [*takes[1:], None]):
        _judge(recording, take, [passages[g] for g in take.groups], following)
    return takes


def _take(
    recording: Recording,
    name: str,
    attempt: list[int],
    words: tuple[int, int],
    passages: dict[str, tuple[int, int]],
    repairs: int,
) -> Take:
    """Make the take of an attempt. passages: those that it says something of."""
    first, last = words
    start, end = _refined(recording, first, last)
    said = [k for k in attempt if recording.said(k)]
    places = recording.places(said)
    wanted = {place for a, b in passages.values() for place in range(a, b + 1)}
    segments: list[TakeSegment] = []
    for s in recording.script.sentences:
        tokens = [k for k in said if s.tokens[0] <= recording.place(k) <= s.tokens[1]]
        if tokens:
            share = len(recording.places(tokens)) / (s.tokens[1] - s.tokens[0] + 1)
            segments.append(
                TakeSegment(
                    sentence=s.id,
                    start=recording.first_word(tokens[0]).start,
                    end=recording.last_word(tokens[-1]).end,
                    words=(recording.tokens[tokens[0]].word, recording.last_index(tokens[-1])),
                    coverage=round(share, 3),
                )
            )
    return Take(
        id=name,
        kind="partial",
        start=start,
        end=end,
        asr_start=recording.words[first].start,
        asr_end=recording.words[last].end,
        start_frame=recording.source.frame_at(start),
        end_frame=recording.source.frame_at(end),
        words=words,
        script_tokens=(min(places), max(places)),
        groups=list(passages),
        paragraphs=sorted(
            {recording.sentence[place].paragraph for place in places}, key=lambda p: int(p[1:])
        ),
        segments=segments,
        text=recording.text(first, last),
        metrics=_measured(recording, words, start, end, places, wanted, repairs),
    )


def _refined(recording: Recording, first: int, last: int) -> tuple[float, float]:
    """Where the sound of these words really starts and ends."""
    start, end = loudness.refine_edges(
        recording.env,
        recording.words[first].start,
        recording.words[last].end,
        recording.audio.speech_threshold_db,
    )
    if first > 0:
        start = max(start, recording.words[first - 1].end)
    if last + 1 < len(recording.words):
        end = min(end, recording.words[last + 1].start)
    return round(start, 3), round(end, 3)


def _measured(
    recording: Recording,
    words: tuple[int, int],
    start: float,
    end: float,
    places: set[int],
    wanted: set[int],
    repairs: int,
) -> TakeMetrics:
    """Measure a take. places: the script's words that it says. wanted: those of its passages."""
    first, last = words
    heard = recording.words[first : last + 1]
    tokens = [t for t in recording.tokens if first <= t.word <= last]
    ops = [t.op for t in tokens]
    deleted = max(places) - min(places) + 1 - len(places)
    matched, near, sub = ops.count("match"), ops.count("near"), ops.count("sub")
    inserted = ops.count("ins")
    pauses = [max(0.0, b.start - a.end) for a, b in zip(heard, heard[1:])]
    speaking = max(0.1, (end - start) - sum(p for p in pauses if p >= CONTINUOUS_S))
    level, snr = loudness.level_metrics(
        recording.env,
        start,
        end,
        recording.audio.speech_threshold_db,
        recording.audio.noise_floor_db,
    )
    metrics = TakeMetrics(
        duration_s=round(end - start, 3),
        words=len(heard),
        words_per_s=round(len(heard) / speaking, 2),
        coverage=round(len(places & wanted) / max(1, len(wanted)), 3),
        fidelity=round((matched + near) / max(1, matched + near + sub + inserted + deleted), 3),
        matched=matched,
        near=near,
        substituted=sub,
        inserted=inserted,
        deleted=deleted,
        fillers=sum(filler(t.token) for t in tokens),
        asr_conf_mean=round(float(np.mean([w.conf for w in heard])), 3),
        asr_conf_min=round(min(w.conf for w in heard), 3),
        longest_pause_s=round(max(pauses, default=0.0), 2),
        # each run of off-script words is one
        interruptions=sum(a != "off" and b == "off" for a, b in zip(["", *ops], ops)),
        repairs=repairs,
        level_db=level,
        snr_db=snr,
    )
    if faces := recording.faces(start, end):
        found = [f for f in faces if f.found]
        metrics.face_found = round(len(found) / len(faces), 3)
        if found:
            xs, ys = [f.cx for f in found], [f.cy for f in found]
            metrics.face_cx = round(float(np.mean(xs)), 3)
            metrics.face_cy = round(float(np.mean(ys)), 3)
            metrics.face_size = round(float(np.mean([f.h for f in found])), 3)
            metrics.face_shift = round(float(np.hypot(np.std(xs), np.std(ys))), 4)
            metrics.face_yaw = round(float(np.mean([abs(f.yaw) for f in found])), 3)
            metrics.sharpness = round(float(np.mean([f.sharpness for f in found])), 1)
    if (motion := recording.motion(start, end)) is not None:
        metrics.motion = round(motion, 3)
    return metrics


def _judge(
    recording: Recording, take: Take, passages: list[tuple[int, int]], following: Take | None
) -> None:
    """Say of which kind a take is (relative to its passages), and flag what is odd about it."""
    first, last = min(a for a, _ in passages), max(b for _, b in passages)
    start, reached = take.script_tokens
    metrics = take.metrics
    if metrics.coverage >= COMPLETE and start <= first + 2 and reached >= last - 2:
        take.kind = "complete"
    elif metrics.coverage < 0.5 and following and set(following.groups) & set(take.groups):
        take.kind = "false_start"
    if take.kind != "complete":
        missing = last - reached
        take.flags.append(
            f"stops {missing} word(s) before the passage end"
            if missing > 2
            else f"coverage {metrics.coverage:.0%}"
        )
    if metrics.repairs:
        take.flags.append(f"{metrics.repairs} in-take repair(s)")
    if metrics.interruptions:
        take.flags.append(f"{metrics.interruptions} off-script interjection(s)")
    for at in recording.camera_cuts(take.start, take.end):
        take.flags.append(f"camera cut inside the take at {at:.2f}s")
    if metrics.longest_pause_s >= 1.0:
        take.flags.append(f"pause {metrics.longest_pause_s:.1f}s")


# ---- the rest of what was heard ----


def _speech_segments(words: list[Word], min_pause_s: float) -> list[SpeechSegment]:
    """What was said in one breath each, up to the next long pause."""
    segments: list[list[Word]] = []
    for w in words:
        if segments and w.start - segments[-1][-1].end < min_pause_s:
            segments[-1].append(w)
        else:
            segments.append([w])
    return [
        SpeechSegment(
            id=f"U{n + 1:03d}",
            start=s[0].start,
            end=s[-1].end,
            words=(s[0].i, s[-1].i),
            text=" ".join(w.text for w in s),
        )
        for n, s in enumerate(segments)
    ]


def _off_script(recording: Recording) -> list[OffScript]:
    """What was said that is not in the script, in pieces of one breath."""
    pieces: list[list[AlignedToken]] = []
    for token in recording.tokens:
        if token.op != "off":
            continue
        before = pieces[-1][-1].word if pieces else None
        if before is not None and (
            before == token.word
            or (
                token.word == before + 1
                and recording.words[token.word].start - recording.words[before].end < 1.0
            )
        ):
            pieces[-1].append(token)
        else:
            pieces.append([token])
    out = []
    for piece in pieces:
        first, last = piece[0].word, piece[-1].word
        heard = recording.words[first : last + 1]
        out.append(
            OffScript(
                start=heard[0].start,
                end=heard[-1].end,
                words=(first, last),
                text=recording.text(first, last),
                conf=round(float(np.mean([w.conf for w in heard])), 3),
                inside=piece[0].take,
            )
        )
    return out


def _review(
    recording: Recording, takes: list[Take], groups: list[TakeGroup], boundaries: list[Boundary]
) -> list[ReviewItem]:
    """What a person should look at."""
    items = [
        ReviewItem(
            ref=f"{b.kind}:{b.subtype}:{b.before}->{b.after}",
            time=b.start,
            reason=f"low-confidence {b.kind} boundary decision ({b.confidence:.2f})",
        )
        for b in boundaries
        if b.needs_review
    ]
    items += [
        ReviewItem(
            ref=g.id,
            time=g.candidates[0].start if g.candidates else 0.0,
            reason=f"no complete take of passage {g.id} ({', '.join(g.sentences)})",
        )
        for g in groups
        if not any(c.coverage >= COMPLETE for c in g.candidates)
    ]
    said = {t.script_token for t in recording.tokens if t.op in SAID and t.take is not None}
    missing = [place for place in range(len(recording.script.tokens)) if place not in said]
    for place in missing:
        if place - 1 in missing:
            continue
        last = place
        while last + 1 in missing:
            last += 1
        sentence = recording.sentence[place].id
        items.append(
            ReviewItem(
                ref=sentence,
                time=0.0,
                reason=f"never said in any take: '{recording.written(place, last)}' ({sentence})",
            )
        )
    for t in takes:
        items += [
            ReviewItem(ref=t.id, time=t.start, reason=f"{t.id}: {f}")
            for f in t.flags
            if "camera cut" in f
        ]
    for g in groups:
        items += [
            ReviewItem(ref=g.id, time=g.candidates[0].start, reason=f"{g.id}: {f}")
            for f in g.flags
            if f.startswith("every complete take")
        ]
        items += [
            ReviewItem(ref=c.take, time=c.start, reason=f"{c.take} in {g.id}: {f}")
            for c in g.candidates
            for f in c.flags
            if f.startswith("wording differs")
        ]
    return sorted(items, key=lambda item: item.time)
