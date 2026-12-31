"""Script → paragraphs → sentences → normalised tokens.

It is Markdown; plain text and subtitles become it (to_markdown).

The same normalisation is applied to the transcript, so that "90%", "ninety per cent" and "ninety
percent" (or "Coca-Cola" and "Coca Cola") become identical token sequences.

Each script token also records how strong a break precedes it (BREAK_*): restarts and new takes
almost always begin at one, so alignment and take segmentation use it as evidence.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from reel_ir import Script, ScriptParagraph, ScriptSentence

from . import language

FORMATS = (".md", ".markdown", ".txt", ".srt", ".vtt")
NEW_PASSAGE_S = 2.0  # a gap this long between two subtitles starts a new passage

BREAK_NONE, BREAK_PHRASE, BREAK_SENTENCE, BREAK_PARAGRAPH = 0, 1, 2, 3

_ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_words(n: int) -> list[str]:
    """A number in English words, as it is said."""
    if n < 20:
        return [_ONES[n]]
    if n < 100:
        return [_TENS[n // 10]] + ([_ONES[n % 10]] if n % 10 else [])
    for size, name in (
        (10**9, "billion"),
        (10**6, "million"),
        (1000, "thousand"),
        (100, "hundred"),
    ):
        if n >= size:
            rest = n % size
            return number_words(n // size) + [name] + (number_words(rest) if rest else [])
    return [str(n)]


_CONTRACTIONS = {
    "won't": "will not",
    "can't": "can not",
    "cannot": "can not",
    "shan't": "shall not",
    "ain't": "is not",
    "let's": "let us",
}
# 's = is; otherwise possessive
_S_IS = frozenset("it that what there here he she who where how".split())
_SUFFIX = {"n't": "not", "'re": "are", "'ve": "have", "'ll": "will", "'m": "am", "'d": "would"}


def _expand(part: str) -> list[str]:
    """Contractions both ways round match: "doesn't" and "does not" both give does, not."""
    if part in _CONTRACTIONS:
        return _CONTRACTIONS[part].split()
    m = re.fullmatch(r"([a-z]+)(n't|'re|'ve|'ll|'m|'d|'s)", part)
    if not m:
        return [part]
    w, c = m.groups()
    if c == "'s":
        return [w, "is"] if w in _S_IS else [w + "s"]  # anthropic's -> anthropics
    return [w, _SUFFIX[c]]


_BIG = {"k": "thousand", "m": "million", "b": "billion", "bn": "billion", "tn": "trillion"}


def amounts(words: list[str]) -> list[str]:
    """Words in a row, each as it is said there: "$5 million" is said "5 million dollars"."""
    out = list(words)
    for k, (a, b) in enumerate(zip(words, words[1:])):
        if re.search(r"\$[\d.,]*\d$", a) and re.match(
            r"(thousand|million|billion|trillion)\b", b, re.I
        ):
            out[k], out[k + 1] = a.replace("$", " "), f"{b} dollars"
    return out


def normalize(text: str) -> list[str]:
    """Lower-case word tokens with numbers spelled out and punctuation removed."""
    if language.current != "en":
        return language.words(text)
    s = text.lower().replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    s = re.sub(r"(\d),(\d{3})", r"\1\2", s)  # 2,000 -> 2000
    # $700 is said "seven hundred dollars", and $5M "five million dollars"; "$5 million" is two
    # words: amounts()
    s = re.sub(
        r"\$\s*(\d[\d.]*)(?:(k|m|bn?|tn)\b)?",
        lambda m: f" {m[1]} {_BIG.get(m[2], '')} dollars ",
        s,
    )
    s = (
        s.replace("%", " percent ")
        .replace("&", " and ")
        .replace("$", " dollars ")
        .replace("+", " plus ")
    )
    out: list[str] = []
    for part in re.split(r"[\s\-\u2013\u2014/]+", s):
        part = part.strip(".,;:!?\"'()[]{}*_\u2026")
        num = re.fullmatch(r"(\d+)(st|nd|rd|th|s|k)?", part)
        if num and len(num.group(1)) < 10:
            out += number_words(int(num.group(1))) + (["thousand"] if num.group(2) == "k" else [])
            continue
        for piece in _expand(part):
            clean = re.sub(r"[^a-z0-9]", "", piece)  # other apostrophes go: o'clock -> oclock
            if clean:
                out.append(clean)
    merged: list[str] = []
    for tok in out:  # "per cent" -> "percent"
        if tok == "cent" and merged and merged[-1] == "per":
            merged[-1] = "percent"
        else:
            merged.append(tok)
    return merged


_TIMES = re.compile(r"\s*((?:\d+:)?\d+:\d+[.,]\d+)\s*-->\s*((?:\d+:)?\d+:\d+[.,]\d+)")


def _seconds(time: str) -> float:
    out = 0.0
    for part in time.replace(",", ".").split(":"):
        out = out * 60 + float(part)
    return out


def _cues(text: str, vtt: bool) -> list[tuple[float, float, list[str]]]:
    """Each subtitle as (start, end, lines).

    Its lines are what follows its times, up to an empty line in WebVTT (notes, styles and names
    may come after it), else up to the next one's number, so that an empty line inside a subtitle
    loses no words.
    """
    cues: list[tuple[float, float, list[str]]] = []
    inside = False
    for line in text.split("\n"):
        if m := _TIMES.match(line):
            if inside and cues[-1][2] and cues[-1][2][-1].isdigit():
                cues[-1][2].pop()  # this one's number
            cues.append((_seconds(m[1]), _seconds(m[2]), []))
            inside = True
        elif vtt and not line:
            inside = False
        elif inside:
            # <i>, <v Name>, <00:01.000>, {\an8}
            line = re.sub(r"</?[a-zA-Z0-9][^<>]*>|\{\\[^}]*\}", "", line)
            if line := " ".join(html.unescape(line).split()):
                cues[-1][2].append(line)
    return cues


def to_markdown(path: Path) -> str:
    """The script in a file, as Markdown.

    Plain text keeps its paragraphs and [directions], and none of its lines is a heading. Subtitles
    lose their numbers, times and tags, and a pause or an empty one starts a new passage: their
    times belong to one cut of the recording, and the analysis times the words on the voice itself.
    """
    ext = path.suffix.lower()
    if ext not in FORMATS:
        raise ValueError(f"{path.name} is not a .md, .txt, .srt or .vtt file.")
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    text = "\n".join(text.splitlines()) + "\n"  # lines as parse() sees them
    if ext in (".srt", ".vtt"):
        passages: list[list[str]] = [[]]
        before: list[str] = []  # the subtitle before, whole
        last_end = 0.0
        for start, end, lines in _cues(text, ext == ".vtt"):
            if not lines or start - last_end >= NEW_PASSAGE_S:
                passages.append([])
            # rolling captions show a line again until it has scrolled away: only what is new
            # counts
            seen = next(
                (
                    k
                    for k in range(min(len(before), len(lines)), 0, -1)
                    if before[-k:] == lines[:k]
                ),
                0,
            )
            passages[-1] += lines[seen:]
            before, last_end = lines or before, end
        text = "\n\n".join(" ".join(p) for p in passages if p) + "\n"
    return text if ext in (".md", ".markdown") else re.sub(r"(?m)^([^\S\n]*)#", r"\1\\#", text)


def _strip_markdown(line: str) -> str:
    line = re.sub(r"^(\s*)\\#", r"\1#", line)  # a line that starts with # and is no heading
    line = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", line)  # images
    line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)  # links -> text
    line = re.sub(r"\[[^\]]*\]", " ", line)  # directions, not spoken: "[Tetris on screen]"
    line = re.sub(r"^\s*(?:[>*+-]|\d+[.)])\s+", "", line)  # quote / list markers
    return re.sub(r"[*_`]+", "", line).strip()


def ends_sentence(raw: str) -> bool:
    """Whether a sentence ends with this word. Three dots end none."""
    # also “ and », as German and Italian end a quotation
    core = raw.rstrip("\"')\u201d\u2019\u201c\u00bb\u00ab")
    return (
        bool(re.search(r"[.!?]$", core))
        and not core.endswith("..")
        and not core.endswith("\u2026")
    )


def _ends_phrase(raw: str) -> bool:
    return bool(
        re.search(r"([,;:\u2026\u2014]|\.\.\.?)[\"')\u201d\u2019\u201c\u00bb\u00ab]*$", raw)
    ) or raw in ("-", "\u2013")


def parse(md: str, path: Path, non_spoken: list[str]) -> Script:
    """The script of a Markdown text. The headings in `non_spoken` begin what is not read out."""
    md = re.sub(r"<!--.*?-->", " ", md, flags=re.S)
    skip_titles = {re.sub(r"[^a-z]", "", t.lower()) for t in non_spoken}
    blocks: list[tuple[str | None, list[str]]] = []  # (section, lines of one paragraph)
    section: str | None = None
    skipping = False
    current: list[str] = []

    def close() -> None:
        nonlocal current
        if current and not skipping:
            blocks.append((section, current))
        current = []

    for raw_line in md.splitlines():
        heading = re.match(r"^\s*#{1,6}\s+(.*?)\s*#*\s*$", raw_line)
        if heading:
            close()
            section = heading.group(1).strip()
            skipping = re.sub(r"[^a-z]", "", section.lower()) in skip_titles
            continue
        line = _strip_markdown(raw_line)
        if not line:
            close()
        else:
            current.append(line)
    close()

    tokens: list[str] = []
    raw: list[str] = []
    breaks: list[int] = []
    paragraphs: list[ScriptParagraph] = []
    sentences: list[ScriptSentence] = []
    for p_idx, (sec, lines) in enumerate(blocks, start=1):
        pid = f"P{p_idx}"
        text = " ".join(lines)
        raw_words = text.split()
        # sentence ends: [.!?] (not an ellipsis) followed by a capitalised word
        groups: list[list[str]] = [[]]
        for k, w in enumerate(raw_words):
            groups[-1].append(w)
            nxt = (
                raw_words[k + 1].lstrip("\"'\u201c\u201e\u00ab\u00bb(¿¡")
                if k + 1 < len(raw_words)
                else ""
            )
            if ends_sentence(w) and (nxt[:1].isupper() or nxt[:1].isdigit()):
                groups.append([])
        p_start = len(tokens)
        sids: list[str] = []
        for s_idx, words in enumerate(g for g in groups if g):
            sid = f"{pid}.S{s_idx + 1}"
            s_start = len(tokens)
            prev = ""
            for w, said in zip(words, amounts(words)):
                toks = normalize(said)
                if not toks:
                    prev = w
                    continue
                if len(tokens) == p_start:
                    strength = BREAK_PARAGRAPH
                elif len(tokens) == s_start:
                    strength = BREAK_SENTENCE
                else:
                    strength = BREAK_PHRASE if _ends_phrase(prev) else BREAK_NONE
                tokens += toks
                raw += [w] + [""] * (len(toks) - 1)  # original word on its first token only
                breaks += [strength] + [BREAK_NONE] * (len(toks) - 1)
                prev = w
            if len(tokens) > s_start:
                sentences.append(
                    ScriptSentence(
                        id=sid,
                        paragraph=pid,
                        text=" ".join(words),
                        tokens=(s_start, len(tokens) - 1),
                    )
                )
                sids.append(sid)
        if len(tokens) > p_start:
            paragraphs.append(
                ScriptParagraph(
                    id=pid,
                    section=sec,
                    text=text,
                    sentences=sids,
                    tokens=(p_start, len(tokens) - 1),
                )
            )
    if not tokens:
        raise ValueError(f"No spoken text found in {path}")
    return Script(
        path=str(path),
        tokens=tokens,
        raw=raw,
        breaks=breaks,
        paragraphs=paragraphs,
        sentences=sentences,
    )


def load(path: Path, non_spoken: list[str]) -> Script:
    """The script in a file of any kind that `to_markdown` reads."""
    return parse(to_markdown(path), path, non_spoken)
