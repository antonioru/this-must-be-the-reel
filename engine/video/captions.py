"""Captions: what the reel says, spelled as the script writes it and timed on the voice.

They are drawn like the reference reels' captions. How they are made:

words (analysis, every take of every scene)
    The alignment pairs the script's words with the words heard. A word that was said is spelled as
    the script writes it, names and casing included ("Androphic" is captioned "Anthropic"), even
    where the recognition is sure of another word (it hears "cloth" for "Claude"). The exceptions,
    heard surely, are what was said: another form of the same word ("feels" for "feel"), another
    everyday word ("Now" for "So"; not the script's word with the next word's first sound on it,
    "as" for "a" before "sweetheart") and a contraction in full ("I would" for "I'd"). A script
    word that was not said is left out. A word said off-script is captioned as heard when the
    recognition is sure of it (SURE) and it is not a filler; otherwise it is left out (it stays in
    analysis.json). Three corrections:
    - one word heard as two ("Anthropic's" as "And Trophics"): the off-script word joins the script
      word after it when together they spell it better, so no stray "And" is captioned;
    - the recognition can put a take's first word up to 0.4 s before the voice starts: each word's
      start and end are moved onto its sound in the waveform;
    - where a word said off-script meets the script, the capitals follow the sentence: "I guess a
      walk" (the script starts its sentence with "A"), "what do you think? Coffee,".
    A script word said twice in a row ("Ping-pong? Ping-pong") is captioned twice. The words are
    kept with each take (scenes.json) and copied into the cut with the picked take.
place (render.timeline)
    Each word goes through the cut and the speed, to when it plays in the reel.
pages
    1-3 words and at most MAX_CHARS characters on one line; a new page after a sentence, after a
    clause once the page has two words, after a pause (GAP_S), at a change of take, and before a
    page runs over MAX_PAGE_S. A page appears LEAD_S before its first word's sound and stays until
    the next page when the gap is under BRIDGE_S (back to back, like 70% of the references' page
    changes).
paint
    One centred line of Geist ExtraBold (OFL, assets/), white with a black outline, sized and
    placed as measured on the references: 29 px caps on a baseline at 920 px and a 5 px outline on
    720x1280; punctuation and the script's casing kept; no highlight. Two things the references
    don't do, asked for: a page narrower than half the frame is drawn up to 25% larger, until it is
    that wide (GROW, WIDE), to read better; and each page fades in and slides up 8 px into place
    over 0.15 s, easing out (ANIM_S, SLIDE), then leaves at once.
check (render)
    The finished reel is transcribed afresh, and every caption word must be heard while its page is
    on screen (TOL_S either side). Words that are not get a second listen to the seconds around
    them on their own, since what is recognised depends on the context ("a day keeps" is heard as
    "today keeps" in some). What is still not heard, and every word heard that no caption shows, is
    listed in reel.captions.md with the words where the captions follow the script over the
    transcription.
"""

from __future__ import annotations

import logging
import re
import statistics
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

from engine import language
from engine.analysis.loudness import HOP_S, LATE_S
from engine.analysis.match_script import MISHEARD, SAID, similarity
from engine.language import filler, minor
from engine.script import amounts, ends_sentence, normalize
from shared import (
    AlignedToken,
    Analysis,
    CaptionWord,
    Model,
    Word,
    models_dir,
    os_differences,
    speech_model,
)

log = logging.getLogger(__name__)

# recognition confidence from which an off-script word (or another form of a script word) is
# captioned
SURE = 0.85
# endings that make another form of the same word, in English
FORMS = ("s", "es", "d", "ed", "ing")
MAX_WORDS, MAX_CHARS = 3, 16
GAP_S = 0.35  # a longer pause between two words starts a new page
MAX_PAGE_S = 2.2
LEAD_S = 0.05  # a page appears this long before its first word's sound
BRIDGE_S = 0.6  # a shorter gap to the next page is bridged: no blank frames between them
# otherwise a page stays this long after its last word (the references: +0.01-0.04 s)
TAIL_S = 0.04
MIN_PAGE_S = 0.35
TOL_S = 0.3  # check: a caption word must be heard within this of its page
SENTENCE = re.compile(r"[.!?][\"')\]\u201d\u2019\u201c\u00bb\u00ab]*$")
CLAUSE = re.compile(r"[,;:\u2014\u2013][\"')\]\u201d\u2019\u201c\u00bb\u00ab]*$")
FONT = Path(__file__).parents[1] / "assets/Geist-ExtraBold.ttf"
GREEK = next(
    (
        f
        for f in map(
            Path,
            (  # the system's, as Geist has no Greek letters
                "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                "C:/Windows/Fonts/arialbd.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
            ),
        )
        if f.is_file()
    ),
    FONT,
)
CAP_EM = 0.705  # Geist ExtraBold's cap height, in ems
# a page narrower than WIDE of the frame is drawn up to GROW larger, until it is that wide
GROW, WIDE = 1.25, 0.5
# a page fades in and slides up into place over ANIM_S, from SLIDE of the height below
ANIM_S, SLIDE = 0.15, 8 / 1280


