"""The words of the captions: what a take says, as the script writes it, timed on the voice.

The alignment pairs the script's words with the words heard. A word that was said is spelled as the
script writes it, names and casing included ("Androphic" is captioned "Anthropic"), even where the
recognition is sure of another word (it hears "cloth" for "Claude"). The exceptions, heard surely,
are what was said: another form of the same word ("feels" for "feel"), another everyday word ("Now"
for "So"; not the script's word with the next word's first sound on it, "as" for "a" before
"sweetheart") and a contraction in full ("I would" for "I'd"). A script word that was not said is
left out. A word said off-script is captioned as heard when the recognition is sure of it (SURE)
and it is not a filler; otherwise it is left out (it stays in analysis.json). Three corrections:

- one word heard as two ("Anthropic's" as "And Trophics"): the off-script word joins the script
  word after it when together they spell it better, so no stray "And" is captioned;
- the recognition can put a take's first word up to 0.4 s before the voice starts: each word's
  start and end are moved onto its sound in the waveform (loudness.on_voice);
- where a word said off-script meets the script, the capitals follow the sentence: "I guess a walk"
  (the script starts its sentence with "A"), "what do you think? Coffee,".

A script word said twice in a row ("Ping-pong? Ping-pong") is captioned twice. The words are kept
with each take (scenes.json) and copied into the cut with the picked take.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import pairwise

import numpy as np

from engine import language
from engine.language import filler, minor
from engine.script import ends_sentence, normalize
from shared import AlignedToken, Analysis, CaptionWord, Script, Word

from .loudness import on_voice
from .match_script import SAID, similarity

log = logging.getLogger(__name__)

# recognition confidence from which an off-script word (or another form of a script word) is
# captioned
SURE = 0.85
# endings that make another form of the same word, in English
FORMS = ("s", "es", "d", "ed", "ing")


def words(a: Analysis, w0: int, w1: int, env: np.ndarray) -> list[CaptionWord]:
    """The captions of the transcript's words w0..w1, in order: one take's attempt at one scene."""
    aligned = _misheard_end([t for t in a.alignment if w0 <= t.word <= w1], a.script)
    captions: list[CaptionWord] = []
    places: list[int | None] = []  # per caption word: its script word, None when said off-script
    part = False  # the script's word before was only heard in part, "I" for "I've"
    for row in _rows(aligned, a.script):
        ears = [a.transcript.words[i] for i in row.heard]
        heard, conf = " ".join(w.text for w in ears), min(w.conf for w in ears)
        if row.script is None:
            if conf < SURE or all(map(filler, normalize(heard))):
                log.debug(
                    "captions leave out %r (%.2f) at %.2f s: said off-script",
                    heard,
                    conf,
                    ears[0].start,
                )
                continue
            text = heard
        else:
            written = a.script.raw[row.script]
            after = "".join(a.script.tokens[row.script + 1 : row.script + 2])
            text = _spelled(written, ears, after, part)
            part = len(normalize(heard)) < len(normalize(written))
        start, end = on_voice(env, a.audio.speech_threshold_db, ears[0].start, ears[-1].end)
        captions.append(
            CaptionWord(
                text=text,
                start=start,
                end=end,
                heard=heard if "".join(normalize(heard)) != "".join(normalize(text)) else None,
            )
        )
        places.append(row.script)
    _fit_together(captions, places, a.script)
    return captions


def _misheard_end(aligned: list[AlignedToken], script: Script) -> list[AlignedToken]:
    """The alignment, with a take's last words read as the rest of their sentence.

    A take that ends in as many other words as its sentence still has says these, heard otherwise
    (attempts.py keeps them), as in the middle ("sub").
    """
    k = max((i for i, t in enumerate(aligned) if t.script_token is not None), default=len(aligned))
    tail = [i for i in range(k + 1, len(aligned)) if not filler(aligned[i].token)]
    if not tail:
        return aligned
    last, run = aligned[k].script_token, aligned[k].run
    assert last is not None  # k is the last one that is of the script
    end = next(s.tokens[1] for s in script.sentences if last <= s.tokens[1])
    left = list(range(last + 1, end + 1))
    # "104" is three tokens, and one word
    whole = [i for i in left if script.raw[i]]
    meant = dict(zip(tail, next((rest for rest in (left, whole) if len(rest) == len(tail)), [])))
    return [
        t.model_copy(update={"op": "sub", "script_token": meant[i], "run": run})
        if i in meant
        else t
        for i, t in enumerate(aligned)
    ]


@dataclass
class _Row:
    """A caption word in the making."""

    script: int | None  # its script word, by its first token; None: said off-script
    heard: list[int]  # the transcript's words that say it
    token: str
    run: int | None


def _rows(aligned: list[AlignedToken], script: Script) -> list[_Row]:
    """Which of the words heard make one word of the captions."""
    head: list[int] = []  # per script token: the token its written word starts on
    for k, raw in enumerate(script.raw):
        head.append(k if raw or not head else head[-1])

    def span(t: AlignedToken) -> list[int]:
        return list(range(t.word, (t.word_to or t.word) + 1))

    scripted = {i for t in aligned if t.op in SAID for i in span(t)}
    rows: list[_Row] = []
    for spoken in aligned:
        heard, last = span(spoken), rows[-1] if rows else None
        if spoken.op not in SAID or spoken.script_token is None:
            if not set(heard) & scripted and not (last and last.heard == heard):
                rows.append(_Row(None, heard, spoken.token, spoken.run))
            continue
        place, want = head[spoken.script_token], script.tokens[spoken.script_token]
        if (
            last
            and last.script is None
            and spoken.op != "match"
            and last.heard[-1] + 1 == heard[0]
            and similarity(last.token + spoken.token, want) > similarity(spoken.token, want)
        ):
            # one word heard as two: "And Trophics" is "Anthropic's"
            last.script, last.heard, last.run = place, last.heard + heard, spoken.run
        elif last and last.script == place and last.run == spoken.run:
            # the rest of a written word ("pre-training")
            last.heard = sorted(set(last.heard + heard))
        elif (
            last
            and len(rows) > 1
            and last.script is None
            and (rows[-2].script, rows[-2].run) == (place, spoken.run)
        ):
            rows.pop()  # said inside a written word: "one hundred and four" is one "104"
            rows[-1].heard += last.heard + heard
        else:
            # (a word said again after a restart, "Ping-pong? Ping-pong doesn't", is captioned
            # again)
            rows.append(_Row(place, heard, spoken.token, spoken.run))
    return rows


def _spelled(written: str, ears: list[Word], after: str, part: bool) -> str:
    """A word of the script as it is captioned: as it is written, or as it was surely said.

    `after` is the script's next word. `part`: of the word before only a part was heard, "I" for
    "I've". Then "worked" stays, however it is heard.
    """
    heard = " ".join(w.text for w in ears)
    said, wants = normalize(heard), normalize(written)
    if min(w.conf for w in ears) < SURE:
        return written
    if said == wants:
        if language.current == "en" and len(ears) == 2 and re.search("['\u2019]", written):
            # "I would" for "I'd"
            return _respell(re.sub("['\u2019]", "", written), " ".join(said))
        return written
    if len(said) != 1 or len(wants) != 1:
        return written
    if _form(said[0], wants[0]) and not part:
        return _respell(written, said[0])
    if (
        minor(said[0])
        and minor(wants[0])
        # ponytail: by its letter. Not the script's word with the next word's first sound, "as" for
        # "a" before "sweetheart"
        and said[0] != wants[0] + after[:1]
        # elsewhere two that are much alike are one word, heard wrong: "vi" for "mi", "ha" for "a"
        and (language.current == "en" or SequenceMatcher(None, said[0], wants[0]).ratio() < 0.5)
    ):
        if language.current != "en":  # with its accents, or the word for a digit: "tre" for "3"
            said = re.findall(r"[^\W\d_]+", heard.lower()) or said
        # "Now," for "So"
        comma = "," if heard.endswith(",") and written[-1].isalnum() else ""
        return _respell(written, said[0]) + comma
    return written


def _form(said: str, written: str) -> bool:
    """Another form of the same word: "feels" for "feel", "reason" for "reasoning".

    In English only: elsewhere the script's is shown.
    """
    if language.current != "en":
        return False
    long, short = sorted((said, written), key=len, reverse=True)
    return len(short) >= 3 and long.startswith(short) and long[len(short) :] in FORMS


def _respell(written: str, said: str) -> str:
    """`said` in the place of the script's word, with the punctuation and capitals of that one.

    "Feel," becomes "Feels,".
    """
    m = re.search(r"[^\W\d_]+", written)
    if not m:  # "10", said "tens"
        return written
    core = m.group()
    said = (
        said.upper()
        if core.isupper() and len(core) > 1
        else said.capitalize()
        if core[0].isupper()
        else said
    )
    return written[: m.start()] + said + written[m.end() :]


def _fit_together(captions: list[CaptionWord], places: list[int | None], script: Script) -> None:
    """Put the times in order, and the capitals right where the script and words said off it meet.

    `places` has for each caption word its script word, None when it was said off-script.
    """
    # words the script also writes in lower case
    lower = {re.sub(r"\W", "", raw) for raw in script.raw if raw[:1].islower()}
    for (before, place_before), (word, place) in pairwise(zip(captions, places)):
        word.start = max(word.start, before.start)  # in order, however the times moved
        word.end = max(word.end, round(word.start + 0.05, 2))
        if (place is None) == (place_before is None):
            continue
        if ends_sentence(before.text):  # "what do you think? Coffee, or green tea?"
            word.text = word.text[:1].upper() + word.text[1:]
        elif (
            place is not None
            and script.breaks[place] >= 2
            and re.sub(r"\W", "", word.text.lower()) in lower
        ):
            # "I guess a walk": no longer a sentence's start
            word.text = word.text[:1].lower() + word.text[1:]
