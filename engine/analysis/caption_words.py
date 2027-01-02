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

import numpy as np

from engine import language
from engine.language import filler, minor
from engine.script import ends_sentence, normalize
from shared import AlignedToken, Analysis, CaptionWord

from .loudness import on_voice
from .match_script import SAID, similarity

log = logging.getLogger(__name__)

# recognition confidence from which an off-script word (or another form of a script word) is
# captioned
SURE = 0.85
# endings that make another form of the same word, in English
FORMS = ("s", "es", "d", "ed", "ing")


def _form(said: str, written: str) -> bool:
    """Another form of the same word: "feels" for "feel", "reason" for "reasoning".

    In English only: elsewhere the script's is shown.
    """
    if language.current != "en":
        return False
    long, short = sorted((said, written), key=len, reverse=True)
    return (
        len(short) >= 3
        and long != short
        and long.startswith(short)
        and long[len(short) :] in FORMS
    )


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


@dataclass
class _Row:
    """A caption word in the making."""

    script: int | None  # its script word, by its first token; None: said off-script
    heard: list[int]  # the transcript's words that say it
    token: str
    run: int | None


def words(a: Analysis, w0: int, w1: int, env: np.ndarray) -> list[CaptionWord]:
    """The captions of the transcript's words w0..w1, in order: one take's attempt at one scene."""
    raw = a.script.raw
    toks = a.script.tokens
    heard_words = a.transcript.words
    thr = a.audio.speech_threshold_db
    head: list[int] = []  # per script token: the token its written word starts on
    for k, r in enumerate(raw):
        head.append(k if r or not head else head[-1])

    def span(t: AlignedToken) -> list[int]:
        return list(range(t.word, (t.word_to or t.word) + 1))

    al = [t for t in a.alignment if w0 <= t.word <= w1]
    # A take that ends in as many other words as its sentence still has says these, heard otherwise
    # (attempts.py keeps them), as in the middle ("sub")
    k = max((i for i, t in enumerate(al) if t.script_token is not None), default=len(al))
    if tail := [i for i in range(k + 1, len(al)) if not filler(al[i].token)]:
        p = al[k].script_token
        assert p is not None  # k is the last one that is of the script
        end = next(s.tokens[1] for s in a.script.sentences if p <= s.tokens[1])
        left = list(range(p + 1, end + 1))
        # "104" is three tokens, and one word
        whole = [q for q in left if raw[q]]
        rest = next((r for r in (left, whole) if len(r) == len(tail)), [])
        for i, q in zip(tail, rest):
            al[i] = al[i].model_copy(update={"op": "sub", "script_token": q, "run": al[k].run})
    scripted = {i for t in al if t.op in SAID for i in span(t)}
    rows: list[_Row] = []
    for t in al:
        ws, last = span(t), rows[-1] if rows else None
        if t.op in SAID and t.script_token is not None:
            w, want = head[t.script_token], toks[t.script_token]
            if (
                last
                and last.script is None
                and t.op != "match"
                and last.heard[-1] + 1 == ws[0]
                and similarity(last.token + t.token, want) > similarity(t.token, want)
            ):
                # one word heard as two: "And Trophics" is "Anthropic's"
                last.script, last.heard, last.run = w, last.heard + ws, t.run
            elif last and last.script == w and last.run == t.run:
                # the rest of a written word ("pre-training")
                last.heard = sorted(set(last.heard + ws))
            elif (
                last
                and len(rows) > 1
                and last.script is None
                and (rows[-2].script, rows[-2].run) == (w, t.run)
            ):
                rows.pop()  # said inside a written word: "one hundred and four" is one "104"
                rows[-1].heard += last.heard + ws
            else:
                # (a word said again after a restart, "Ping-pong? Ping-pong doesn't", is captioned
                # again)
                rows.append(_Row(w, ws, t.token, t.run))
        elif not set(ws) & scripted and not (last and last.heard == ws):
            rows.append(_Row(None, ws, t.token, t.run))
    out: list[CaptionWord] = []
    src: list[int | None] = []  # per caption word: its script word, None when said off-script
    # the script's word before was only heard in part, "I" for "I've": "worked" stays, however
    # heard
    part = False
    for row in rows:
        ears = [heard_words[i] for i in row.heard]
        heard, conf = " ".join(x.text for x in ears), min(x.conf for x in ears)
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
            text = raw[row.script]
            said, wants = normalize(heard), normalize(text)
            if (
                conf >= SURE
                and len(said) == len(wants) == 1
                and _form(said[0], wants[0])
                and not part
            ):
                text = _respell(text, said[0])
            elif (
                conf >= SURE
                and len(said) == len(wants) == 1
                and said != wants
                and minor(said[0])
                and minor(wants[0])
                # ponytail: by its letter. Not the script's word with the next word's first
                # sound, "as" for "a" before "sweetheart"
                and said[0] != wants[0] + "".join(toks[row.script + 1 : row.script + 2])[:1]
                # elsewhere two that are much alike are one word, heard wrong: "vi" for "mi",
                # "ha" for "a"
                and (
                    language.current == "en"
                    or SequenceMatcher(None, said[0], wants[0]).ratio() < 0.5
                )
            ):
                if language.current != "en":  # with its accents
                    said = re.findall(r"[^\W\d_]+", heard.lower())
                # "Now," for "So"
                text = _respell(text, said[0]) + (
                    "," if heard.endswith(",") and text[-1].isalnum() else ""
                )
            elif (
                language.current == "en"
                and conf >= SURE
                and len(ears) == 2
                and said == wants
                and re.search("['\u2019]", text)
            ):
                # "I would" for "I'd"
                text = _respell(re.sub("['\u2019]", "", text), " ".join(said))
            part = len(said) < len(wants)
        start, stop = on_voice(env, thr, ears[0].start, ears[-1].end)
        out.append(
            CaptionWord(
                text=text,
                start=start,
                end=stop,
                heard=heard if "".join(normalize(heard)) != "".join(normalize(text)) else None,
            )
        )
        src.append(row.script)
    # words the script also writes in lower case
    lower = {re.sub(r"\W", "", r) for r in raw if r[:1].islower()}
    for k in range(1, len(out)):
        before, word, written = out[k - 1], out[k], src[k]
        word.start = max(word.start, before.start)  # in order, however the times moved
        word.end = max(word.end, round(word.start + 0.05, 2))
        # where the script and words said off-script meet
        if (written is None) != (src[k - 1] is None):
            if ends_sentence(before.text):  # "what do you think? Coffee, or green tea?"
                word.text = word.text[:1].upper() + word.text[1:]
            elif (
                written is not None
                and a.script.breaks[written] >= 2
                and re.sub(r"\W", "", word.text.lower()) in lower
            ):
                # "I guess a walk": no longer a sentence's start
                word.text = word.text[:1].lower() + word.text[1:]
    return out