# ---------- words (analysis) ----------


def on_voice(env: np.ndarray, thr: float, start: float, end: float) -> tuple[float, float]:
    """A word's times moved onto its sound: from where the voice starts to where it stops.

    A word heard wholly in silence moves to the voice that follows it (within 0.5 s); with none,
    onto the end of the voice before it, where cuts.snap ends the take; with neither, it stays.
    """
    a, b = int(start / HOP_S), min(len(env), int(np.ceil(end / HOP_S)))
    lim = min(len(env), b + int(0.5 / HOP_S))
    while a < lim and env[a] <= thr:
        a += 1
    if a >= lim:
        i = int(start / HOP_S)
        k = np.flatnonzero(env[max(0, i - int(LATE_S / HOP_S)) : i][::-1] > thr)
        return (
            (round((i - k[0]) * HOP_S - 0.05, 2), round((i - k[0]) * HOP_S, 2))
            if len(k)
            else (start, end)
        )
    if a >= b:
        return round(a * HOP_S, 2), round(a * HOP_S + 0.05, 2)
    while b > a + 1 and env[b - 1] <= thr:
        b -= 1
    return round(a * HOP_S, 2), round(b * HOP_S, 2)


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


# ---------- pages, paint, srt (render) ----------


class Page(Model):
    """A caption as it is on screen: one line, from start to end."""

    text: str
    start: float  # reel seconds
    end: float


# a word, when it starts and ends in the reel (s), its scene
Placed = tuple[CaptionWord, float, float, str]


def pages(placed: list[Placed]) -> list[Page]:
    """The words at their reel times, in pages."""
    groups: list[list[Placed]] = []
    for w in placed:
        g = groups[-1] if groups else None
        if g and not (
            len(g) >= MAX_WORDS
            or len(" ".join(x[0].text for x in g + [w])) > MAX_CHARS
            or SENTENCE.search(g[-1][0].text)
            or (CLAUSE.search(g[-1][0].text) and len(g) >= 2)
            or w[1] - g[-1][2] > GAP_S
            or w[2] - g[0][1] > MAX_PAGE_S
            or w[3] != g[-1][3]
        ):
            g.append(w)
        else:
            groups.append([w])
    out: list[Page] = []
    for k, g in enumerate(groups):
        start = max(g[0][1] - LEAD_S, out[-1].end if out else 0.0)
        end = g[-1][2]
        nxt = groups[k + 1][0][1] - LEAD_S if k + 1 < len(groups) else None
        end = nxt if nxt is not None and nxt - end < BRIDGE_S else end + TAIL_S
        out.append(
            Page(
                text=" ".join(x[0].text for x in g),
                start=round(start, 3),
                end=round(max(end, start + MIN_PAGE_S), 3),
            )
        )
    return out


