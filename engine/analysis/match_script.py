"""Transcript ↔ script alignment that understands retakes.

One Viterbi pass over the whole transcript gives every spoken token exactly one role:
  match / near / sub  the token realises a script token (near = ASR slip, sub = different word)
  ins                 an extra word inside a pass through the script ("of course", "um")
  off                 off-script speech: retake chatter, asides, another language
A pass through the script (a "run") may start at any script token. Starting one costs a
penalty that is smaller at paragraph/sentence/phrase starts and after a pause, plus a
little for distance, so restarts, false starts and skips are modelled explicitly, instead
of searching for each sentence independently (which lets two sentences claim the same
words, or lets similar wording merge two takes).

Fuzzy word similarity (character-level) tolerates ASR slips and accents; it only scores word pairs,
so it never decides *where* a boundary is: timing comes from the words.

One correction after the pass. Two misheard words before a pause score worse as substitutions than
as off-script words with a new run after the pause, so a take would lose script words that were
said ("when you put out the eyes lop, [pause] I don't blame": "AI slop" missing, "eyes lop"
captioned as heard). Where a run carries on a few script tokens further after such words, there are
at least as many words as tokens skipped, and the two sound alike (BRIDGE), the words are those
tokens, substituted, and the run is one. Words that do not sound like what the script has there
("five questions is what" for "five without sweating") stay off-script.

The same where a run ends inside a sentence: the words said in one breath with it are the rest of
that sentence where they sound like it ("such as with art." for "such a sweetheart."). As
off-script words, the take lost its last words and its captions read "such as". A token heard as
two words ("with art") is one token of both, as "chat gpt" is.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import combinations

import numpy as np

from engine.language import filler, minor
from engine.script import amounts, normalize
from shared import AlignedToken, Script, Word

# ---- scores (log-likelihood-like; positive = evidence for the alignment) ----
MATCH, NEAR, WEAK, SUB = 2.0, 1.0, 0.0, -1.5
INS, INS_FILLER = -1.0, -0.2
DEL = -1.0  # per skipped script token (scaled by its weight)
MAX_SKIP = 6  # longer omissions must start a new run
OFF, OFF_FILLER = -0.6, -0.1
START = -3.0  # opening a run…
BREAK_BONUS = (0.0, 0.5, 1.0, 1.5)  # …is cheaper at a phrase / sentence / paragraph start
PAUSE_BONUS, PAUSE_S = 1.0, 0.3  # …and after a pause
RESUME = -1.0  # continuing at the next script token after off-script words
DISTANCE = 1.0  # extra cost for a jump across the whole script (tie-breaker only)
# from this likeness on (similarity), a word can be the other one, misheard
MISHEARD = 0.55
# from this likeness of their consonants on, words between two stretches of a run are the script's,
# misheard
BRIDGE = 0.7

NEG = -1e9
ADV, FROM_INS, RESUMED, JUMP, SKIP0 = 0, 1, 2, 3, 10


@lru_cache(maxsize=200_000)
def similarity(a: str, b: str) -> float:
    """How alike two words are, from 0 to 1. A short one is the same or not alike at all."""
    if a == b:
        return 1.0
    if min(len(a), len(b)) <= 3:
        return 0.0  # short words: exact or nothing ("no" vs "not")
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def emission(script_tok: str, spoken_tok: str, weight: float) -> float:
    """What the alignment gains when it pairs these two words.

    Less than nothing when they differ.
    """
    s = similarity(script_tok, spoken_tok)
    if s == 1.0:
        return MATCH * weight
    if s >= 0.8:
        return NEAR * weight
    if s >= MISHEARD:
        return WEAK  # mangled name ("entrophic" for "anthropics"): neutral, context decides
    return SUB


# the pairings of a word that was said, as `op_name` calls them
SAID = ("match", "near", "sub")


def op_name(script_tok: str, spoken_tok: str) -> str:
    """How the pairing of two words is called in an AlignedToken (`op`)."""
    s = similarity(script_tok, spoken_tok)
    return "match" if s == 1.0 else "near" if s >= MISHEARD else "sub"


_VOICELESS = str.maketrans("bdgvzcq", "ptkfskk")


def _sound(*toks: str) -> str:
    """The consonants of words that run together, a voiced one as its voiceless twin.

    "eyes lop" and "ai slop" are both "slp".
    """
    # ponytail: letters stand in for sounds, so a soft c, an x and a word of vowels alone ("ai")
    # say nothing here. A pronouncing dictionary, if this pairs words it should not or misses ones
    # it should.
    return re.sub(
        "[aeiouyhw]",
        "",
        re.sub(r"(.)\1+", r"\1", "".join(toks).replace("ph", "f").translate(_VOICELESS)),
    )


def _alike(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def spoken_tokens(words: list[Word], vocab: set[str]) -> list[tuple[str, int, int]]:
    """The words heard as (token, first word, last word), cut as the script cuts them.

    "chat gpt" becomes "chatgpt" (one token that spans two words), and "pretraining" becomes "pre"
    "training".
    """
    raw = [
        (tok, w.i)
        for w, said in zip(words, amounts([w.text for w in words]))
        for tok in normalize(said)
    ]
    out: list[tuple[str, int, int]] = []
    k = 0
    while k < len(raw):
        tok, wi = raw[k]
        if tok not in vocab:
            if k + 1 < len(raw) and len(tok + raw[k + 1][0]) >= 5 and tok + raw[k + 1][0] in vocab:
                out.append((tok + raw[k + 1][0], wi, raw[k + 1][1]))
                k += 2
                continue
            cut = next(
                (c for c in range(3, len(tok) - 2) if tok[:c] in vocab and tok[c:] in vocab), None
            )
            if cut is not None:
                out += [(tok[:cut], wi, wi), (tok[cut:], wi, wi)]
                k += 1
                continue
        out.append((tok, wi, wi))
        k += 1
    return out


def _jump_sources(v: np.ndarray, c: float) -> np.ndarray:
    """out[j] = max_i v[i] - c*|j - i| for j < len(v) - 1 (an L1 distance transform)."""
    idx = np.arange(len(v), dtype=np.float64)
    fwd = np.maximum.accumulate(v + c * idx) - c * idx
    bwd = (np.maximum.accumulate((v - c * idx)[::-1])[::-1]) + c * idx
    return np.maximum(fwd, bwd)[:-1]


def align(script: Script, words: list[Word]) -> list[AlignedToken]:
    """Pair each word heard with a word of the script, or with none."""
    S = script.tokens
    M = len(S)
    weight = np.array([0.5 if minor(t) else 1.0 for t in S])
    cum_w = np.concatenate([[0.0], np.cumsum(weight)])
    brk = np.array([BREAK_BONUS[b] for b in script.breaks])
    toks = spoken_tokens(words, set(S))
    T = len(toks)
    if T == 0:
        return []
    word_end = {w.i: w.end for w in words}
    word_start = {w.i: w.start for w in words}
    pause = np.zeros(T)
    for t in range(1, T):
        if toks[t][1] != toks[t - 1][2]:
            pause[t] = word_start[toks[t][1]] - word_end[toks[t - 1][2]]
    pause[0] = 99.0

    cache: dict[str, np.ndarray] = {}
    c = DISTANCE / max(1, M)

    Mx = np.full((T, M), NEG)
    Ix = np.full((T, M), NEG)
    Ox = np.full((T, M), NEG)
    Ostart = np.zeros(T)
    bpM = np.zeros((T, M), np.int16)
    bpI = np.zeros((T, M), np.int8)
    bpO = np.zeros((T, M), np.int8)
    Sbest = np.full((T, M), NEG)  # best of M/I/O per position, for jumps
    Sarg = np.zeros((T, M), np.int8)
    idx = np.arange(M)

    for t, (tok, _, _) in enumerate(toks):
        if tok not in cache:
            cache[tok] = np.array([emission(S[j], tok, weight[j]) for j in range(M)])
        emit = cache[tok]
        off_cost, ins_cost = (OFF_FILLER, INS_FILLER) if filler(tok) else (OFF, INS)
        start_cost = START + brk + (PAUSE_BONUS if pause[t] >= PAUSE_S else 0.0)

        prev_start = Ostart[t - 1] if t else 0.0
        if t == 0:
            Mp = Ip = Op = Sp = np.full(M, NEG)
        else:
            Mp, Ip, Op, Sp = Mx[t - 1], Ix[t - 1], Ox[t - 1], Sbest[t - 1]
        jump = _jump_sources(np.concatenate([[prev_start], Sp]), c) + start_cost

        best = jump.copy()
        arg = np.full(M, JUMP, np.int16)
        candidates = [
            (np.concatenate([[NEG], Mp[:-1]]), ADV),
            (np.concatenate([[NEG], Ip[:-1]]), FROM_INS),
            (np.concatenate([[NEG], Op[:-1] + RESUME]), RESUMED),
        ]
        for k in range(2, MAX_SKIP + 2):
            if k > M - 1:
                break
            deleted = cum_w[idx] - cum_w[np.maximum(idx - k + 1, 0)]
            src = np.concatenate([np.full(k, NEG), Mp[:-k]]) + DEL * deleted
            candidates.append((src, SKIP0 + k))
        for val, code in candidates:
            better = val > best
            best = np.where(better, val, best)
            arg = np.where(better, code, arg)
        Mx[t] = emit + best
        bpM[t] = arg

        from_m = Mp >= Ip
        Ix[t] = ins_cost + np.where(from_m, Mp, Ip)
        bpI[t] = np.where(from_m, 0, 1)

        stack = np.stack([Mp, Ip, Op])
        Ox[t] = off_cost + stack.max(axis=0)
        bpO[t] = stack.argmax(axis=0)
        Ostart[t] = prev_start + off_cost

        stack = np.stack([Mx[t], Ix[t], Ox[t]])
        Sbest[t] = stack.max(axis=0)
        Sarg[t] = stack.argmax(axis=0)

    # ---- backtrace ----
    finals = [(float(Sbest[T - 1].max()), "S"), (float(Ostart[T - 1]), "start")]
    state: tuple[str, int]
    if finals[0][0] >= finals[1][0]:
        j = int(Sbest[T - 1].argmax())
        state = ("MIO"[Sarg[T - 1, j]], j)
    else:
        state = ("start", -1)
    path: list[tuple[str, int, int]] = []  # (state, script index, transition code for M)
    for t in range(T - 1, -1, -1):
        kind, j = state
        if kind == "start":
            path.append(("O", -1, -1))
            state = ("start", -1)
            continue
        if kind == "M":
            code = int(bpM[t, j])
            path.append(("M", j, code))
            if t == 0:
                break
            if code == ADV:
                state = ("M", j - 1)
            elif code == FROM_INS:
                state = ("I", j - 1)
            elif code == RESUMED:
                state = ("O", j - 1)
            elif code >= SKIP0:
                state = ("M", j - (code - SKIP0))
            else:  # JUMP: recover the best source
                v = np.concatenate([[Ostart[t - 1]], Sbest[t - 1]])
                i = int(np.argmax(v - c * np.abs(j - np.arange(len(v)))))
                state = ("start", -1) if i == 0 else ("MIO"[Sarg[t - 1, i - 1]], i - 1)
        elif kind == "I":
            path.append(("I", j, -1))
            state = ("M" if bpI[t, j] == 0 else "I", j)
        else:
            path.append(("O", j, -1))
            state = ("MIO"[bpO[t, j]], j)
    path.reverse()

    _bridge(path, toks, pause, script)

    out: list[AlignedToken] = []
    run = -1
    for (tok, wi, wj), (kind, j, code) in zip(toks, path):
        span = {"word": wi, "word_to": wj if wj != wi else None}
        if kind == "M":
            if code in (JUMP, RESUMED) or run < 0:
                run += 1
            out.append(
                AlignedToken(token=tok, **span, op=op_name(S[j], tok), script_token=j, run=run)
            )
        elif kind == "I":
            out.append(AlignedToken(token=tok, **span, op="ins", script_token=j, run=run))
        else:
            out.append(AlignedToken(token=tok, **span, op="off", script_token=None, run=None))
    return out


def _bridge(
    path: list[tuple[str, int, int]],
    toks: list[tuple[str, int, int]],
    pause: np.ndarray,
    script: Script,
) -> None:
    """Read words as misheard, not off-script, where they sound like the script's next ones.

    The module's note says when. A second look at the finished path of `align`: it changes the path
    and the tokens heard, in place.
    """
    S, M, T = script.tokens, len(script.tokens), len(toks)
    # before each new run and at the end; last to first, as words that are one token together
    # shorten the lists after them
    for t1 in reversed(
        [t for t, (kind, _, code) in enumerate(path) if kind == "M" and code == JUMP] + [T]
    ):
        t0 = t1
        # the off-script words before it, after a run
        while t0 and path[t0 - 1][0] == "O" and path[t0 - 1][1] >= 0:
            t0 -= 1
        if t0 in (0, t1) or path[t0 - 1][0] == "O":
            continue
        j0, end = path[t0][1], t1  # said where the run stood at j0
        k = (path[t1][1] if t1 < T else -1) - j0 - 1  # the script tokens that the new run skips
        on = 1 <= k <= MAX_SKIP  # the run carries on after them
        if not on:  # it ends there: the words in one breath with it, and the rest of its sentence
            # ponytail: only up to the sentence's end, so words misheard where a take breaks off
            # inside one stay as heard
            end = next((t for t in range(t0 + 1, t1) if pause[t] >= PAUSE_S), t1)
            k = next((j for j in range(j0 + 1, M) if script.breaks[j] >= 2), M) - j0 - 1
        n = end - t0  # so many words
        if not (1 <= k <= n <= 2 * k + 1 and k <= MAX_SKIP):
            continue
        said, skipped = [toks[t][0] for t in range(t0, end)], S[j0 + 1 : j0 + 1 + k]
        a, b = _sound(*said), _sound(*skipped)
        if not (a and b) or _alike(a, b) < BRIDGE:
            continue
        # the words in a row that sound most like them; the fewest and the latest on a tie: an
        # article heard before them comes first
        lo, hi = max(
            ((x, y) for x in range(n) for y in range(x + k, n + 1)),
            key=lambda w: (_alike(_sound(*said[w[0] : w[1]]), b), w[0] - w[1], w[0]),
        )
        # a token is one of them or several: the split that sounds most like the tokens ("as | with
        # art" for "a sweetheart")
        cut = max(
            combinations(range(lo + 1, hi), k - 1),
            key=lambda c: sum(
                _alike(_sound(*said[x:y]), _sound(s))
                for x, y, s in zip((lo, *c), (*c, hi), skipped)
            ),
        )
        edges = (lo, *cut, hi)
        if on:
            path[t1] = ("M", path[t1][1], ADV)  # the same run carries on
        toks[t0:end] = (
            toks[t0 : t0 + lo]
            + [
                ("".join(said[x:y]), toks[t0 + x][1], toks[t0 + y - 1][2])
                for x, y in zip(edges, edges[1:])
            ]
            + toks[t0 + hi : end]
        )
        path[t0:end] = (
            [("I", j0, -1)] * lo
            + [("M", j0 + 1 + i, ADV) for i in range(k)]
            + [("I", j0 + k, -1)] * (n - hi)
        )
