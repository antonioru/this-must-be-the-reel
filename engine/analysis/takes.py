"""Takes, repeated-take groups, typed boundaries and review flags, built from the alignment.

Vocabulary
  run      contiguous forward pass through the script, as found by the aligner
  segment  a run split at long silences (the presenter may carry on to the next passage)
  take     one recording attempt: segments joined across short pauses and in-take repairs
  group    all takes of one passage: the script range the presenter kept repeating

Every decision records its evidence. A boundary's confidence is the probability-like strength of
the evidence for the decision that was taken; anything under Settings.review_below is flagged
instead of being silently trusted.
"""

from __future__ import annotations

import logging
import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import groupby

import numpy as np

from engine.config import Settings
from engine.language import filler, minor
from shared import (
    AlignedToken,
    AudioAnalysis,
    Boundary,
    Candidate,
    FaceSample,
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
from .match_script import SAID

log = logging.getLogger(__name__)

# ponytail: fixed constants tuned on two recordings of one presenter; learn them per recording
# like the take gap (learn_gap) if they misfire on other speakers.
CONTINUOUS_S = 0.3  # word gaps below this are not pauses
IN_FLOW_S = 0.5  # off-script words this close to the take's own words are part of its delivery
LEAD_IN_MAX_WORDS = 3
RETAKE_MIN_BACK = 6  # tokens re-said for a restart to count as a retake on its own
RETAKE_ALWAYS_BACK = 15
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


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    """The number, or the limit that it is beyond."""
    return max(lo, min(hi, x))


class _Builder:
    def __init__(
        self,
        script: Script,
        words: list[Word],
        al: list[AlignedToken],
        env: np.ndarray,
        aud: AudioAnalysis,
        src: Source,
        vis: VisualAnalysis,
        settings: Settings,
    ) -> None:
        self.script, self.words, self.al, self.env = script, words, list(al), env
        self.aud, self.src, self.vis, self.settings = aud, src, vis, settings
        self.thr = aud.speech_threshold_db
        self.face_t = [f.t for f in vis.faces]
        self.gap = settings.take_gap_fallback_s

    # ---- small helpers ----

    def w(self, k: int) -> Word:
        return self.words[self.al[k].word]

    def wl_idx(self, k: int) -> int:
        """Last word of token k (a merged token like "chatgpt" spans two words)."""
        t = self.al[k]
        return t.word if t.word_to is None else t.word_to

    def wl(self, k: int) -> Word:
        return self.words[self.wl_idx(k)]

    def pause(self, k0: int, k1: int) -> float:
        """Longest pause between the words of two tokens (0 inside one word).

        Words spoken in between (chatter, ad-libs) split it: what matters is how long the presenter
        was silent.
        """
        a, b = self.wl_idx(k0), self.al[k1].word
        return max(
            (max(0.0, self.words[i + 1].start - self.words[i].end) for i in range(a, b)),
            default=0.0,
        )

    def offs_isolated(self, offs: list[int]) -> bool:
        """Whether some off-script word starts after a pause.

        That is a remark ("No.", "Subscription."), not a word stumbled in flow ("The whole team
        just pull…") or an ad-lib ("So, what do you think?").
        """
        return any(self.pause(k - 1, k) >= IN_FLOW_S for k in offs)

    def cuts_in(self, t0: float, t1: float) -> list[float]:
        return [sh.start for sh in self.vis.shots[1:] if t0 < sh.start < t1]

    def pos(self, k: int) -> int:
        p = self.al[k].script_token
        assert p is not None
        return p

    def said(self, k: int) -> bool:
        return self.al[k].op in SAID

    def silence(self, a: float, b: float) -> float:
        return loudness.longest_silence(self.env, a, b, self.thr) if b > a else 0.0

    def first_pos(self, toks: list[int]) -> int:
        return next(self.pos(k) for k in toks if self.said(k))

    def last_pos(self, toks: list[int]) -> int:
        return next(self.pos(k) for k in reversed(toks) if self.said(k))

    def offs_between(self, k0: int, k1: int) -> list[int]:
        return [k for k in range(k0 + 1, k1) if self.al[k].op in ("off", "ins")]

    def face_near(self, t: float) -> FaceSample | None:
        if not self.face_t:
            return None
        i = min(len(self.face_t) - 1, bisect_left(self.face_t, t))
        return self.vis.faces[i]

    # ---- 1. how long a silence separates takes ----

    def learn_gap(self) -> tuple[float, str]:
        """Pause length that separates takes, learned from this presenter's rhythm.

        Otsu's threshold on log pause lengths (word gaps >= 0.3 s) splits in-delivery pauses from
        between-attempt pauses. Breaths and chair noise between takes make the energy envelope
        useless here, so pauses are measured between recognised words.
        """
        if self.settings.take_gap_s:
            return self.settings.take_gap_s, "configured"
        gaps = np.array(
            [b.start - a.end for a, b in zip(self.words, self.words[1:]) if b.start - a.end >= 0.3]
        )
        fallback = self.settings.take_gap_fallback_s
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
        gap = clamp(math.sqrt(lo * hi), 0.8, 4.0)
        return round(gap, 2), (
            f"learned: Otsu split of {len(gaps)} pauses >= 0.3s into <= {lo:.2f}s and >= {hi:.2f}s"
        )

    def boundary_p(
        self, delta: int, silence: float, offs: int, brk: int, face_shift: float, cut: bool = False
    ) -> float:
        """Strength of the evidence that a new take starts here (0..1)."""
        g = self.gap if brk >= 1 else 2 * self.gap
        p_sil = _sigmoid((silence - g) / (0.15 * g))
        if delta < 0:
            back = -delta
            p_restart = (
                0.6
                if back >= RETAKE_MIN_BACK and brk >= 2
                else 0.4
                if back >= RETAKE_MIN_BACK
                else 0.15
            )
        else:
            p_restart = 0.0
        p_off = 0.5 if offs else 0.0
        # a camera cut: recording paused
        p_vis = 0.8 if cut else 0.25 * clamp((face_shift - 0.03) / 0.1)
        return 1 - (1 - p_sil) * (1 - p_restart) * (1 - p_off) * (1 - p_vis)

    def is_new_take(self, delta: int, silence: float, offs: int, brk: int) -> bool:
        if delta < 0:  # restart
            back = -delta
            return (
                silence >= self.gap
                or offs > 0
                or (back >= RETAKE_MIN_BACK and brk >= 2)
                or back >= RETAKE_ALWAYS_BACK
            )
        return (silence >= self.gap and (brk >= 1 or offs > 0)) or silence >= 2 * self.gap

    # ---- 2. runs → segments → takes ----

    def build_takes(self) -> tuple[list[list[int]], list[dict]]:
        runs_by_id: dict[int, list[int]] = {}
        for k, t in enumerate(self.al):
            if t.run is not None:
                runs_by_id.setdefault(t.run, []).append(k)
        runs = [runs_by_id[r] for r in sorted(runs_by_id)]
        self.gap, self.gap_source = self.learn_gap()
        log.info("take gap %.2fs (%s)", self.gap, self.gap_source)

        segments: list[list[int]] = []
        for toks in runs:
            cur = [toks[0]]
            for k0, k1 in zip(toks, toks[1:]):
                if self.said(k1):
                    p = self.pause(k0, k1)
                    brk = self.script.breaks[self.pos(k1)]
                    if (p >= self.gap and brk >= 1) or p >= 2 * self.gap:
                        segments.append(cur)
                        cur = []
                cur.append(k1)
            segments.append(cur)
        segments = [s for s in segments if any(map(self.said, s))]

        # One to three words in one breath with what follows, which goes on elsewhere in the
        # script, open it: they are no attempt at the place they match ("Now, the AI agents…",
        # where "Now," opens another paragraph). Last to first, so that "Now, to be fair, some of
        # them…" is whole again once "to be fair" is out.
        from .match_script import MAX_SKIP

        def jumps(a: list[int], b: list[int]) -> bool:
            return abs(self.first_pos(b) - self.last_pos(a) - 1) > MAX_SKIP

        for i in range(len(segments) - 2, -1, -1):
            seg, nxt, prev = segments[i], segments[i + 1], segments[i - 1] if i else None
            if (
                len(seg) <= LEAD_IN_MAX_WORDS
                and jumps(seg, nxt)
                and self.pause(seg[-1], nxt[0]) < IN_FLOW_S
                and not (prev and not jumps(prev, seg) and self.pause(prev[-1], seg[0]) < self.gap)
            ):
                for k in seg:
                    self.al[k] = self.al[k].model_copy(
                        update={"op": "off", "script_token": None, "run": None}
                    )
                del segments[i]

        takes: list[list[int]] = []
        joins: list[dict] = []  # transitions inside takes: repairs and continuations
        for seg in segments:
            if not takes:
                takes.append(list(seg))
                continue
            prev = takes[-1]
            k0, k1 = prev[-1], seg[0]
            sil = self.pause(k0, k1)
            offs = self.offs_between(k0, k1)
            remark = int(self.offs_isolated(offs))
            delta = self.first_pos(seg) - (self.last_pos(prev) + 1)
            brk = self.script.breaks[self.first_pos(seg)]
            if self.is_new_take(delta, sil, remark, brk):
                takes.append(list(seg))
            else:
                prev.extend(seg)
                joins.append(
                    {
                        "k0": k0,
                        "k1": k1,
                        "delta": delta,
                        "silence": sil,
                        "offs": len(offs),
                        "remark": remark,
                        "brk": brk,
                    }
                )

        # Stray matches among takes of <= 3 script words: only function words ("and" from "And
        # Trophics", "If you're" as "and you are"), mostly failed matches, or <= 2 words a
        # neighbour re-says.
        kept: list[list[int]] = []
        for i, tk in enumerate(takes):
            said = [k for k in tk if self.said(k)]
            spos = {self.pos(k) for k in said}
            good = sum(self.al[k].op in ("match", "near") for k in said)
            if len(spos) <= 3:
                neighbours = [takes[j] for j in (i - 1, i + 1) if 0 <= j < len(takes)]
                covered = any(
                    spos <= {self.pos(k) for k in nb if self.said(k)} for nb in neighbours
                )
                # "If you're" -> if / your / data: mostly substitutions
                weak = 2 * good < len(said)
                if (
                    weak
                    or all(minor(self.al[k].token) for k in said)
                    or (len(spos) <= 2 and covered)
                ):
                    for k in tk:
                        self.al[k] = self.al[k].model_copy(
                            update={"op": "off", "script_token": None, "run": None}
                        )
                    log.debug("demoted stray match: %s", " ".join(self.al[k].token for k in tk))
                    continue
            kept.append(tk)

        # A short piece after a take's last pause that mostly fails to match is a remark the
        # aligner forced onto the script ("…corporate mess. [0.9 s] I don't know." as "Let me
        # know").
        for tk in kept:
            cut = max(
                (x for x in range(1, len(tk)) if self.pause(tk[x - 1], tk[x]) >= IN_FLOW_S),
                default=0,
            )
            piece = [k for k in tk[cut:] if self.said(k)]
            good = sum(self.al[k].op in ("match", "near") for k in piece)
            if (
                cut
                and len(piece) <= 3
                and 2 * good < len(piece)
                and any(self.said(k) for k in tk[:cut])
            ):
                for k in tk[cut:]:
                    self.al[k] = self.al[k].model_copy(
                        update={"op": "off", "script_token": None, "run": None}
                    )
                del tk[cut:]
        # The same before a take's first pause: one to three words that end a sentence of the
        # script, then the next sentence from its first word. Nobody opens a take on the end of the
        # sentence before: it is a remark heard as those words ("Another one. [1 s] In three days…"
        # as "…each other. In three days…"). Left in, it moves the start of the passage, which cuts
        # that word off every take of the passage before.
        for tk in kept:
            cut = next(
                (x for x in range(1, len(tk)) if self.pause(tk[x - 1], tk[x]) >= IN_FLOW_S), 0
            )
            piece = [k for k in tk[:cut] if self.said(k)]
            rest = [k for k in tk[cut:] if self.said(k)]
            if (
                piece
                and rest
                and len(piece) <= LEAD_IN_MAX_WORDS
                and self.pos(rest[0]) == self.pos(piece[-1]) + 1
                and self.script.breaks[self.pos(piece[0])]
                < 2
                <= self.script.breaks[self.pos(rest[0])]
            ):
                for k in tk[:cut]:
                    self.al[k] = self.al[k].model_copy(
                        update={"op": "off", "script_token": None, "run": None}
                    )
                del tk[:cut]
        # A take starts and ends with script words: other words the aligner left at its edges (an
        # "Okay." two seconds later) go back to off-script. Words spoken in flow (< IN_FLOW_S)
        # right before a take ("I guess a walk a day…") are part of it, and so are those right
        # after a take that stops 1-3 words short of a sentence end: they are probably those words
        # misheard ("…saving you panning" for "a penny"). After an abandoned take they would be an
        # aside.
        sent_end = {
            p: s.tokens[1]
            for s in self.script.sentences
            for p in range(s.tokens[0], s.tokens[1] + 1)
        }
        for tk in kept:
            said = [k for k in tk if self.said(k)]
            for k in tk:
                if not said[0] <= k <= said[-1]:
                    self.al[k] = self.al[k].model_copy(
                        update={"op": "off", "script_token": None, "run": None}
                    )
            tk[:] = [k for k in tk if said[0] <= k <= said[-1]]
        for i, tk in enumerate(kept):
            short = sent_end[self.last_pos(tk)] - self.last_pos(tk)
            if not 1 <= short <= LEAD_IN_MAX_WORDS:
                continue
            stop = kept[i + 1][0] if i + 1 < len(kept) else len(self.al)
            last = tk[-1]
            k = last + 1
            while (
                k < stop
                and self.al[k].op == "off"
                and k - last <= LEAD_IN_MAX_WORDS
                and self.pause(k - 1, k) < IN_FLOW_S
            ):
                self.al[k] = self.al[k].model_copy(update={"op": "ins", "script_token": None})
                tk.append(k)
                k += 1
        # A lead-in does not reach back over a sentence end of the transcript: words that stop
        # there are the end of a remark, however close to the take ("Yeah, I already started. [0.46
        # s] In three days…").
        # ponytail: trusts the transcript's punctuation: an opener heard as a sentence ("Look.
        # The…") stays out.
        prev_last = -1
        for tk in kept:
            k = tk[0] - 1
            lead: list[int] = []
            while (
                k > prev_last
                and self.al[k].op == "off"
                and len(lead) < LEAD_IN_MAX_WORDS
                and self.pause(k, k + 1) < IN_FLOW_S
                and not self.wl(k).text.endswith((".", "?", "!"))
            ):
                lead.insert(0, k)
                k -= 1
            for j in lead:
                self.al[j] = self.al[j].model_copy(update={"op": "ins", "script_token": None})
            tk[:0] = lead
            prev_last = tk[-1]
        # Off-script words spoken in flow inside a take ("So, what do you think? Coffee...") are
        # extra words of the delivery; only those set apart by pauses count as interruptions.
        for tk in kept:
            k = tk[0]
            while k < tk[-1]:
                if self.al[k].op != "off":
                    k += 1
                    continue
                j = k
                while j < tk[-1] and self.al[j].op == "off":
                    j += 1
                if self.pause(k - 1, k) < IN_FLOW_S and self.pause(j - 1, j) < IN_FLOW_S:
                    for x in range(k, j):
                        self.al[x] = self.al[x].model_copy(
                            update={"op": "ins", "script_token": None}
                        )
                k = j
        in_take = {k for tk in kept for k in tk}
        # not of demoted pieces
        return kept, [j for j in joins if j["k0"] in in_take and j["k1"] in in_take]

    # ---- 3. groups (passages) ----

    def build_groups(self, said: list[set[int]]) -> tuple[list[tuple[int, int]], list[list[int]]]:
        """Cluster takes by the script range they cover. said: the script words of each take.

        Shorter takes go first so passages form from single-passage attempts; a take overlapping
        several passages joins each of them, and keep_rest finds a passage for the words that only
        such a take says. One to three words ("Now," and a long pause) go last: they are no
        passage where longer takes say them.
        """
        # From a take's earliest to its latest script word, not from the first word said to the
        # last: an attempt that goes back and stops before where it began ("over the lazy dog…
        # brown fox") would have none, become a passage of its own that nobody says, and cut the
        # real passage short where it began.
        ranges = [(min(ps), max(ps)) for ps in said]
        size = [b - a for a, b in ranges]
        shortest_first = sorted(range(len(said)), key=lambda i: (size[i], ranges[i][0]))
        comps: list[set[int]] = []
        comp_range: list[tuple[int, int]] = []
        for some in (
            [i for i in shortest_first if size[i] >= LEAD_IN_MAX_WORDS],
            [i for i in shortest_first if size[i] < LEAD_IN_MAX_WORDS],
        ):
            for i in some:
                a, b = ranges[i]
                hits = []
                for c, (ca, cb) in enumerate(comp_range):
                    inter = min(b, cb) - max(a, ca) + 1
                    if inter > 0 and inter / min(b - a + 1, cb - ca + 1) >= 0.5:
                        hits.append(c)
                if not hits:
                    comps.append({i})
                    comp_range.append((a, b))
                elif len(hits) == 1:
                    comps[hits[0]].add(i)
                    ca, cb = comp_range[hits[0]]
                    comp_range[hits[0]] = min(a, ca), max(b, cb)
                else:
                    for c in hits:
                        comps[c].add(i)
            self.keep_rest({i: said[i] for i in some}, comps, comp_range)
        order = sorted(range(len(comps)), key=lambda c: comp_range[c][0])
        passages = [comp_range[c] for c in order]
        members = [sorted(comps[c]) for c in order]
        for g in range(len(passages) - 1):  # passages never overlap
            if passages[g][1] >= passages[g + 1][0]:
                passages[g] = (passages[g][0], passages[g + 1][0] - 1)
        return passages, members

    def keep_rest(
        self,
        said: dict[int, set[int]],
        comps: list[set[int]],
        comp_range: list[tuple[int, int]],
    ) -> None:
        """Find a passage for each word that one of these takes says and no passage has.

        The rest of a sentence goes to the passage next to it that has a part of that sentence.
        Whole sentences become a passage of their own: with them, a good take of the passage next
        to them would be incomplete. Two sentences share one only where the same takes say both,
        so that a take says all of it.
        """
        new = len(comps)
        for p in sorted(set().union(*said.values())):
            if any(a <= p <= b for a, b in comp_range):
                continue
            takes = {i for i, ps in said.items() if p in ps}
            first, last = next(s.tokens for s in self.script.sentences if p <= s.tokens[1])
            before = [c for c, (_, b) in enumerate(comp_range) if b < p]
            after = [c for c, (a, _) in enumerate(comp_range) if a > p]
            near = [
                *sorted(before, key=lambda c: comp_range[c][1])[-1:],
                *sorted(after, key=lambda c: comp_range[c][0])[:1],
            ]
            # with a part of the sentence, else a passage made here that ends right before it
            fits = [
                c
                for c in near
                if comp_range[c][0] <= last and comp_range[c][1] >= first and takes & comps[c]
            ] or [c for c in near if c >= new and comp_range[c][1] == p - 1 and takes == comps[c]]
            if not fits:
                comps.append(takes)
                comp_range.append((p, p))
                continue
            a, b = comp_range[fits[0]]
            comp_range[fits[0]] = min(a, p), max(b, p)
            if fits[0] >= new:
                comps[fits[0]] |= takes

    def part(self, said: list[int], a: int, b: int) -> list[int]:
        """The tokens of a take that say words of the passage a..b. said: all that say a word.

        A take that goes back over the edge of a passage says words of it twice, with words of the
        next passage between ("…the lazy dog. Pack my… lazy dog. Pack my box"). The time that adds
        nothing is left out: with both, the video would say the words between twice as well.
        """
        times = [
            list(ks) for here, ks in groupby(said, key=lambda k: a <= self.pos(k) <= b) if here
        ]
        words = [{self.pos(k) for k in ks} for ks in times]
        first, end = 0, len(times)
        while end - first > 1 and words[first] <= set().union(*words[first + 1 : end]):
            first += 1
        while end - first > 1 and words[end - 1] <= set().union(*words[first : end - 1]):
            end -= 1
        return [k for ks in times[first:end] for k in ks]

    # ---- 4. measurements ----

    def take_metrics(
        self,
        toks: list[int],
        w0: int,
        w1: int,
        start: float,
        end: float,
        passage_positions: set[int],
        repairs: int,
    ) -> TakeMetrics:
        ws = self.words[w0 : w1 + 1]
        in_range = [k for k, t in enumerate(self.al) if w0 <= t.word <= w1]
        ops = [self.al[k].op for k in in_range]
        said_pos = {self.pos(k) for k in toks if self.said(k)}
        lo, hi = min(said_pos), max(said_pos)
        deleted = sum(1 for p in range(lo, hi + 1) if p not in said_pos)
        matched, near, sub = ops.count("match"), ops.count("near"), ops.count("sub")
        inserted = ops.count("ins")
        pauses = [max(0.0, b.start - a.end) for a, b in zip(ws, ws[1:])]
        off_spans = sum(
            1
            for i, k in enumerate(in_range)
            if self.al[k].op == "off" and (i == 0 or self.al[in_range[i - 1]].op != "off")
        )
        speaking = max(0.1, (end - start) - sum(p for p in pauses if p >= CONTINUOUS_S))
        level, snr = loudness.level_metrics(
            self.env, start, end, self.thr, self.aud.noise_floor_db
        )
        m = TakeMetrics(
            duration_s=round(end - start, 3),
            words=len(ws),
            words_per_s=round(len(ws) / speaking, 2),
            coverage=round(len(said_pos & passage_positions) / max(1, len(passage_positions)), 3),
            fidelity=round(
                (matched + near) / max(1, matched + near + sub + inserted + deleted), 3
            ),
            matched=matched,
            near=near,
            substituted=sub,
            inserted=inserted,
            deleted=deleted,
            fillers=sum(1 for k in in_range if filler(self.al[k].token)),
            asr_conf_mean=round(float(np.mean([w.conf for w in ws])), 3),
            asr_conf_min=round(min(w.conf for w in ws), 3),
            longest_pause_s=round(max(pauses, default=0.0), 2),
            interruptions=off_spans,
            repairs=repairs,
            level_db=level,
            snr_db=snr,
        )
        a, b = bisect_left(self.face_t, start), bisect_right(self.face_t, end)
        faces = self.vis.faces[a:b]
        if faces:
            found = [f for f in faces if f.found]
            m.face_found = round(len(found) / len(faces), 3)
            if found:
                m.face_cx = round(float(np.mean([f.cx for f in found])), 3)
                m.face_cy = round(float(np.mean([f.cy for f in found])), 3)
                m.face_size = round(float(np.mean([f.h for f in found])), 3)
                m.face_shift = round(
                    float(np.hypot(np.std([f.cx for f in found]), np.std([f.cy for f in found]))),
                    4,
                )
                m.face_yaw = round(float(np.mean([abs(f.yaw) for f in found])), 3)
                m.sharpness = round(float(np.mean([f.sharpness for f in found])), 1)
        f0, f1 = self.src.frame_at(start), self.src.frame_at(end)
        if f1 > f0 and self.vis.motion:
            m.motion = round(float(np.mean(self.vis.motion[f0:f1])), 3)
        return m

    def refine(self, w0: int, w1: int) -> tuple[float, float]:
        start, end = loudness.refine_edges(
            self.env, self.words[w0].start, self.words[w1].end, self.thr
        )
        if w0 > 0:
            start = max(start, self.words[w0 - 1].end)
        if w1 + 1 < len(self.words):
            end = min(end, self.words[w1 + 1].start)
        return round(start, 3), round(end, 3)

    def passage_text(self, a: int, b: int) -> str:
        raw = self.script.raw
        return " ".join([raw[a] or self.script.tokens[a]] + [r for r in raw[a + 1 : b + 1] if r])

    # ---- 5. everything ----

    def run(self) -> Detection:
        take_toks, joins = self.build_takes()
        spoken = {self.pos(k) for tk in take_toks for k in tk if self.said(k)}
        n = len(self.script.tokens)
        # before anything is made of it: passages nobody said stop scenes.py
        if len(spoken) < MIN_SCRIPT_SAID * n:
            raise ValueError(
                f"{self.script.path} is not this recording's script, or less than half of it was "
                f"recorded: only {len(spoken)} of its {n} words ({len(spoken) / n:.0%}) were "
                "found in the recording"
            )
        take_toks.sort(key=lambda tk: tk[0])
        passages, members = self.build_groups(
            [{self.pos(k) for k in tk if self.said(k)} for tk in take_toks]
        )
        # A passage ends at the last script word that a take says. Where a take goes on in one
        # breath for the rest of that sentence (build_takes) and nobody says the rest, those words
        # are it, heard otherwise: a name, in every take or in the only one. The scene would end
        # before them.
        for g, ((a, b), nxt) in enumerate(zip(passages, [p[0] for p in passages[1:]] + [n])):
            if b + 1 not in spoken and any(
                self.last_pos(take_toks[i]) == b and not self.said(take_toks[i][-1])
                for i in members[g]
            ):
                passages[g] = (
                    a,
                    min(
                        next(s.tokens[1] for s in self.script.sentences if b <= s.tokens[1]),
                        nxt - 1,
                    ),
                )
        group_ids = [f"G{g + 1:02d}" for g in range(len(passages))]
        take_ids = [f"T{i + 1:02d}" for i in range(len(take_toks))]
        groups_of: dict[int, list[int]] = {}
        for g, mem in enumerate(members):
            for i in mem:
                groups_of.setdefault(i, []).append(g)

        sent_of = {}
        for s in self.script.sentences:
            for p in range(s.tokens[0], s.tokens[1] + 1):
                sent_of[p] = s.id
        para_of = {}
        for para in self.script.paragraphs:
            for p in range(para.tokens[0], para.tokens[1] + 1):
                para_of[p] = para.id

        # tag alignment tokens with their take (words inside a take's span included)
        spans = []
        for i, tk in enumerate(take_toks):
            w0, w1 = self.al[tk[0]].word, self.wl_idx(tk[-1])
            spans.append((w0, w1))
            for k, t in enumerate(self.al):
                if w0 <= t.word <= w1:
                    self.al[k] = t.model_copy(update={"take": take_ids[i]})

        repairs_in = [0] * len(take_toks)
        for j in joins:
            if j["delta"] < 0:
                i = next(
                    i for i, (w0, w1) in enumerate(spans) if w0 <= self.al[j["k0"]].word <= w1
                )
                repairs_in[i] += 1

        takes: list[Take] = []
        for i, tk in enumerate(take_toks):
            w0, w1 = spans[i]
            start, end = self.refine(w0, w1)
            gs = groups_of[i]
            positions = set().union(*(range(passages[g][0], passages[g][1] + 1) for g in gs))
            m = self.take_metrics(tk, w0, w1, start, end, positions, repairs_in[i])
            said_pos = [self.pos(k) for k in tk if self.said(k)]
            segs: list[TakeSegment] = []
            for s in self.script.sentences:
                ks = [k for k in tk if self.said(k) and s.tokens[0] <= self.pos(k) <= s.tokens[1]]
                if ks:
                    cov = len({self.pos(k) for k in ks}) / (s.tokens[1] - s.tokens[0] + 1)
                    segs.append(
                        TakeSegment(
                            sentence=s.id,
                            start=self.w(ks[0]).start,
                            end=self.wl(ks[-1]).end,
                            words=(self.al[ks[0]].word, self.wl_idx(ks[-1])),
                            coverage=round(cov, 3),
                        )
                    )
            takes.append(
                Take(
                    id=take_ids[i],
                    kind="partial",
                    start=start,
                    end=end,
                    asr_start=self.words[w0].start,
                    asr_end=self.words[w1].end,
                    start_frame=self.src.frame_at(start),
                    end_frame=self.src.frame_at(end),
                    words=(w0, w1),
                    script_tokens=(min(said_pos), max(said_pos)),
                    groups=[group_ids[g] for g in gs],
                    paragraphs=sorted({para_of[p] for p in said_pos}, key=lambda x: int(x[1:])),
                    segments=segs,
                    text=" ".join(w.text for w in self.words[w0 : w1 + 1]),
                    metrics=m,
                )
            )

        # kinds: complete / partial / false start (relative to the take's passages)
        for i, take in enumerate(takes):
            a = min(passages[g][0] for g in groups_of[i])
            b = max(passages[g][1] for g in groups_of[i])
            lo, hi = take.script_tokens
            m = take.metrics
            after = takes[i + 1] if i + 1 < len(takes) else None
            if m.coverage >= COMPLETE and lo <= a + 2 and hi >= b - 2:
                take.kind = "complete"
            elif m.coverage < 0.5 and after and set(after.groups) & set(take.groups):
                take.kind = "false_start"
            if take.kind != "complete":
                missing_tail = b - hi
                take.flags.append(
                    f"stops {missing_tail} word(s) before the passage end"
                    if missing_tail > 2
                    else f"coverage {m.coverage:.0%}"
                )
            if m.repairs:
                take.flags.append(f"{m.repairs} in-take repair(s)")
            if m.interruptions:
                take.flags.append(f"{m.interruptions} off-script interjection(s)")
            for c in self.cuts_in(take.start, take.end):
                take.flags.append(f"camera cut inside the take at {c:.2f}s")
            if m.longest_pause_s >= 1.0:
                take.flags.append(f"pause {m.longest_pause_s:.1f}s")

        groups: list[TakeGroup] = []
        for g, (a, b) in enumerate(passages):
            # per take: words, tokens in them (no interjections), said positions, ins runs,
            # deletions
            rows = []
            for i in members[g]:
                all_said = [k for k in take_toks[i] if self.said(k)]
                said = self.part(all_said, a, b)
                if not said:
                    continue
                w0, w1 = self.al[said[0]].word, self.wl_idx(said[-1])
                if self.al[take_toks[i][0]].op == "ins" and said[0] == all_said[0]:
                    w0 = self.al[take_toks[i][0]].word  # keep the lead-in
                tail = ""
                if said[-1] == all_said[-1] and self.pos(said[-1]) < b:
                    # words after the last recognised one may be the missing end
                    t_end = takes[i].words[1]
                    if t_end > w1:
                        tail = " ".join(w.text for w in self.words[w1 + 1 : t_end + 1])
                        w1 = t_end
                rng = [k for k, t in enumerate(self.al) if w0 <= t.word <= w1 and t.op != "off"]
                pos_set = {self.pos(k) for k in said}
                deleted = {p for p in range(min(pos_set), max(pos_set) + 1) if p not in pos_set}
                runs: list[list[int]] = []
                for k in rng:
                    if self.al[k].op == "ins":
                        if runs and runs[-1][-1] == k - 1:
                            runs[-1].append(k)
                        else:
                            runs.append([k])
                extra = [" ".join(self.al[k].token for k in r) for r in runs]
                rows.append((i, w0, w1, rng, pos_set, extra, runs, deleted, tail))
            # Deviations every complete take shares are how the presenter delivers this passage (a
            # script change, or a word the ASR always hears differently), not a mistake of one
            # take.
            full = [r for r in rows if takes[r[0]].kind == "complete"]
            shared_extra = (
                set.intersection(*(set(r[5]) for r in full)) if len(full) >= 2 else set()
            )
            shared_del = set.intersection(*(r[7] for r in full)) if len(full) >= 2 else set()
            gflags = [
                f"every complete take adds '{x}' (not in the script)" for x in sorted(shared_extra)
            ]
            gflags += [
                f"every complete take leaves out '{self.script.tokens[p]}'"
                for p in sorted(shared_del)
            ]
            cands: list[Candidate] = []
            for i, w0, w1, rng, pos_set, extra, runs, deleted, tail in rows:
                ops = [self.al[k].op for k in rng]
                good = ops.count("match") + ops.count("near")
                bad = ops.count("sub") + ops.count("ins") + len(deleted)
                own_bad = (
                    bad
                    - sum(len(r) for r, x in zip(runs, extra) if x in shared_extra)
                    - len(deleted & shared_del)
                )
                flags = []
                missing = [self.script.tokens[p] for p in range(a, b + 1) if p not in pos_set]
                if missing:
                    flags.append(
                        "missing: " + " ".join(missing[:8]) + (" …" if len(missing) > 8 else "")
                    )
                if extra:
                    flags.append("extra: " + ", ".join(extra))
                if tail:
                    end_missing = " ".join(self.script.tokens[max(pos_set) + 1 : b + 1])
                    flags.append(
                        f"ends with unrecognised '{tail}' (kept: may be the missing "
                        f"'{end_missing}')"
                    )
                if good / max(1, good + own_bad) < 0.75:
                    flags.append(
                        f"wording differs from script (fidelity {good / max(1, good + bad):.0%})"
                    )
                cands.append(
                    Candidate(
                        # the take's refined edges where they coincide
                        take=take_ids[i],
                        words=(w0, w1),
                        start=takes[i].start if w0 == takes[i].words[0] else self.words[w0].start,
                        end=takes[i].end if w1 == takes[i].words[1] else self.words[w1].end,
                        text=" ".join(w.text for w in self.words[w0 : w1 + 1]),
                        coverage=round(len(pos_set) / (b - a + 1), 3),
                        fidelity=round(good / max(1, good + bad), 3),
                        flags=flags,
                    )
                )
            cands.sort(key=lambda c: c.start)
            sents = sorted(
                {sent_of[p] for p in range(a, b + 1)},
                key=lambda s: [int(x[1:]) for x in s.split(".")],
            )
            paras = sorted({para_of[p] for p in range(a, b + 1)}, key=lambda s: int(s[1:]))
            groups.append(
                TakeGroup(
                    id=group_ids[g],
                    script_tokens=(a, b),
                    paragraphs=paras,
                    sentences=sents,
                    script_text=self.passage_text(a, b),
                    candidates=cands,
                    best=None,
                    margin=None,
                    flags=gflags,
                )
            )

        boundaries = self.boundaries(takes, take_toks, joins, passages, groups_of, group_ids)
        segments = self.speech_segments()
        off = self.off_script()
        review = self.review(takes, groups, boundaries, passages)
        return Detection(
            take_gap_s=self.gap,
            take_gap_source=self.gap_source,
            alignment=self.al,
            takes=takes,
            groups=groups,
            boundaries=boundaries,
            speech_segments=segments,
            off_script=off,
            review=review,
        )

    # ---- 6. boundaries ----

    def boundaries(
        self,
        takes: list[Take],
        take_toks: list[list[int]],
        joins: list[dict],
        passages: list[tuple[int, int]],
        groups_of: dict[int, list[int]],
        group_ids: list[str],
    ) -> list[Boundary]:
        out: list[Boundary] = []
        review_below = self.settings.review_below
        # take boundaries
        for i in range(len(takes) - 1):
            a, b = takes[i], takes[i + 1]
            k0, k1 = take_toks[i][-1], take_toks[i + 1][0]
            first_said = next(k for k in take_toks[i + 1] if self.said(k))
            sil = self.pause(k0, k1)
            offs = self.offs_between(k0, k1)
            delta = self.pos(first_said) - (a.script_tokens[1] + 1)
            brk = self.script.breaks[self.pos(first_said)]
            fa, fb = self.face_near(a.end), self.face_near(b.start)
            shift = (
                float(np.hypot(fb.cx - fa.cx, fb.cy - fa.cy))
                if fa and fb and fa.found and fb.found
                else 0.0
            )
            cut = bool(self.cuts_in(a.asr_end, b.asr_start))
            p = self.boundary_p(delta, sil, int(self.offs_isolated(offs)), brk, shift, cut)
            same_group = bool(set(a.groups) & set(b.groups))
            subtype = (
                "retake" if same_group else "next_passage" if delta >= 0 else "earlier_passage"
            )
            if (
                delta > 0
                and not same_group
                and passages[groups_of[i + 1][0]][0] > a.script_tokens[1] + 1
            ):
                subtype = "skip_ahead"
            f0, f1 = self.src.frame_at(a.end), self.src.frame_at(b.start)
            motion = float(np.mean(self.vis.motion[f0:f1])) if f1 > f0 and self.vis.motion else 0.0
            out.append(
                Boundary(
                    kind="take",
                    subtype=subtype,
                    start=a.end,
                    end=max(a.end, b.start),
                    frame=self.src.frame_at((a.end + max(a.end, b.start)) / 2),
                    confidence=round(p, 3),
                    before=a.id,
                    after=b.id,
                    needs_review=p < review_below,
                    evidence={
                        "pause_s": round(sil, 2),
                        "gap_s": round(b.asr_start - a.asr_end, 2),
                        "silence_s": round(self.silence(a.asr_end, b.asr_start), 2),
                        "script_jump": delta,
                        "break_at_restart": ["none", "phrase", "sentence", "paragraph"][brk],
                        "offscript_between": " ".join(self.al[k].token for k in offs) or None,
                        "camera_cut": cut,
                        "face_shift": round(shift, 3),
                        "gap_motion": round(motion, 2),
                        "take_gap_s": self.gap,
                    },
                )
            )
        # in-take joins that were *not* made into take boundaries (repairs, long pauses)
        for j in joins:
            k0, k1 = j["k0"], j["k1"]
            t0, t1 = self.wl(k0).end, self.w(k1).start
            p = self.boundary_p(j["delta"], j["silence"], j["remark"], j["brk"], 0.0)
            conf = 1 - p
            out.append(
                Boundary(
                    kind="speech",
                    subtype="repair" if j["delta"] < 0 else "continuation",
                    start=t0,
                    end=max(t0, t1),
                    frame=self.src.frame_at((t0 + max(t0, t1)) / 2),
                    confidence=round(conf, 3),
                    before=self.al[k0].take,
                    after=self.al[k1].take,
                    needs_review=conf < review_below,
                    evidence={
                        "pause_s": round(j["silence"], 2),
                        "script_jump": j["delta"],
                        "offscript_words": j["offs"],
                        "note": "kept inside one take",
                    },
                )
            )
        # pauses (speech boundaries)
        take_of_word = {}
        for t in takes:
            for wi in range(t.words[0], t.words[1] + 1):
                take_of_word[wi] = t.id
        for w0, w1 in zip(self.words, self.words[1:]):
            if w1.start - w0.end >= self.settings.min_pause_s:
                sil = self.silence(w0.end, w1.start)
                inside = (
                    take_of_word.get(w0.i)
                    if take_of_word.get(w0.i) == take_of_word.get(w1.i)
                    else None
                )
                out.append(
                    Boundary(
                        kind="speech",
                        subtype="pause",
                        start=w0.end,
                        end=w1.start,
                        frame=self.src.frame_at((w0.end + w1.start) / 2),
                        confidence=1.0 if sil >= 0.5 * self.settings.min_pause_s else 0.7,
                        before=take_of_word.get(w0.i),
                        after=take_of_word.get(w1.i),
                        evidence={"silence_s": round(sil, 2), "inside_take": inside},
                    )
                )
        # script boundaries realised inside takes
        sent_para = {s.id: s.paragraph for s in self.script.sentences}
        for t in takes:
            for s0, s1 in zip(t.segments, t.segments[1:]):
                q0 = self.words[s0.words[1]]
                q1 = self.words[s1.words[0]]
                out.append(
                    Boundary(
                        kind="script",
                        subtype="paragraph"
                        if sent_para[s0.sentence] != sent_para[s1.sentence]
                        else "sentence",
                        start=q0.end,
                        end=max(q0.end, q1.start),
                        frame=self.src.frame_at((q0.end + q1.start) / 2),
                        confidence=round(min(s0.coverage, s1.coverage), 3),
                        before=s0.sentence,
                        after=s1.sentence,
                        evidence={"take": t.id},
                    )
                )
        # physical shot boundaries
        for sh in self.vis.shots[1:]:
            out.append(
                Boundary(
                    kind="shot",
                    subtype="cut",
                    start=sh.start,
                    end=sh.start,
                    frame=sh.start_frame,
                    confidence=1.0,
                    before=None,
                    after=sh.id,
                    evidence={"detector": self.vis.shot_detector},
                )
            )
        out.sort(key=lambda x: (x.start, x.kind))
        return out

    # ---- 7. speech segments, off-script speech, review ----

    def speech_segments(self) -> list[SpeechSegment]:
        segs: list[list[Word]] = []
        for w in self.words:
            if segs and w.start - segs[-1][-1].end < self.settings.min_pause_s:
                segs[-1].append(w)
            else:
                segs.append([w])
        return [
            SpeechSegment(
                id=f"U{n + 1:03d}",
                start=s[0].start,
                end=s[-1].end,
                words=(s[0].i, s[-1].i),
                text=" ".join(w.text for w in s),
            )
            for n, s in enumerate(segs)
        ]

    def off_script(self) -> list[OffScript]:
        groups: list[list[int]] = []
        for k, t in enumerate(self.al):
            if t.op != "off":
                continue
            if groups and (
                self.al[groups[-1][-1]].word == t.word
                or (
                    t.word == self.al[groups[-1][-1]].word + 1
                    and self.words[t.word].start - self.words[self.al[groups[-1][-1]].word].end
                    < 1.0
                )
            ):
                groups[-1].append(k)
            else:
                groups.append([k])
        out = []
        for g in groups:
            w0, w1 = self.al[g[0]].word, self.al[g[-1]].word
            ws = self.words[w0 : w1 + 1]
            out.append(
                OffScript(
                    start=ws[0].start,
                    end=ws[-1].end,
                    words=(w0, w1),
                    text=" ".join(w.text for w in ws),
                    conf=round(float(np.mean([w.conf for w in ws])), 3),
                    inside=self.al[g[0]].take,
                )
            )
        return out

    def review(
        self,
        takes: list[Take],
        groups: list[TakeGroup],
        boundaries: list[Boundary],
        passages: list[tuple[int, int]],
    ) -> list[ReviewItem]:
        items: list[ReviewItem] = []
        for b in boundaries:
            if b.needs_review:
                items.append(
                    ReviewItem(
                        ref=f"{b.kind}:{b.subtype}:{b.before}->{b.after}",
                        time=b.start,
                        reason=f"low-confidence {b.kind} boundary decision ({b.confidence:.2f})",
                    )
                )
        for g in groups:
            complete = [c for c in g.candidates if c.coverage >= COMPLETE]
            if not complete:
                items.append(
                    ReviewItem(
                        ref=g.id,
                        time=g.candidates[0].start if g.candidates else 0.0,
                        reason=f"no complete take of passage {g.id} ({', '.join(g.sentences)})",
                    )
                )
        said_anywhere = {t.script_token for t in self.al if t.op in SAID and t.take is not None}
        missing = [p for p in range(len(self.script.tokens)) if p not in said_anywhere]
        for p in missing:
            if p - 1 in missing:
                continue
            q = p
            while q + 1 in missing:
                q += 1
            sid = next(s.id for s in self.script.sentences if s.tokens[0] <= p <= s.tokens[1])
            items.append(
                ReviewItem(
                    ref=sid,
                    time=0.0,
                    reason=f"never said in any take: '{self.passage_text(p, q)}' ({sid})",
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
        items.sort(key=lambda r: r.time)
        return items


def build(
    script: Script,
    words: list[Word],
    al: list[AlignedToken],
    env: np.ndarray,
    aud: AudioAnalysis,
    src: Source,
    vis: VisualAnalysis,
    settings: Settings,
) -> Detection:
    """Find the takes, their passages and their boundaries in what was heard."""
    return _Builder(script, words, al, env, aud, src, vis, settings).run()
