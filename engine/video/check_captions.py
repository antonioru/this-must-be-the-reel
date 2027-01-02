"""Whether the captions are heard: a check of the finished reel against a fresh transcription.

Every caption word must be heard while its page is on screen (TOL_S either side). Words that are
not get a second listen to the seconds around them on their own, since what is recognised depends
on the context ("a day keeps" is heard as "today keeps" in some). What is still not heard, and
every word heard that no caption shows, is listed in reel.captions.md with the words where the
captions follow the script over the transcription.
"""

from __future__ import annotations

import logging
import statistics
import tempfile
from collections.abc import Callable
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from engine import ffmpeg, language
from engine.analysis import loudness, transcribe
from engine.analysis.match_script import MISHEARD, similarity
from engine.config import load_settings
from engine.script import amounts, normalize
from shared import Word, models_dir, speech_model

from .captions import Page, Placed

log = logging.getLogger(__name__)

TOL_S = 0.3  # a caption word must be heard within this of its page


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
    settings = load_settings(None)
    model_dir = models_dir() / speech_model(language.current)
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "reel.wav"
        ffmpeg.extract_audio(video, wav)
        x, sr = ffmpeg.read_wav(wav)
    env = loudness.envelope_db(x, sr)
    aud = loudness.analyse(x, sr, env, settings.min_pause_s)
    recognizer = transcribe.load_recognizer(model_dir)  # one for all the listens

    def listen(samples: np.ndarray, chunks: list[tuple[float, float]]) -> list[Word]:
        return transcribe.transcribe(samples, sr, chunks, model_dir, loaded=recognizer).words

    heard = listen(
        x, transcribe.plan_chunks(env, aud.speech_threshold_db, settings.asr_max_chunk_s)
    )

    def relisten(t0: float, t1: float) -> list[tuple[str, float, float]]:
        t0 = max(0.0, t0)
        part = listen(x[int(t0 * sr) : int(t1 * sr)], [(0.0, t1 - t0)])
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