class Painter:
    """Draws a page on a frame like the references' captions.

    One centred line, white with a black outline, caps CAP of the frame's height tall on a baseline
    at BASELINE, the outline OUTLINE of its width thick. A page narrower than WIDE of the frame is
    drawn larger, outline included, up to GROW, until it is that wide; the references keep one
    size, and larger short pages were asked for, to read better. A page too wide for the frame is
    drawn smaller.
    """

    CAP, BASELINE, OUTLINE = 29 / 1280, 920 / 1280, 5 / 720
    SS = 4  # drawn 4x larger and scaled down: smooth edges

    def __init__(self, width: int, height: int) -> None:
        self.w, self.h = width, height
        self.face = cv2.FontFace(os_differences.plain(GREEK if language.current == "el" else FONT))
        self.cache: dict[str, tuple[np.ndarray, np.ndarray, int, int]] = {}

    def _masks(self, text: str, scale: float) -> tuple[np.ndarray, np.ndarray, float]:
        """The glyphs and the outline (0-1, frame scale) at `scale` times the references' size.

        And where the baseline is in them.
        """
        size = round(scale * self.CAP * self.h / CAP_EM * self.SS)
        r = max(1, round(scale * self.OUTLINE * self.w * self.SS))
        pad = r + 2 * self.SS
        g = np.zeros((round(1.6 * size) + 2 * pad, len(text) * size + 2 * pad), np.uint8)
        base = pad + round(1.1 * size)
        cv2.putText(g, text, (pad, base), (255,), self.face, size)
        o = cv2.dilate(g, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
        ys, xs = np.nonzero(o)
        y0, x0 = ys.min() // self.SS * self.SS, xs.min() // self.SS * self.SS
        y1, x1 = -(-(ys.max() + 1) // self.SS) * self.SS, -(-(xs.max() + 1) // self.SS) * self.SS

        def small(m: np.ndarray) -> np.ndarray:
            m = m[y0:y1, x0:x1]
            return (
                cv2.resize(
                    m, (m.shape[1] // self.SS, m.shape[0] // self.SS), interpolation=cv2.INTER_AREA
                ).astype(np.float32)[..., None]
                / 255
            )

        return small(g), small(o), (base - y0) / self.SS

    def __call__(self, img: np.ndarray, text: str, since: float = ANIM_S, up: float = 0) -> None:
        """Draw `text` as it shows `since` seconds after its page appeared.

        It fades in and slides up into place (ease-out) for ANIM_S, then it is still. `up`: how
        much higher than BASELINE it is (a meme is over the top half).
        """
        if text not in self.cache:
            g, o, base = self._masks(text, 1)
            scale = min(GROW, max(1, WIDE * self.w / g.shape[1]), 0.9 * self.w / g.shape[1])
            if scale != 1:
                g, o, base = self._masks(text, scale)
            self.cache[text] = (
                g,
                o,
                round(self.w / 2 - g.shape[1] / 2),
                round(self.BASELINE * self.h - base),
            )
        g, o, x, y = self.cache[text]
        e = 1 - (1 - min(1.0, max(0.0, since / ANIM_S))) ** 3  # how far in, eased out
        if e <= 0:
            return
        y += round(((1 - e) * SLIDE - up) * self.h)
        roi = img[y : y + g.shape[0], x : x + g.shape[1]].astype(np.float32)
        # white glyphs in their black outline (o covers g), e opaque
        roi = roi * (1 - o * e) + 255 * g * e
        img[y : y + g.shape[0], x : x + g.shape[1]] = roi.round().astype(np.uint8)


def srt(pages: list[Page]) -> str:
    """The pages as a subtitle file (SRT)."""

    def ts(t: float) -> str:
        ms = round(t * 1000)
        return (
            f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
        )

    return "".join(
        f"{k}\n{ts(p.start)} --> {ts(p.end)}\n{p.text}\n\n" for k, p in enumerate(pages, 1)
    )


# ---------- check (render) ----------


def _in_place(
    want: list[tuple[str, int]], got: list[tuple[str, float, float]], t0: float, t1: float
) -> bool:
    """Every caption token of `want` among the tokens heard between t0 and t1, in order.

    A token heard is (token, start, end).
    """
    it = iter(got)
    return all(
        any(
            similarity(c, g) >= MISHEARD and t0 - TOL_S <= (a + b) / 2 <= t1 + TOL_S
            for g, a, b in it
        )
        for c, _ in want
    )


def compare(
    pages: list[Page],
    placed: list[Placed],
    heard: list[Word],
    relisten: Callable[[float, float], list[tuple[str, float, float]]] | None = None,
) -> tuple[int, int, int, list[str], list[float]]:
    """Every caption word against the words heard in the reel.

    Returns how many are heard while on screen; how many of them as a similar word; how many of
    them only on a second listen (`relisten(t0, t1)`: the tokens heard between t0 and t1 s, with
    their times); what to check; and how long each page appears before its first word is heard. A
    word is heard while on screen when its middle is (TOL_S either side): the transcription often
    runs a word's end on into the pause after it.
    """
    # no caption word holds a space
    page_of = [k for k, p in enumerate(pages) for _ in p.text.split()]
    cap = [
        (tok, i)
        for i, said in enumerate(amounts([w.text for w, *_ in placed]))
        for tok in normalize(said)
    ]
    got = [
        (tok, w)
        for w, said in zip(heard, amounts([w.text for w in heard]))
        for tok in normalize(said)
    ]
    # a page's first caption token
    first = {page_of[i]: k for k, (_, i) in reversed(list(enumerate(cap)))}
    ok, similar, relistened, problems, lead = 0, 0, 0, [], []
    sm = SequenceMatcher(a=[t for t, _ in cap], b=[t for t, _ in got], autojunk=False)
    for op, i0, i1, j0, j1 in sm.get_opcodes():
        pairs = list(zip(cap[i0:i1], got[j0:j1]))
        if op == "equal" or (
            op == "replace"
            and i1 - i0 == j1 - j0
            and all(similarity(c, g) >= MISHEARD for (c, _), (g, _) in pairs)
        ):
            for k, ((c, i), (g, w)) in enumerate(pairs, i0):
                p = pages[page_of[i]]
                if p.start - TOL_S <= (w.start + w.end) / 2 <= p.end + TOL_S:
                    ok += 1
                    similar += c != g
                    if first[page_of[i]] == k:
                        lead.append(w.start - p.start)
                else:
                    problems.append(
                        f'{p.start:.2f} s "{p.text}": "{c}" is heard at '
                        f"{w.start:.2f}-{w.end:.2f} s, "
                        f"while the page shows {p.start:.2f}-{p.end:.2f} s"
                    )
            continue
        said = " ".join(g for g, _ in got[j0:j1])
        if i1 == i0:
            problems.append(f'{got[j0][1].start:.2f} s: heard "{said}", which no caption shows')
            continue
        p, q = pages[page_of[cap[i0][1]]], pages[page_of[cap[i1 - 1][1]]]
        # another listen to the seconds around it, on their own: what is recognised depends on the
        # context ("a day keeps" is heard as "today keeps" in some), so 1, 2 and 3 s either side
        # are tried
        if relisten and any(
            _in_place(cap[i0:i1], relisten(p.start - pad, q.end + pad), p.start, q.end)
            for pad in (1, 2, 3)
        ):
            ok, relistened = ok + i1 - i0, relistened + i1 - i0
            continue
        ws = [placed[i][0] for i in dict.fromkeys(i for _, i in cap[i0:i1])]
        before = "; ".join(f'"{w.heard}" for "{w.text}"' for w in ws if w.heard)
        problems.append(
            f'{p.start:.2f} s "{p.text}": captioned "{" ".join(c for c, _ in cap[i0:i1])}", '
            + (f'heard "{said}"' if said else "not heard")
            + " in the reel; the recording's transcription "
            + (f"heard {before}" if before else "heard it as captioned")
        )
    return ok, similar, relistened, problems, lead


def check(video: Path, pages: list[Page], placed: list[Placed]) -> list[str]:
    """Transcribe the finished reel afresh, and check every caption word against what is heard.

    Writes the result next to the video (<name>.captions.md), and returns what to check.
    """
    from engine import ffmpeg
    from engine.analysis import loudness
    from engine.analysis.transcribe import plan_chunks, transcribe
    from engine.config import load_settings

    settings = load_settings(None)
    model = models_dir() / speech_model(language.current)
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "reel.wav"
        ffmpeg.extract_audio(video, wav)
        x, sr = ffmpeg.read_wav(wav)
    env = loudness.envelope_db(x, sr)
    aud = loudness.analyse(x, sr, env, settings.min_pause_s)
    heard = transcribe(
        x, sr, plan_chunks(env, aud.speech_threshold_db, settings.asr_max_chunk_s), model
    ).words

    def relisten(t0: float, t1: float) -> list[tuple[str, float, float]]:
        t0 = max(0.0, t0)
        part = transcribe(x[int(t0 * sr) : int(t1 * sr)], sr, [(0.0, t1 - t0)], model).words
        return [
            (tok, t0 + w.start, t0 + w.end)
            for w, said in zip(part, amounts([w.text for w in part]))
            for tok in normalize(said)
        ]

    ok, similar, again, problems, lead = compare(pages, placed, heard, relisten)
    n = sum(len(normalize(p.text)) for p in pages)
    speed = max(len(p.text) / (p.end - p.start) for p in pages)
    summary = (
        f"{len(pages)} pages, {n} words: {ok} heard while on screen, {len(problems)} to check "
        f"({similar} of the {ok} heard as a similar word, the way the transcription spells a "
        f"name, and {again} only on a second listen to the seconds around them). A page appears "
        f"a median {statistics.median(lead):.2f} s (p10-p90 "
        f"{np.percentile(lead, 10):.2f}-{np.percentile(lead, 90):.2f} s) before its first word "
        f"is heard; the fastest page reads at {speed:.0f} characters/s."
    )
    follow = [
        f'{s:.2f} s "{w.text}": the transcription heard "{w.heard}"'
        for w, s, _, _ in placed
        if w.heard
    ]
    (video.parent / f"{video.stem}.captions.md").write_text(
        f"# Captions of {video.name}\n"
        "\n"
        f"{summary}\n"
        "\n"
        "Every caption word was compared with a fresh transcription of the finished reel (a "
        f"word must be heard within {TOL_S} s of its page).\n"
        "\n"
        "## To check\n"
        "\n"
        + ("".join(f"- {p}\n" for p in problems) or "Nothing.\n")
        + "\n## Where the captions follow the script over the transcription\n\n"
        + ("".join(f"- {f}\n" for f in follow) or "Nowhere.\n")
    )
    log.info("captions: %s", summary)
    for p in problems:
        log.warning("captions: check %s", p)
    return problems
