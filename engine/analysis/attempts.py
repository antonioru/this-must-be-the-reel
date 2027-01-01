"""The attempts of a recording: which of its words are one try at a part of the script.

Vocabulary
  run      contiguous forward pass through the script, as found by the aligner
  segment  a run split at long silences (the presenter may carry on to the next passage)
  attempt  segments joined across short pauses and in-take repairs: the tokens of one take

`find_attempts` goes from runs to attempts. Then it corrects their edges: a remark that the aligner
forced onto the script goes out, and a word of the delivery that it did not know comes in.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import numpy as np

from engine.config import Settings
from engine.language import minor
from engine.script import BREAK_PHRASE, BREAK_SENTENCE
from shared import Word

from .match_script import MAX_SKIP
from .recording import Recording

log = logging.getLogger(__name__)

# ponytail: fixed constants tuned on two recordings of one presenter; learn them per recording
# like the take gap (learn_gap) if they misfire on other speakers.
IN_FLOW_S = 0.5  # off-script words this close to the take's own words are part of its delivery
LEAD_IN_MAX_WORDS = 3
RETAKE_MIN_BACK = 6  # tokens re-said for a restart to count as a retake on its own
RETAKE_ALWAYS_BACK = 15


def learn_gap(words: list[Word], settings: Settings) -> tuple[float, str]:
    """Pause length that separates takes, learned from this presenter's rhythm, and how.

    Otsu's threshold on log pause lengths (word gaps >= 0.3 s) splits in-delivery pauses from
    between-attempt pauses. Breaths and chair noise between takes make the energy envelope
    useless here, so pauses are measured between recognised words.
    """
    if settings.take_gap_s:
        return settings.take_gap_s, "configured"
    gaps = np.array([b.start - a.end for a, b in zip(words, words[1:]) if b.start - a.end >= 0.3])
    fallback = settings.take_gap_fallback_s
    if len(gaps) < 20:
        return fallback, f"fallback: only {len(gaps)} pauses to learn from"
    x = np.sort(np.log(gaps))
    best, cut = -1.0, 0
    for i in range(5, len(x) - 5):  # at least 5 pauses on each side
        w0 = i / len(x)
        var = w0 * (1 - w0) * (x[:i].mean() - x[i:].mean()) ** 2
        if var > best:
            best, cut = var, i
    if not cut:
        return fallback, "fallback: pauses are not bimodal"
    lo, hi = math.exp(x[cut - 1]), math.exp(x[cut])
    gap = max(0.8, min(4.0, math.sqrt(lo * hi)))
    return round(gap, 2), (
        f"learned: Otsu split of {len(gaps)} pauses >= 0.3s into <= {lo:.2f}s and >= {hi:.2f}s"
    )


@dataclass(frozen=True)
class Transition:
    """What is between two pieces of speech: the evidence whether a new attempt starts there."""

    before: int  # the last token of the one piece
    after: int  # the first token of the other
    # how many words of the script lie between them; below 0 when the other goes back: a restart
    jump: int
    pause_s: float
    extra: list[int]  # the tokens between them, which are no words of the script
    remark: bool  # whether some of those start after a pause
    opens: int  # what starts in the script where the other does (BREAK_NONE … BREAK_PARAGRAPH)


def transition(recording: Recording, one: list[int], other: list[int], reached: int) -> Transition:
    """Look at what is between two pieces. reached: the place in the script that the one got to."""
    before, after, start = one[-1], other[0], recording.first_place(other)
    extra = [k for k in range(before + 1, after) if recording.tokens[k].op in ("off", "ins")]
    return Transition(
        before=before,
        after=after,
        jump=start - (reached + 1),
        pause_s=recording.pause(before, after),
        extra=extra,
        # Said after a pause it is a remark ("No.", "Subscription."), not a word stumbled in flow
        # ("The whole team just pull…") or an ad-lib ("So, what do you think?").
        remark=any(recording.pause(k - 1, k) >= IN_FLOW_S for k in extra),
        opens=recording.script.breaks[start],
    )


def is_new_attempt(between: Transition, gap_s: float) -> bool:
    """Whether the second of the two pieces is a new attempt."""
    if between.jump < 0:  # restart
        back = -between.jump
        return (
            between.pause_s >= gap_s
            or between.remark
            or (back >= RETAKE_MIN_BACK and between.opens >= BREAK_SENTENCE)
            or back >= RETAKE_ALWAYS_BACK
        )
    return between.pause_s >= 2 * gap_s or (
        between.pause_s >= gap_s and (between.opens >= BREAK_PHRASE or between.remark)
    )


def find_attempts(recording: Recording, gap_s: float) -> tuple[list[list[int]], list[Transition]]:
    """The tokens of each attempt, and the transitions inside one: repairs and continuations."""
    segments = _segments(recording, gap_s)
    _leave_out_openers(recording, segments, gap_s)
    attempts, joins = _join(recording, segments, gap_s)
    attempts = _without_strays(recording, attempts)
    _leave_out_last_remarks(recording, attempts)
    _leave_out_first_remarks(recording, attempts)
    _trim(recording, attempts)
    _take_in_misheard_ends(recording, attempts)
    _take_in_lead_ins(recording, attempts)
    _take_in_ad_libs(recording, attempts)
    inside = {k for attempt in attempts for k in attempt}
    # not of demoted pieces
    return attempts, [j for j in joins if j.before in inside and j.after in inside]


# ---- runs → segments → attempts ----


def _segments(recording: Recording, gap_s: float) -> list[list[int]]:
    """The runs of the aligner, split at long silences."""
    runs: dict[int, list[int]] = {}
    for k, token in enumerate(recording.tokens):
        if token.run is not None:
            runs.setdefault(token.run, []).append(k)
    segments: list[list[int]] = []
    for _, run in sorted(runs.items()):
        segment = [run[0]]
        for k0, k1 in zip(run, run[1:]):
            if recording.said(k1):
                pause_s = recording.pause(k0, k1)
                opens = recording.script.breaks[recording.place(k1)]
                if (pause_s >= gap_s and opens >= BREAK_PHRASE) or pause_s >= 2 * gap_s:
                    segments.append(segment)
                    segment = []
            segment.append(k1)
        segments.append(segment)
    return [s for s in segments if any(map(recording.said, s))]


def _leave_out_openers(recording: Recording, segments: list[list[int]], gap_s: float) -> None:
    """Take out one to three words in one breath with what follows, which goes on elsewhere.

    They open it: they are no attempt at the place in the script that they match ("Now, the AI
    agents…", where "Now," opens another paragraph). Last to first, so that "Now, to be fair, some
    of them…" is whole again once "to be fair" is out.
    """

    def jumps(a: list[int], b: list[int]) -> bool:
        return abs(recording.first_place(b) - recording.last_place(a) - 1) > MAX_SKIP

    for i in range(len(segments) - 2, -1, -1):
        segment, following = segments[i], segments[i + 1]
        before = segments[i - 1] if i else None
        goes_on = (
            before
            and not jumps(before, segment)
            and recording.pause(before[-1], segment[0]) < gap_s
        )
        if (
            len(segment) <= LEAD_IN_MAX_WORDS
            and jumps(segment, following)
            and recording.pause(segment[-1], following[0]) < IN_FLOW_S
            and not goes_on
        ):
            recording.leave_out(segment)
            del segments[i]


def _join(
    recording: Recording, segments: list[list[int]], gap_s: float
) -> tuple[list[list[int]], list[Transition]]:
    """Join the segments of one attempt. Return the transitions inside an attempt too."""
    attempts: list[list[int]] = []
    joins: list[Transition] = []
    for segment in segments:
        if attempts:
            between = transition(
                recording, attempts[-1], segment, recording.last_place(attempts[-1])
            )
            if not is_new_attempt(between, gap_s):
                attempts[-1].extend(segment)
                joins.append(between)
                continue
        attempts.append(list(segment))
    return attempts, joins


# ---- what is no attempt ----


def _mostly_fails(recording: Recording, said: list[int]) -> bool:
    """Whether most of these tokens do not sound like the script's words they stand for."""
    return 2 * sum(recording.tokens[k].op in ("match", "near") for k in said) < len(said)


def _without_strays(recording: Recording, attempts: list[list[int]]) -> list[list[int]]:
    """Leave out the attempts of three script words or fewer that are only a stray match.

    They are only function words ("and" from "And Trophics", "If you're" as "and you are"), mostly
    failed matches ("If you're" -> if / your / data), or one or two words a neighbour re-says.
    """
    kept: list[list[int]] = []
    for i, attempt in enumerate(attempts):
        said = [k for k in attempt if recording.said(k)]
        places = recording.places(attempt)
        neighbours = [attempts[j] for j in (i - 1, i + 1) if 0 <= j < len(attempts)]
        if len(places) <= 3 and (
            _mostly_fails(recording, said)
            or all(minor(recording.tokens[k].token) for k in said)
            or (len(places) <= 2 and any(places <= recording.places(n) for n in neighbours))
        ):
            recording.leave_out(attempt)
            log.debug(
                "demoted stray match: %s", " ".join(recording.tokens[k].token for k in attempt)
            )
        else:
            kept.append(attempt)
    return kept


def _leave_out_last_remarks(recording: Recording, attempts: list[list[int]]) -> None:
    """Take out a short piece after an attempt's last pause that mostly fails to match.

    It is a remark that the aligner forced onto the script ("…corporate mess. [0.9 s] I don't
    know." as "Let me know").
    """
    for attempt in attempts:
        cut = max(
            (
                x
                for x in range(1, len(attempt))
                if recording.pause(attempt[x - 1], attempt[x]) >= IN_FLOW_S
            ),
            default=0,
        )
        piece = [k for k in attempt[cut:] if recording.said(k)]
        if (
            cut
            and len(piece) <= 3
            and _mostly_fails(recording, piece)
            and any(recording.said(k) for k in attempt[:cut])
        ):
            recording.leave_out(attempt[cut:])
            del attempt[cut:]


def _leave_out_first_remarks(recording: Recording, attempts: list[list[int]]) -> None:
    """Take out the end of a sentence that comes before an attempt's first pause.

    One to three words that end a sentence of the script, then the next sentence from its first
    word. Nobody opens a take on the end of the sentence before: it is a remark heard as those
    words ("Another one. [1 s] In three days…" as "…each other. In three days…"). Left in, it moves
    the start of the passage, which cuts that word off every take of the passage before.
    """
    breaks = recording.script.breaks
    for attempt in attempts:
        cut = next(
            (
                x
                for x in range(1, len(attempt))
                if recording.pause(attempt[x - 1], attempt[x]) >= IN_FLOW_S
            ),
            0,
        )
        piece = [recording.place(k) for k in attempt[:cut] if recording.said(k)]
        rest = [recording.place(k) for k in attempt[cut:] if recording.said(k)]
        if (
            piece
            and rest
            and len(piece) <= LEAD_IN_MAX_WORDS
            and rest[0] == piece[-1] + 1
            and breaks[piece[0]] < BREAK_SENTENCE <= breaks[rest[0]]
        ):
            recording.leave_out(attempt[:cut])
            del attempt[:cut]


def _trim(recording: Recording, attempts: list[list[int]]) -> None:
    """Let each attempt start and end with a word of the script.

    Other words the aligner left at its edges (an "Okay." two seconds later) go back to off-script.
    """
    for attempt in attempts:
        said = [k for k in attempt if recording.said(k)]
        recording.leave_out([k for k in attempt if not said[0] <= k <= said[-1]])
        attempt[:] = [k for k in attempt if said[0] <= k <= said[-1]]


# ---- what belongs to one: words spoken in flow (< IN_FLOW_S) after, before or inside it ----


def _take_in_misheard_ends(recording: Recording, attempts: list[list[int]]) -> None:
    """Add the words right after an attempt that stops 1-3 words short of a sentence end.

    They are probably those words misheard ("…saving you panning" for "a penny"). After an
    abandoned take they would be an aside.
    """
    for i, attempt in enumerate(attempts):
        reached = recording.last_place(attempt)
        if not 1 <= recording.sentence[reached].tokens[1] - reached <= LEAD_IN_MAX_WORDS:
            continue
        stop = attempts[i + 1][0] if i + 1 < len(attempts) else len(recording.tokens)
        last = attempt[-1]
        k = last + 1
        while (
            k < stop
            and recording.tokens[k].op == "off"
            and k - last <= LEAD_IN_MAX_WORDS
            and recording.pause(k - 1, k) < IN_FLOW_S
        ):
            recording.take_in([k])
            attempt.append(k)
            k += 1


def _take_in_lead_ins(recording: Recording, attempts: list[list[int]]) -> None:
    """Add the words right before an attempt ("I guess a walk a day…").

    A lead-in does not reach back over a sentence end of the transcript: words that stop there are
    the end of a remark, however close to the take ("Yeah, I already started. [0.46 s] In three
    days…").
    """
    # ponytail: trusts the transcript's punctuation: an opener heard as a sentence ("Look. The…")
    # stays out.
    before = -1  # the last token of the attempt before
    for attempt in attempts:
        k = attempt[0] - 1
        lead: list[int] = []
        while (
            k > before
            and recording.tokens[k].op == "off"
            and len(lead) < LEAD_IN_MAX_WORDS
            and recording.pause(k, k + 1) < IN_FLOW_S
            and not recording.last_word(k).text.endswith((".", "?", "!"))
        ):
            lead.insert(0, k)
            k -= 1
        recording.take_in(lead)
        attempt[:0] = lead
        before = attempt[-1]


def _take_in_ad_libs(recording: Recording, attempts: list[list[int]]) -> None:
    """Make off-script words in flow inside an attempt extra words of the delivery.

    "So, what do you think? Coffee...". Only those set apart by pauses count as interruptions.
    """
    for attempt in attempts:
        k = attempt[0]
        while k < attempt[-1]:
            if recording.tokens[k].op != "off":
                k += 1
                continue
            end = k
            while end < attempt[-1] and recording.tokens[end].op == "off":
                end += 1
            if recording.pause(k - 1, k) < IN_FLOW_S and recording.pause(end - 1, end) < IN_FLOW_S:
                recording.take_in(range(k, end))
            k = end
