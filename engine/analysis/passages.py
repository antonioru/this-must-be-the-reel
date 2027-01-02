"""The passages of a recording: the parts of the script that the presenter tried, often repeatedly.

They come from the recording, not from the Markdown. `find_passages` clusters the attempts by what
they say of the script, and divides what no attempt says whole. `compare` makes a passage's group:
all takes of it, side by side.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

from engine.language import NOT, minor
from shared import Candidate, Script, Take, TakeGroup

from .attempts import LEAD_IN_MAX_WORDS
from .recording import Recording

OVERLAP = 0.5  # of the shorter one: an attempt that shares this much with a passage is one of it
POOR_FIDELITY = 0.75  # below it, the wording is said to differ from the script


def find_passages(
    recording: Recording, attempts: list[list[int]]
) -> tuple[dict[str, tuple[int, int]], dict[str, list[int]]]:
    """Find each passage by its name: its first and last place in the script, and its attempts."""
    said = [recording.places(attempt) for attempt in attempts]
    passages, members = _divide(recording, said, *_cluster(recording, said))
    # A passage ends at the last script word that a take says. Where a take goes on in one breath
    # for the rest of that sentence (attempts.py) and nobody says the rest, those words are it,
    # heard otherwise: a name, in every take or in the only one. The scene would end before them.
    spoken = set().union(*said)
    limits = [first - 1 for first, _ in passages[1:]] + [len(recording.script.tokens) - 1]
    for g, ((first, last), limit) in enumerate(zip(list(passages), limits)):
        if last + 1 not in spoken and any(
            recording.last_place(attempts[i]) == last and not recording.said(attempts[i][-1])
            for i in members[g]
        ):
            passages[g] = first, min(recording.sentence[last].tokens[1], limit)
    names = [f"G{g + 1:02d}" for g in range(len(passages))]
    return dict(zip(names, passages)), dict(zip(names, members))


def _cluster(
    recording: Recording, said: list[set[int]]
) -> tuple[list[tuple[int, int]], list[list[int]]]:
    """Cluster takes by the script range they cover. said: the script words of each take.

    Shorter takes go first so passages form from single-passage attempts; a take overlapping
    several passages joins each of them, and _keep_rest finds a passage for the words that only
    such a take says. One to three words ("Now," and a long pause) go last: they are no passage
    where longer takes say them.
    """
    # From a take's earliest to its latest script word, not from the first word said to the last:
    # an attempt that goes back and stops before where it began ("over the lazy dog… brown fox")
    # would have none, become a passage of its own that nobody says, and cut the real passage short
    # where it began.
    ranges = [(min(places), max(places)) for places in said]
    size = [b - a for a, b in ranges]
    shortest_first = sorted(range(len(said)), key=lambda i: (size[i], ranges[i][0]))
    members: list[set[int]] = []
    passages: list[tuple[int, int]] = []
    for some in (
        [i for i in shortest_first if size[i] >= LEAD_IN_MAX_WORDS],
        [i for i in shortest_first if size[i] < LEAD_IN_MAX_WORDS],
    ):
        for i in some:
            a, b = ranges[i]
            hits = [g for g, its in enumerate(passages) if _share(ranges[i], its) >= OVERLAP]
            if not hits:
                members.append({i})
                passages.append((a, b))
            elif len(hits) == 1:
                members[hits[0]].add(i)
                first, last = passages[hits[0]]
                passages[hits[0]] = min(a, first), max(b, last)
            else:
                for g in hits:
                    members[g].add(i)
        _keep_rest(recording, {i: said[i] for i in some}, passages, members)
    order = sorted(range(len(passages)), key=lambda g: passages[g][0])
    passages = [passages[g] for g in order]
    for g in range(len(passages) - 1):  # passages never overlap
        if passages[g][1] >= passages[g + 1][0]:
            passages[g] = (passages[g][0], passages[g + 1][0] - 1)
    return passages, [sorted(members[g]) for g in order]


def _share(a: tuple[int, int], b: tuple[int, int]) -> float:
    """How much of the shorter one of two ranges is in the other. Below 0 when they are apart."""
    shared = min(a[1], b[1]) - max(a[0], b[0]) + 1
    return shared / min(a[1] - a[0] + 1, b[1] - b[0] + 1)


def _keep_rest(
    recording: Recording,
    said: dict[int, set[int]],
    passages: list[tuple[int, int]],
    members: list[set[int]],
) -> None:
    """Find a passage for each word that one of these takes says and no passage has.

    The rest of a sentence goes to the passage next to it that has a part of that sentence. Whole
    sentences become a passage of their own: with them, a good take of the passage next to them
    would be incomplete. Two sentences share one only where the same takes say both, so that a take
    says all of it.
    """
    new = len(passages)
    for place in sorted(set().union(*said.values())):
        if any(first <= place <= last for first, last in passages):
            continue
        takes = {i for i, places in said.items() if place in places}
        start, end = recording.sentence[place].tokens
        before = [g for g, (_, last) in enumerate(passages) if last < place]
        after = [g for g, (first, _) in enumerate(passages) if first > place]
        near = [
            *sorted(before, key=lambda g: passages[g][1])[-1:],
            *sorted(after, key=lambda g: passages[g][0])[:1],
        ]
        # with a part of the sentence, else a passage made here that ends right before it
        fits = [
            g
            for g in near
            if passages[g][0] <= end and passages[g][1] >= start and takes & members[g]
        ] or [g for g in near if g >= new and passages[g][1] == place - 1 and takes == members[g]]
        if not fits:
            members.append(takes)
            passages.append((place, place))
            continue
        first, last = passages[fits[0]]
        passages[fits[0]] = min(first, place), max(last, place)
        if fits[0] >= new:
            members[fits[0]] |= takes


def skipped(script: Script, spoken: set[int], said: set[int]) -> set[int]:
    """The words that an attempt leaves out though another one says them, by their places.

    spoken: what is said in any of them. said: what this one says. A small word by itself does not
    count: the recognition drops a "the" now and then. What a speaker leaves out is a word that
    says something, a "not", or several in a row.
    """
    gone = spoken - said
    return {
        place
        for place in gone
        if not minor(word := script.tokens[place]) or word in NOT or {place - 1, place + 1} & gone
    }


def _divide(
    recording: Recording,
    said: list[set[int]],
    passages: list[tuple[int, int]],
    members: list[list[int]],
) -> tuple[list[tuple[int, int]], list[list[int]]]:
    """Divide each passage that no attempt says whole, between its sentences.

    One attempt plays for a passage. Somebody who says sentences 1 and 2, goes back, and says 2 and
    3, has said all of 1 to 3, and one of them would be lost. So, from the passage's end back, a
    piece goes on for as long as one attempt skips as little of each sentence as any other does:
    these are the fewest pieces, and a passage that somebody says whole stays one. What two
    attempts say goes to the later piece, as people go back to say it better.
    """
    spoken = set().union(*said)
    skips = [skipped(recording.script, spoken, places) for places in said]
    divided: list[tuple[tuple[int, int], list[int]]] = []
    for (first, last), attempts in zip(passages, members):
        # the last one first: its first and last place, and who skips the least of its sentences
        pieces: list[tuple[int, int, set[int]]] = []
        for s in reversed(recording.script.sentences):
            start, end = max(first, s.tokens[0]), min(last, s.tokens[1])
            if start > end:
                continue
            left_out = [len(gone.intersection(range(start, end + 1))) for gone in skips]
            best = {i for i, n in enumerate(left_out) if n == min(left_out)}
            if pieces and best & pieces[-1][2]:
                _, end, others = pieces.pop()
                best &= others
            pieces.append((start, end, best))
        if len(pieces) == 1:
            divided.append(((first, last), attempts))
            continue
        for i in attempts:  # at the pieces that it has a good part of, or the most of
            its = min(said[i]), max(said[i])
            shares = [_share(its, (start, end)) for start, end, _ in pieces]
            for (_, _, those), share in zip(pieces, shares):
                if share >= OVERLAP or share == max(shares):
                    those.add(i)
        divided += [((start, end), sorted(those)) for start, end, those in reversed(pieces)]
    return [passage for passage, _ in divided], [those for _, those in divided]


# ---- the attempts at one passage ----


@dataclass
class _Part:
    """What a take says of a passage."""

    take: Take
    words: tuple[int, int]
    ops: list[str]  # what each of its tokens is to the script, without interjections
    places: set[int]  # the script's words that it says
    left_out: set[int]  # those between them that it does not say
    extra: list[tuple[str, int]]  # what it adds to the script, and how many tokens that are
    tail: str  # words at its end that may be the passage's missing end


def compare(
    recording: Recording,
    name: str,
    passage: tuple[int, int],
    attempts: list[tuple[Take, list[int]]],
) -> TakeGroup:
    """Put the attempts at a passage side by side. attempts: each take, with its tokens."""
    first, last = passage
    parts = [
        part for take, tokens in attempts if (part := _part(recording, take, tokens, first, last))
    ]
    # Deviations every complete take shares are how the presenter delivers this passage (a script
    # change, or a word the ASR always hears differently), not a mistake of one take.
    full = [p for p in parts if p.take.kind == "complete"]
    always_extra: set[str] = set()
    never_said: set[int] = set()
    if len(full) >= 2:
        always_extra = set.intersection(*({text for text, _ in p.extra} for p in full))
        never_said = set.intersection(*(p.left_out for p in full))
    sentences = {recording.sentence[place].id for place in range(first, last + 1)}
    paragraphs = {recording.sentence[place].paragraph for place in range(first, last + 1)}
    return TakeGroup(
        id=name,
        script_tokens=passage,
        paragraphs=sorted(paragraphs, key=lambda p: int(p[1:])),
        sentences=sorted(sentences, key=lambda s: [int(x[1:]) for x in s.split(".")]),
        script_text=recording.written(first, last),
        candidates=sorted(
            (_candidate(recording, p, first, last, always_extra, never_said) for p in parts),
            key=lambda c: c.start,
        ),
        best=None,
        margin=None,
        flags=[
            *(f"every complete take adds '{x}' (not in the script)" for x in sorted(always_extra)),
            *(
                f"every complete take leaves out '{recording.script.tokens[place]}'"
                for place in sorted(never_said)
            ),
        ],
    )


def _part(
    recording: Recording, take: Take, tokens: list[int], first: int, last: int
) -> _Part | None:
    """What a take says of the passage first..last; None when that is nothing."""
    all_said = [k for k in tokens if recording.said(k)]
    said = _once(recording, all_said, first, last)
    if not said:
        return None
    start, end = recording.tokens[said[0]].word, recording.last_index(said[-1])
    if recording.tokens[tokens[0]].op == "ins" and said[0] == all_said[0]:
        start = recording.tokens[tokens[0]].word  # keep the lead-in
    tail = ""
    stops_short = said[-1] == all_said[-1] and recording.place(said[-1]) < last
    if stops_short and take.words[1] > end:
        # words after the last recognised one may be the missing end
        tail = recording.text(end + 1, take.words[1])
        end = take.words[1]
    inside = [
        k for k, t in enumerate(recording.tokens) if start <= t.word <= end and t.op != "off"
    ]
    extra: list[list[int]] = []
    for k in inside:
        if recording.tokens[k].op == "ins":
            if extra and extra[-1][-1] == k - 1:
                extra[-1].append(k)
            else:
                extra.append([k])
    places = recording.places(said)
    return _Part(
        take=take,
        words=(start, end),
        ops=[recording.tokens[k].op for k in inside],
        places=places,
        left_out=set(range(min(places), max(places) + 1)) - places,
        extra=[(" ".join(recording.tokens[k].token for k in run), len(run)) for run in extra],
        tail=tail,
    )


def _once(recording: Recording, said: list[int], first: int, last: int) -> list[int]:
    """The tokens of a take that say words of the passage. said: all that say a word.

    A take that goes back over the edge of a passage says words of it twice, with words of the next
    passage between ("…the lazy dog. Pack my… lazy dog. Pack my box"). The time that says the most
    counts, or the later one: with both, the video would say the words between twice as well.
    """
    times = [
        list(tokens)
        for here, tokens in groupby(said, key=lambda k: first <= recording.place(k) <= last)
        if here
    ]
    return max(reversed(times), key=lambda time: len(recording.places(time)), default=[])


def _candidate(
    recording: Recording,
    part: _Part,
    first: int,
    last: int,
    always_extra: set[str],
    never_said: set[int],
) -> Candidate:
    """Judge a take's part against the script's words of the passage first..last.

    always_extra, never_said: how every complete take deviates, which is no mistake of this one.
    """
    take, (start, end), script = part.take, part.words, recording.script.tokens
    good = part.ops.count("match") + part.ops.count("near")
    bad = part.ops.count("sub") + part.ops.count("ins") + len(part.left_out)
    own_bad = (
        bad
        - sum(size for text, size in part.extra if text in always_extra)
        - len(part.left_out & never_said)
    )
    flags = []
    missing = [script[place] for place in range(first, last + 1) if place not in part.places]
    if missing:
        flags.append("missing: " + " ".join(missing[:8]) + (" …" if len(missing) > 8 else ""))
    if part.extra:
        flags.append("extra: " + ", ".join(text for text, _ in part.extra))
    if part.tail:
        missing_end = " ".join(script[max(part.places) + 1 : last + 1])
        flags.append(
            f"ends with unrecognised '{part.tail}' (kept: may be the missing '{missing_end}')"
        )
    if good / max(1, good + own_bad) < POOR_FIDELITY:
        flags.append(f"wording differs from script (fidelity {good / max(1, good + bad):.0%})")
    return Candidate(
        take=take.id,
        words=(start, end),
        # the take's refined edges where they coincide
        start=take.start if start == take.words[0] else recording.words[start].start,
        end=take.end if end == take.words[1] else recording.words[end].end,
        text=recording.text(start, end),
        coverage=round(len(part.places) / (last - first + 1), 3),
        fidelity=round(good / max(1, good + bad), 3),
        flags=flags,
    )
