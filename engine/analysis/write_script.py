"""The script made from the recording, when none was given: what was said, each passage once.

A presenter says a passage until one attempt is right, so the transcript holds it several times,
with remarks in between.

1. pieces
    The words cut at the recogniser's sentence ends, at pauses of gap_s, and wherever another piece
    begins: somebody who breaks off and begins again makes no full stop.
2. lines
    Pieces that say the same: one line of the script, however often it was said.
3. attempts
    Pieces in a row, up to a pause of gap_s or a line that this attempt has already said.
4. passages
    The lines in the order they were first said, each taken from the last attempt that says it in
    full, with the next ones that are taken from there too, as they stand there. What reads as a
    remark is no passage.
5. what was left out
    Each line stands in the script or in this list, with each of its words. So a remark is listed,
    and an attempt with a word that the one in the script lacks, beside that passage. Each is a
    [direction] with its time: nothing is dropped silently, and without its brackets it is part of
    the script.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import groupby, takewhile

from engine import language
from engine.script import ends_sentence, normalize
from shared import Word

from .match_script import similarity

HEAD = "<!-- Generated from the recording by reel analyze: names and punctuation are as heard. -->"
NO_SPEECH = (
    "No sentence was said clearly enough to make a script from. Give a script, and run it again."
)

# ponytail: fixed numbers, tuned on two recordings of one presenter (README.md, Accuracy)
# two pieces say the same: this share of the shorter one's words, and at least this many. As many
# words, the same as at the beginning of another piece, begin a new one
SAME, SAME_MIN = 0.7, 3
FULL = 0.85  # what says this share of something says all of it
SHORT = 3  # words: a piece this short says nothing by itself
BREATH_S = 0.5  # a pause from which words stand apart, as IN_FLOW_S in attempts.py
# words: the longest remark, in English and in the other languages. Those say as much in fewer
# words, most of them having no articles
REMARK, REMARK_OTHER = 15, 10
AFTER_S = 1.0  # a sentence this soon after the last attempt at what comes before it belongs to it
SCRIPT_MIN = 5  # words: less is no script


@dataclass
class _Piece:
    a: int  # its first and last word
    b: int
    tokens: list[str]
    # its number: a new one at a pause of gap_s, or of BREATH_S after a sentence end
    utterance: int
    line: int = -1


@dataclass(eq=False)
class _Attempt:
    pieces: list[_Piece] = field(default_factory=list)

    def around(self, line: int, lines: set[int]) -> list[_Piece]:
        """The pieces in a row that say one of these lines, where this line is among them."""
        runs = [list(run) for _, run in groupby(self.pieces, lambda p: p.line in lines)]
        return next(run for run in runs if any(p.line == line for p in run))

    @property
    def lines(self) -> set[int]:
        return {p.line for p in self.pieces}

    @property
    def size(self) -> int:
        return sum(len(p.tokens) for p in self.pieces)


def _same(a: list[str], b: list[str]) -> bool:
    """Two words in a row among them: a "this" here and a "was" there are in every sentence."""
    shorter = min(len(a), len(b))
    runs = [m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()]
    return max(runs) > 1 and sum(runs) >= max(min(SAME_MIN, shorter), SAME * shorter)


def _pairs(tokens: list[str]) -> set[tuple[str, str]]:
    """What is said, by two words in a row: a "the" is in every sentence, and twice in many."""
    return set(zip(tokens, tokens[1:]))


def _pieces(words: list[Word], gap_s: float) -> list[_Piece]:
    # a word heard a little differently ("wedding", "weddings") counts as the first one like it
    seen: dict[str, str] = {}

    def like(t: str) -> str:
        if t not in seen:
            seen[t] = next((s for s in seen.values() if similarity(s, t) >= 0.8), t)
        return seen[t]

    said = [[like(t) for t in normalize(w.text)] for w in words]
    pauses = [b.start - a.end for a, b in zip(words, words[1:])] + [gap_s]

    def tokens(start: int, end: int) -> list[str]:
        return [t for word in said[start:end] for t in word]

    def first(start: int) -> tuple[str, ...]:
        return tuple(tokens(start, start + SAME_MIN)[:SAME_MIN])

    stops = {i for i, w in enumerate(words) if ends_sentence(w.text) or pauses[i] >= gap_s}
    beginnings = {first(0), *(first(i + 1) for i in stops)}
    out: list[_Piece] = []
    start = utterance = 0
    for i, (word, pause) in enumerate(zip(words, pauses)):
        # one or two words before a beginning belong to it: a "So" that only one attempt has
        if i in stops or i + 1 - start >= SAME_MIN and first(i + 1) in beginnings:
            out.append(_Piece(start, i, tokens(start, i + 1), utterance))
            start = i + 1
            utterance += pause >= (BREATH_S if ends_sentence(word.text) else gap_s)
    return out


def _again(earlier: _Piece, later: _Piece) -> bool:
    """The later piece says the same as a new attempt.

    Two sentences in one breath are no retake, however alike ("Nobody owns the plan. Nobody reads
    the plan."), unless the second one says all of the first. Two words are said again on purpose
    ("It works. It works every time.").
    """
    if earlier.utterance == later.utterance:
        its = _pairs(earlier.tokens)
        if len(earlier.tokens) < SAME_MIN or len(its & _pairs(later.tokens)) < FULL * len(its):
            return False
    return _same(earlier.tokens, later.tokens)


def _find_lines(pieces: list[_Piece]) -> None:
    """Numbers the pieces' lines.

    A piece may say what two others say, so whatever matches is joined. But two words are in many
    sentences ("And then"): they belong to one line, and join no two.
    """
    line = list(range(len(pieces)))

    def joins(at: int) -> bool:
        return len(pieces[at].tokens) >= SAME_MIN or line.count(line[at]) == 1

    # ponytail: each piece with each other, 5 s for an hour of speech. If that gets too slow,
    # compare only those with two words in a row in common
    for i, p in enumerate(pieces):
        for j in range(i - 1, -1, -1):
            if line[i] != line[j] and joins(i) and joins(j) and _again(pieces[j], p):
                line = [line[j] if x == line[i] else x for x in line]
    for p, x in zip(pieces, line):
        p.line = x


def _find_attempts(pieces: list[_Piece], words: list[Word], gap_s: float) -> list[_Attempt]:
    out: list[_Attempt] = []
    for p in pieces:
        if (
            not out
            or words[p.a].start - words[p.a - 1].end >= gap_s
            or any(_again(q, p) for q in out[-1].pieces)
        ):
            out.append(_Attempt())
        out[-1].pieces.append(p)
    return out


def _find_remarks(pieces: list[_Piece], attempts: list[_Attempt], words: list[Word]) -> set[int]:
    """The lines that are no part of the script."""
    most = REMARK if language.current == "en" else REMARK_OTHER
    lines = [p.line for p in pieces]
    first, last = {x: lines.index(x) for x in lines}, {x: i for i, x in enumerate(lines)}
    longest = {x: max(len(p.tokens) for p in pieces if p.line == x) for x in first}
    # A remark can be made again and again ("This one was pretty good."): between two lines, and
    # then between two others, all of them longer. Another line has come and gone in the meantime
    # that was never said with it. Who says the video or a part of it once more may come to a
    # sentence after another one, but goes on as before.
    pairs = set(zip(lines, lines[1:]))
    out = {
        x
        for x in first
        if sum(b == x and longest[a] > longest[x] for a, b in pairs) > 1
        and sum(a == x and longest[b] > longest[x] for a, b in pairs) > 1
        and any(
            first[x] < first[y]
            and last[y] < last[x]
            and not any({x, y} <= a.lines for a in attempts)
            for y in first
        )
    }
    again = {x for x in first if first[x] < last[x]} - out  # said again: the script's
    mostly = 2 * sum(len(p.tokens) for p in pieces if p.line in again) >= sum(
        len(p.tokens) for p in pieces
    )

    def tries(line: int, p: _Piece) -> int:
        """How often a line longer than this piece was tried, in other breaths than the piece."""
        return sum(
            longest[line] > len(p.tokens)
            and line in a.lines
            and p.utterance not in {q.utterance for q in a.pieces}
            for a in attempts
        )

    for i, a in enumerate(attempts):
        if not a.lines & again:  # by itself between two pauses
            if a.size <= SHORT or mostly and a.size <= most:
                out |= a.lines
            continue
        # beside a longer line that at least two other attempts say without it
        for k, p in enumerate(a.pieces):
            if p.line in again or len(p.tokens) > most:
                continue
            after = next((q for q in a.pieces[k:] if q.line in again), None)
            before = next((q for q in a.pieces[k::-1] if q.line in again), None)
            leads = after and tries(after.line, p) >= 2
            follows = (
                before
                and tries(before.line, p) >= 2
                and (
                    # it was tried again: "Let's do it again."
                    any(before.line in b.lines for b in attempts[i + 1 :])
                    or words[p.a].start - words[p.a - 1].end >= AFTER_S
                )
            )
            if leads or follows:
                out.add(p.line)
    return out


def _last_in_full(line: int, attempts: list[_Attempt]) -> _Attempt:
    """The last attempt that says all of a line, and not much more.

    All of it: as many different words as any other, or nearly (FULL). In a line of a few words,
    one less is enough, but not the one at the end: who lacks that one broke off. More: one that
    goes back in itself says some of them again ("The whole team just pull The whole team just
    bought…").
    """
    said = {a: [p.tokens for p in a.pieces if p.line == line] for a in attempts if line in a.lines}
    different = {a: len(set().union(*map(_pairs, its))) for a, its in said.items()}
    size = {a: sum(map(len, its)) for a, its in said.items()}
    end = {a: its[-1][-1:] for a, its in said.items()}
    most = max(different.values())
    ends = [end[a] for a in said if different[a] == most]
    whole = [a for a in said if different[a] >= min(FULL * most, most - (end[a] in ends))]
    least = min(size[a] for a in whole)
    return [a for a in whole if min(FULL * size[a], size[a] - 1) <= least][-1]


def _find_left_out(pieces: list[_Piece], script: list[_Piece]) -> list[_Piece]:
    """Each piece has all its words in its line of the script, or in one piece of this list.

    The longest goes first. What was said again in the same words is listed once.
    """
    stands = [{(p.line, t) for p in script for t in p.tokens}]
    out: list[_Piece] = []
    for p in sorted(pieces, key=lambda p: -len(p.tokens)):
        says = {(p.line, t) for t in p.tokens}
        if not any(says <= its for its in stands) and p.tokens not in [q.tokens for q in out]:
            out.append(p)
            stands.append(says)
    return out


def make(words: list[Word], gap_s: float) -> str:
    """The script, as Markdown: a passage a paragraph.

    gap_s: the pause that separates attempts (take_gap_fallback_s). ValueError when there is
    nothing to make one of.
    """
    pieces = _pieces(words, gap_s)
    _find_lines(pieces)
    attempts = _find_attempts(pieces, words, gap_s)
    remarks = _find_remarks(pieces, attempts, words)
    last = {x: _last_in_full(x, attempts) for x in {p.line for p in pieces}}
    done = set(remarks)
    passages: dict[int, list[_Piece]] = {}  # by the word where each was first said
    for p in pieces:
        if p.line in done:
            continue
        attempt = last[p.line]
        # with what was first said after it, up to a line that this attempt lacks
        rest = (q.line for q in pieces if q.line not in done)
        its = takewhile(attempt.lines.__contains__, rest)
        passages[p.a] = attempt.around(p.line, {x for x in its if last[x] is attempt})
        done |= {q.line for q in passages[p.a]}
    script = [p for run in passages.values() for p in run]
    if sum(len(p.tokens) for p in script) < SCRIPT_MIN:
        raise ValueError(NO_SPEECH)

    def text(run: list[_Piece]) -> str:
        return " ".join(w.text for p in run for w in words[p.a : p.b + 1])

    # by its place, and by when it was said: an attempt stands beside the passage of its line
    place = {p.line: a for a, run in passages.items() for p in run}
    paragraphs = [((a, run[0].a), text(run)) for a, run in passages.items()]
    for p in _find_left_out(pieces, script):
        minutes, seconds = divmod(round(words[p.a].start), 60)
        said = text([p]).replace("[", "(").replace("]", ")")
        note = f"[Left out at {minutes}:{seconds:02}: {said}]"
        paragraphs.append(((place.get(p.line, p.a), p.a), note))
    return "\n\n".join([HEAD, *(paragraph for _, paragraph in sorted(paragraphs))]) + "\n"
