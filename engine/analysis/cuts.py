"""Where a take is cut: the editing decisions about time (framing.py decides the picture).

A take plays as clips, spans of the source with its long silences removed, and is shown as shots,
the pictures between two cuts. Every cut sits at a word boundary, found on the audio envelope: the
ASR word times are off by up to 0.2 s, the envelope is not.

- pause: a silence of at least MIN_PAUSE_S (envelope at or below the recording's speech threshold)
  is shortened to a natural gap, KEEP_S inside a sentence, SENTENCE_S at a sentence end and BEAT_S
  where the script has "...". The middle of the silence goes, so no onset or decay is touched.
- beat: a word the script stresses (written in capitals, or a word of two or more syllables right
  after a "..." inside a sentence) gets a punch-in that is held: from the boundary before the word
  to the last break of the script, or cut, that is HOLD_S to TIGHT_MAX_S later, so that it ends on
  a cut that is there anyway where one is near. It is an ECU up to BEAT_MAX_S, a tight shot beyond.
  Where no break is that near, a word in capitals is held for HOLD_S alone, and a word after "..."
  gets no punch-in.
- split: a shot longer than MAX_SHOT_S is cut in two at its best boundary (a script break, a pause,
  near the middle), picture only, and so is any take that would otherwise be a single shot, so that
  every scene can open wider than it ends (framing.py).

Targets, measured on the reference reels (README.md, Scenes): hard cuts at word
boundaries, 17-29 a minute, talking-head shots with a median of 1.4-3.8 s and rarely over 8 s, 1-5
ECU beats of 0.28-0.64 s per reel, 4.6-4.95 syllables per second of runtime.

The beats here are longer than the references' on purpose. A close-up of 0.3-0.6 s looks like a
flash: a framing is kept for HOLD_S, or not cut to at all (framing.py holds medium and close to the
same).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from engine import language
from engine.script import CLOSING, normalize
from shared import Analysis, Word

from . import loudness
from .match_script import SAID

MIN_PAUSE_S = 0.3  # shorter silences are part of the delivery
KEEP_S = 0.14  # gap left inside a sentence ...
SENTENCE_S = 0.2  # ... at a sentence end ...
BEAT_S = 0.35  # ... and at a scripted "..."
MIN_SAVE_S = 0.12  # a cut must save at least this much time
HEAD_S = 0.05  # before a take's first sound
END_S = 0.2  # after a take's last sound, before the cut to the next scene
# after the edit's last sound: the references run on 0.14-0.24 s (measured as in
# tests/check_render.py)
LAST_END_S = 0.3
MAX_SHOT_S = 5.5
MIN_SPLIT_S = 1.0  # a split never leaves a shorter piece
# a framing stays this long, or is not cut to: a beat lasts it, and a beat leaves no shorter end of
# a take
HOLD_S = 1.0
BEAT_MAX_S, TIGHT_MAX_S = 1.6, 3.0
BEAT_GAP_S = 4.0  # beats closer than this (source seconds) keep only the first
MIN_PIECE_S = 0.4  # a beat leaves no shorter piece of the shot it is cut from
DOTS = re.compile(r"(\.\.\.|\u2026)" + CLOSING)


@dataclass(frozen=True)
class Mark:
    """What the script says about a spoken word."""

    brk: int = 0  # break before it: 0 none, 1 phrase, 2 sentence, 3 paragraph
    dots: bool = False  # "..." right before it
    stress: bool = False  # written in capitals (and not an acronym)


@dataclass
class UnframedShot:
    """Where a shot begins and ends, and why it is cut there. framing.py decides its picture."""

    start: float
    end: float
    kind: str  # start | pause | split | beat
    beat: str = ""  # on a beat shot: "ecu" or "tight"
    note: str = ""


def marks(a: Analysis) -> dict[int, Mark]:
    """What the script has at each word heard that is paired with one of its words.

    The break, the "..." and the capitals there.
    """
    sc = a.script
    out: dict[int, Mark] = {}
    # of each: the word heard, its script word, whether it is that one, and its letters as heard
    hits = [
        (
            t.word,
            t.script_token,
            t.op != "sub",
            re.sub(r"[\W\d_]", "", a.transcript.words[t.word].text),
        )
        for t in a.alignment
        if t.op in SAID and t.script_token is not None
    ]
    # an acronym is in capitals in the transcript too ("AI"); a stressed word is not ("NOT" ->
    # "not"). Heard so once, it is an acronym wherever the script has it: the transcript also
    # writes "AI" as "eye".
    acronyms = {sc.tokens[p] for _, p, same, said in hits if same and said.isupper()}
    for word, p, _, said in hits:
        if word in out:
            continue
        q = p - 1
        while q >= 0 and not sc.raw[q]:
            q -= 1
        caps = re.sub(r"[\W\d_]", "", sc.raw[p])
        out[word] = Mark(
            brk=sc.breaks[p],
            dots=q >= 0 and bool(DOTS.search(sc.raw[q])),
            stress=len(caps) >= 2
            and caps.isupper()
            and not said.isupper()
            and sc.tokens[p] not in acronyms,
        )
    return out


def quiet(env: np.ndarray, t0: float, t1: float) -> float:
    """The middle of the quietest 10 ms in [t0, t1].

    A picture-only cut between two words goes there.
    """
    i0 = max(0, int(t0 / loudness.HOP_S))
    i1 = min(len(env), max(i0 + 1, int(np.ceil(t1 / loudness.HOP_S))))
    return round((i0 + int(np.argmin(env[i0:i1])) + 0.5) * loudness.HOP_S, 3)


def syllables(text: str) -> int:
    """Rough syllable count (language.syllables); acronyms letter by letter."""
    n = 0
    for tok in text.split():
        if re.fullmatch(r"[A-Z]{2,5}s?", tok.strip(".,;:!?'\"")):  # AI, GPT, CEOs
            n += sum(c.isupper() for c in tok)
            continue
        n += sum(map(language.syllables, normalize(tok)))
    return n


def snap(env: np.ndarray, a: float, b: float, thr: float) -> tuple[float, float]:
    """Move edges that sit in silence onto the sound, up to loudness.LATE_S away.

    The transcript's times can be early or late (loudness.refine_edges only moves an edge outwards,
    and the take detector relies on that).
    """
    i = int(round(a / loudness.HOP_S))
    j = int(round(b / loudness.HOP_S)) - 1
    r = int(loudness.LATE_S / loudness.HOP_S)
    if env[i] <= thr and len(k := np.flatnonzero(env[i : min(i + r, j + 1)] > thr)):
        i += int(k[0])
    if env[j] <= thr and len(k := np.flatnonzero(env[max(i, j - r + 1) : j + 1] > thr)):
        j = max(i, j - r + 1) + int(k[-1])
    return round(i * loudness.HOP_S, 3), round((j + 1) * loudness.HOP_S, 3)


def plan(
    words: list[Word],
    w0: int,
    w1: int,
    env: np.ndarray,
    thr: float,
    mk: dict[int, Mark],
    end_s: float = END_S,
) -> tuple[list[tuple[float, float]], list[UnframedShot]]:
    """Clips and shots of the words w0..w1 (one take's part of one scene)."""
    lead = 0.3 if w0 == 0 else min(0.3, max(0.0, words[w0].start - words[w0 - 1].end))
    tail = 0.5 if w1 + 1 >= len(words) else min(0.5, max(0.0, words[w1 + 1].start - words[w1].end))
    a, b = snap(
        env, *loudness.refine_edges(env, words[w0].start, words[w1].end, thr, lead, tail), thr
    )

    # pauses: silences inside the take, each shortened to a natural gap
    i0 = int(a / loudness.HOP_S)
    seg = env[i0 : int(b / loudness.HOP_S)]
    removed = []
    for r0, r1 in loudness.stretches(seg <= thr):
        if r0 == 0 or r1 == len(seg) or (r1 - r0) * loudness.HOP_S < MIN_PAUSE_S:
            continue
        s0, s1 = (i0 + r0) * loudness.HOP_S, (i0 + r1) * loudness.HOP_S
        # the word the silence ends on
        nxt = next((k for k in range(w0, w1 + 1) if words[k].end > s1), w1)
        m = mk.get(nxt, Mark())
        keep = BEAT_S if m.dots else SENTENCE_S if m.brk >= 2 else KEEP_S
        c0, c1 = round(s0 + 0.6 * keep, 3), round(s1 - 0.4 * keep, 3)
        if c1 - c0 >= MIN_SAVE_S:
            removed.append((c0, c1))
    a = round(max(0.0, a - HEAD_S), 3)
    nxt_start = words[w1 + 1].start if w1 + 1 < len(words) else b + end_s
    b = round(min(b + end_s, max(b, nxt_start - 0.05)), 3)
    edges = [a] + [x for c in removed for x in c] + [b]
    clips = list(zip(edges[::2], edges[1::2]))
    shots = [UnframedShot(s, e, "start" if i == 0 else "pause") for i, (s, e) in enumerate(clips)]

    def inside(c: UnframedShot) -> list[int]:  # the words a shot plays (by their middle)
        return [
            k for k in range(w0, w1 + 1) if c.start <= (words[k].start + words[k].end) / 2 < c.end
        ]

    # cut point between words k and k + 1, inside the shot holding them
    def boundary(k: int) -> float:
        return quiet(env, words[k].end - 0.1, words[k + 1].start + 0.1)

    def split_at(i: int, t: float, kind: str, beat: str = "", note: str = "") -> None:
        c = shots[i]
        shots[i : i + 1] = [
            UnframedShot(c.start, t, c.kind, c.beat, c.note),
            UnframedShot(t, c.end, kind, beat, note),
        ]

    # beats on stressed words: stressed capitals first, then words after a "...", BEAT_GAP_S apart
    cands = [k for k in range(w0 + 1, w1 + 1) if mk.get(k, Mark()).stress] + [
        k
        for k in range(w0 + 1, w1 + 1)
        if (m := mk.get(k, Mark())).dots
        and m.brk == 1
        and not m.stress
        and syllables(words[k].text) >= 2
    ]
    taken: list[float] = []
    for k in cands:
        if any(abs(words[k].start - t) < BEAT_GAP_S for t in taken):
            continue
        i = next((i for i, c in enumerate(shots) if k in inside(c)), None)
        if i is None or shots[i].beat:
            continue
        c, ws = shots[i], inside(shots[i])
        t0 = c.start if ws[0] == k else boundary(k - 1)
        # no sliver beside the beat; and what opens or ends a take has no shot beside it to share
        # its framing with
        before = HOLD_S if i == 0 else MIN_PIECE_S
        after = HOLD_S if i == len(shots) - 1 else MIN_PIECE_S
        if not c.start <= t0 < c.end or 0 < t0 - c.start < before:
            continue
        ends = [
            (c.end, True) if j == ws[-1] else (boundary(j), mk.get(j + 1, Mark()).brk > 0)
            for j in range(k, ws[-1] + 1)
        ]
        fits = [
            (t, brk) for t, brk in ends if t - t0 >= HOLD_S and (t == c.end or c.end - t >= after)
        ]
        # held to the end of its phrase ...
        t1 = next((t for t, brk in reversed(fits) if brk and t - t0 <= TIGHT_MAX_S), None)
        if t1 is None and fits and mk.get(k, Mark()).stress:
            t1 = fits[0][0]  # ... or, where that runs on, a word in capitals for a hold alone
        if t1 is None or t1 - t0 > TIGHT_MAX_S:
            continue
        kind = "ecu" if t1 - t0 <= BEAT_MAX_S else "tight"
        note = f"beat on '{words[k].text.strip('.,;:!?')}'"
        if t1 < shots[i].end:
            split_at(i, t1, "split")
        if t0 > shots[i].start:
            split_at(i, t0, "beat", kind, note)
            i += 1
        else:
            shots[i].beat, shots[i].note = kind, note
        taken.append(words[k].start)

    # splits: a long shot (or a take that would be one shot) into n even pieces, each cut at the
    # best boundary near its ideal place: a script break, then a pause
    for c in [c for c in shots if not c.beat]:
        dur = c.end - c.start
        n = (
            int(np.ceil(dur / MAX_SHOT_S))
            if dur > MAX_SHOT_S
            else 2
            if len(shots) == 1 and dur >= 2 * MIN_SPLIT_S
            else 1
        )
        ws = inside(c)
        cuts_at: list[float] = []
        for j in range(1, n):
            ideal, best = c.start + dur * j / n, None
            for k in ws[:-1]:
                t = boundary(k)
                lo = cuts_at[-1] if cuts_at else c.start
                if (
                    t - lo < MIN_SPLIT_S
                    or c.end - t < MIN_SPLIT_S
                    or abs(t - ideal) > dur / (2 * n)
                ):
                    continue
                gap = max(0.0, words[k + 1].start - words[k].end)
                score = (
                    min(mk.get(k + 1, Mark()).brk, 2)
                    + 2 * min(gap, 0.3)
                    - 2 * n * abs(t - ideal) / dur
                )
                if best is None or score > best[0]:
                    best = (score, t)
            if best:
                cuts_at.append(best[1])
        i = shots.index(c)
        for t in reversed(cuts_at):
            split_at(i, t, "split")
    return clips, shots
