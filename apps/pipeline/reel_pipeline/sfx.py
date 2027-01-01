"""Sound effects: short sounds over the voice, which stays as it is.

Each one is an entry of the edit's sfx.json (reel_ir.SoundEffect: which sound, when, for how long,
how loud) and this module plays what the entries say. Like the overlays (overlays.py), it knows no
particular sound or moment: a new effect is a new entry, never new code. How to write one, and how
they are proposed: apps/pipeline/SFX.md.

mix (Mixer, for `reel render`)
    A sound is heard from its moment on: the silence its file starts with is skipped. It is as loud
    against the voice as its entry says, whatever the level of its file. Where the voice and the
    effects together would pass CEILING, the effects give way, never the voice.
library (analyse, for `reel analyze` and `reel sfx`)
    library/sfx/ -> output/sounds.json: what each sound goes with, by its name (NAMES), how loud to
    play it, by measuring it, and where it is from, by what its file says.
proposals (write, for `reel sfx`)
    Those sounds on the moments of the edit they go with: CUES, emoji that an overlay shows, or
    words that one shows or that are said. The more telling ones first, and never two within
    APART_S: a sound every few seconds, not on everything that moves.
"""

from __future__ import annotations

import json
import logging
import plistlib
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from reel_ir import (
    Cut,
    Icon,
    Meme,
    Model,
    Overlays,
    SoundEffect,
    SoundEffects,
    Text,
    read,
    save,
    set_aside,
    with_own_shots,
)
from reel_ir.library import SOUND_ENDINGS

from .overlays import LANDED, file_of, span
from .render import RATE, Timeline, reel_time, spoken, timeline
from .script import normalize

log = logging.getLogger(__name__)

# the voice and the effects together stay under -1 dBFS (the voice alone: render.LIMIT_DB)
CEILING = 10 ** (-1 / 20)
GIVE_S = 0.005  # the effects start to give way this long before the two would pass it
# 2.5 ms: how finely a sound's start is found, and the ramp that keeps its two ends from clicking
STEP = RATE // 400
APART_S = 4.0  # between two effects, when they are proposed

# ---------- when ----------


def _name(o: Icon | Text | Meme) -> str:
    return o.text if isinstance(o, Text) else o.asset


def when(e: SoundEffect, tl: Timeline, ov: Overlays) -> float | None:
    """The reel second `e` is heard from; None when its moment is not in the reel."""
    t = None
    if e.at is not None:
        t = reel_time(tl, e.at)
    elif e.overlay is not None:
        # counted in the file, not in the reel: one the cut leaves out keeps its number
        same = [o for o in ov.overlays if _name(o) == e.overlay][e.nth - 1 :]
        if same and (on := span(tl, same[0])):
            t = {"start": on[0], "landed": on[0] + LANDED * same[0].enter_dur, "end": on[1]}[
                e.event
            ]
    elif e.words is not None:
        if found := spoken(tl, e.words)[e.nth - 1 :]:
            t = found[0][e.event == "end"]
    else:
        ends, n = [], 0  # the frames its shots start and end on
        for s in tl.shots:
            if s.scene == e.scene:
                ends += [n, n + s.frames]
            n += s.frames
        if ends:
            t = (ends[0] if e.event == "start" else ends[-1]) / tl.fps
    return None if t is None else t + e.offset


# ---------- the mix ----------


def _played(e: SoundEffect, file: Path) -> np.ndarray:
    """What `e` plays of its file, at the file's own level (48 kHz, stereo)."""
    r = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(file),
            "-map",
            "0:a:0",
            "-ac",
            "2",
            "-ar",
            str(RATE),
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
    )
    x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2)
    if r.returncode or not len(x):
        raise ValueError("it is not a sound that ffmpeg can read")
    power = (x.astype(np.float64) ** 2).mean(1)
    power = np.pad(power, (0, -len(power) % STEP)).reshape(-1, STEP).mean(1)
    if not power.max():
        raise ValueError("it is silent")
    # within 20 dB of its loudest: it is heard
    first = max(0, int(np.argmax(power > power.max() / 100)) - 1) * STEP
    n = None if e.dur is None else round(e.dur * RATE)
    # the whole file, so that it keeps its rhythm, from where it is heard
    if e.play == "loop" and n is not None:
        return np.tile(np.roll(x, -first, axis=0), (n // len(x) + 1, 1))[:n]
    # and 60 dB under it: it is over
    last = (np.nonzero(power > power.max() / 1e6)[0][-1] + 1) * STEP
    return x[first:last][:n]


def _loudest(x: np.ndarray) -> float:
    """The loudness of the loudest 0.4 s of a sound.

    It is its maximum momentary loudness (LUFS, EBU R128).
    """
    pad = np.zeros((round(0.4 * RATE), 2), np.float32)  # so that a shorter sound is measured whole
    r = subprocess.run(
        [
            "ffmpeg",
            "-nostats",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "-i",
            "-",
            "-af",
            "ebur128",
            "-f",
            "null",
            "-",
        ],
        input=np.concatenate([pad, x, pad]).tobytes(),
        capture_output=True,
        check=True,
    )
    return max(float(m) for m in re.findall(rb"M:\s*(-?[\d.]+)", r.stderr))


class Mixer:
    """Mixes the edit's sound effects over the reel's voice.

    What cannot be played (no such file, one that is no sound) is an error here, before the render
    starts; an effect on a moment that is not in the reel is only left out.
    """

    def __init__(self, tl: Timeline, sfx: SoundEffects, ov: Overlays, edit: Path) -> None:
        total = sum(s.frames for s in tl.shots) / tl.fps
        # when each is heard from (reel seconds), what of it
        self.played: list[tuple[float, np.ndarray]] = []
        for i, e in enumerate(sfx.effects):
            name = f"effects.{i} ({e.asset})"  # as the format's own errors count
            t = when(e, tl, ov)
            if t is None or t >= total:
                on = next(
                    k for k in ("at", "overlay", "words", "scene") if getattr(e, k) is not None
                )
                why = (
                    "plus its offset is past the end of the reel"
                    if t is not None
                    else "is not in the reel" + (f" {e.nth} times" if e.nth > 1 else "")
                )
                log.warning("%s: %s %r %s: left out", name, on, getattr(e, on), why)
                continue
            try:
                x = _played(e, file_of(e, edit))
            except (ValueError, OSError) as err:
                raise ValueError(f"{name}: {err}") from err
            x = x * np.float32(10 ** ((tl.sound.loudness + e.volume - _loudest(x)) / 20))
            # what of it falls within the reel
            x = x[round(max(0, -t) * RATE) : round((total - t) * RATE)]
            t, k = max(0.0, t), np.arange(len(x), dtype=np.float32)
            for ramp, fade in ((k, e.fade_in), (k[::-1], e.fade_out)):
                x = x * np.minimum(1, ramp / max(STEP, fade * RATE))[:, None]
            self.played.append((t, x))
            log.info(
                "%s: %.2f-%.2f s of the reel, %+g dB against the voice",
                name,
                t,
                t + len(x) / RATE,
                e.volume,
            )

    def __call__(self, voice: np.ndarray) -> np.ndarray:
        """The reel's finished voice (48 kHz, stereo, within -1 and 1) with the effects over it."""
        fx = np.zeros_like(voice)
        for t, x in self.played:
            a = round(t * RATE)
            fx[a : a + len(x)] += x[: max(0, len(fx) - a)]
        # 1: enough for both
        room = np.clip((CEILING - np.abs(voice)) / np.maximum(np.abs(fx), 1e-9), 0, 1).min(1)
        if room.min() < 1:
            w = 2 * round(GIVE_S * RATE) + 1
            room = cv2.blur(
                cv2.erode(room[None].astype(np.float32), np.ones((1, w), np.uint8)), (w, 1)
            )[0]
            log.info(
                "sound effects: turned down by up to %.1f dB, over %.2f s in all, where they and "
                "the voice would pass %.0f dBFS",
                -20 * np.log10(max(1e-3, room.min())),
                (room < 0.99).sum() / RATE,
                20 * np.log10(CEILING),
            )
        return voice + fx * room[:, None].astype(voice.dtype)


# ---------- the library ----------

# from the root of the repository
LIBRARY, SOUNDS = Path("library/sfx"), Path("output/sounds.json")

# What a sound can go with, besides emoji and words. Of an overlay: its confetti; a meme, a picture
# over the face while nothing is said (a joke or a reaction); any graphic that fades in ("reveal"),
# and any that slides in. Of the picture: a close-up on stressed words (the cut's "beat"), a slow
# zoom, the cut to another scene
CUES = ("confetti", "meme", "reveal", "graphic", "beat", "zoom", "scene")

# What a sound goes with, by a word of its file's name: "cash-in.wav" is for money. The most
# telling sounds first. A name with none of these words says nothing, so its sound is never
# proposed, only used by hand
NAMES = {
    "sparkle confetti celebration party tada": ["confetti", *"🎉🎊🥳🏆🥇✨🎁🍾"],
    "thumb like follow subscribe": [
        "👍",
        "❤️",
        "in the comments",
        "leave a comment",
        "leave a like",
        "hit follow",
        "follow me",
        "follow for more",
        "subscribe",
        "link in bio",
    ],
    "cash money coin": [*"💰💵💸🤑💶💷🪙💳🏦"],
    "reveal angel choir": ["reveal"],
    "meme": ["meme"],
    "graphic": ["graphic"],
    "pop": ["meme", "graphic"],
    "beat": ["beat"],
    "zoom": ["zoom"],
    "scene": ["scene"],
}
# How loud a sound's loudest 1/8 s is to the ear (dB(A)), against the voice's loudness: a click and
# a bell then seem as loud. At the same `volume`, which counts 0.4 s, the click is 5 dB louder. And
# the highest volume, for a sound so deep that the ear hardly hears it
EAR_DB, MOST_DB = -13, -12


class Stock(Model):
    """A sound of the library, as its analysis describes it."""

    file: str
    on: list[str] = []  # what it goes with: CUES, emoji, words
    seconds: float  # how long it is heard
    volume: float  # what its effects start with: dB against the voice, as in sfx.json
    credit: str = ""  # where it is from and its licence, as far as its file says
    by: Literal["auto", "user"] = "user"  # auto: the analysis replaces it when it runs again


class Library(Model):
    """output/sounds.json: the sounds `reel sfx` chooses from, the most telling first."""

    sounds: list[Stock] = []


def _ear(x: np.ndarray) -> float:
    """How loud the loudest 1/8 s of a sound is to the ear, dB(A)."""
    n = RATE // 8
    x = np.pad(x.astype(np.float64), ((n, n), (0, 0)))
    # the A-weighting curve of IEC 61672, +2 dB: 0 dB at 1 kHz
    f = np.fft.rfftfreq(len(x), 1 / RATE)[:, None] ** 2
    a = (
        10**0.1
        * 12194**2
        * f**2
        / ((f + 20.6**2) * np.sqrt((f + 107.7**2) * (f + 737.9**2)) * (f + 12194**2))
    )
    power = np.cumsum((np.fft.irfft(np.fft.rfft(x, axis=0) * a, len(x), axis=0) ** 2).sum(1))
    return 10 * np.log10((power[n:] - power[:-n]).max() / n)


def _credit(file: Path) -> str:
    """Where a sound is from and its licence, as far as its file says.

    In its tags, and in where it was downloaded from, which macOS notes in the file.
    """
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(file)],
        capture_output=True,
        check=True,
    )
    tags = {k.lower(): v for k, v in json.loads(r.stdout)["format"].get("tags", {}).items()}
    try:
        noted = subprocess.run(
            ["xattr", "-px", "com.apple.metadata:kMDItemWhereFroms", str(file)],
            capture_output=True,
            text=True,
        ).stdout
        pages = (
            [p for p in plistlib.loads(bytes.fromhex(noted)) if p.startswith("http")]
            if noted
            else []
        )
    except FileNotFoundError:  # no such command: this is not macOS
        pages = []
    if m := re.search(r"freesound\S*filename=(\d+)__(.+?)__(.+?)\.\w+", " ".join(pages)):
        source = f"{m[3]} by {m[2]}, https://freesound.org/s/{m[1]}/"
    else:
        source = " ".join(p.split("?")[0] for p in pages) or " by ".join(
            tags[k] for k in ("title", "artist") if k in tags
        )
    licence = re.search(
        r"\bCC[ -]?(0|BY[A-Z-]*|\d)[\d. ]*", f"{tags.get('copyright')} {tags.get('comment')}"
    )
    return (
        f"{source or 'source not in the file'}, "
        f"{licence[0].strip(' .') if licence else 'licence not in the file'}"
    )


def analyse(folder: Path = LIBRARY, out: Path = SOUNDS) -> Library:
    """Work out what each sound of the library `folder` goes with, into `out`.

    And how loud to play it, and where it is from. The entries you changed there (by: user) stay.
    """
    try:
        old = read(out, Library).sounds
    except ValueError:  # as one that another version of the app wrote
        set_aside(out)
        old = []
    yours, found = {s.file: s for s in old if s.by == "user"}, []
    # Windows compares paths without regard to capital letters
    for f in sorted(folder.iterdir(), key=lambda f: f.name):
        if f.suffix.lower() not in SOUND_ENDINGS:
            continue
        words = {w.lower().removesuffix("s") for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+", f.stem)}
        rank, on = next(
            ((i, on) for i, (names, on) in enumerate(NAMES.items()) if words & {*names.split()}),
            (len(NAMES), []),
        )
        if not (s := yours.pop(f.name, None)):
            try:
                x = _played(SoundEffect(asset=f.name, at=0), f)
            except ValueError as err:
                log.warning("%s: %s: left out", f, err)
                continue
            s = Stock(
                file=f.name,
                on=on,
                seconds=round(len(x) / RATE, 2),
                credit=_credit(f),
                by="auto",
                volume=min(MOST_DB, round(EAR_DB - _ear(x) + _loudest(x))),
            )
            if not on:
                log.info(
                    "%s: never proposed, as its name does not say what it goes with (see "
                    "apps/pipeline/SFX.md)",
                    f,
                )
        # of two for the same moments, first one that needs no credit
        found.append((rank, "CC0" not in s.credit, s))
    for name in yours:
        log.warning("%s: no longer in %s, so your entry for it is dropped", name, folder)
    library = Library(sounds=[s for *_, s in sorted(found, key=lambda x: x[:2])])
    save(out, library)
    log.info("%d sounds of %s analysed, in %s", len(library.sounds), folder, out)
    return library


# ---------- proposals ----------


def _moments(cue: str, tl: Timeline, ov: Overlays) -> list[dict]:
    """The moments of the reel a cue stands for, each as an entry of sfx.json says when it is."""
    found: list[dict] = []
    want = f" {' '.join(normalize(cue))} "
    nth: Counter[str] = Counter()
    for o in ov.overlays:
        name = _name(o)
        nth[name] += 1
        if on := span(tl, o):
            quiet = not any(
                start < on[1] and end > on[0] and normalize(w.text)
                for w, start, end, _ in tl.words
            )
            shows = name if isinstance(o, Text) else Path(name).stem
            # an emoji with or without its "in colour" mark
            plain = [s.replace("\ufe0f", "") for s in (cue, shows)]
            meme = isinstance(o, Meme) or o.position == "overlapping"
            if {
                "confetti": isinstance(o, Icon) and o.confetti,
                "meme": meme and quiet,
                "reveal": o.enter == "fade-in",
                "graphic": o.enter == "slide-in",
            }.get(
                cue,
                cue not in CUES
                and (
                    want in f" {' '.join(normalize(shows))} "
                    if want.strip()
                    else plain[0] in plain[1]
                ),
            ):
                found.append(
                    {
                        "overlay": name,
                        "nth": nth[name],
                        "event": "start" if cue == "reveal" else "landed",
                    }
                )
    if cue not in CUES:
        found += [
            {"words": cue, "nth": k + 1, "event": "end"} for k in range(len(spoken(tl, cue)))
        ]
    for before, s in zip(tl.shots, tl.shots[1:]):
        if cue == "beat" and s.cut == "beat" or cue == "zoom" and s.crop_end:
            found.append({"at": s.start})
        elif cue == "scene" and s.scene != before.scene:
            found.append({"scene": s.scene})
    return found


def propose(
    tl: Timeline, ov: Overlays, library: Library, mine: list[SoundEffect]
) -> list[SoundEffect]:
    """The library's sounds on the moments they go with, in the reel's order.

    `mine` (the user's effects, which all stay) are among them. The library's first sounds, and
    each sound's first cues, go first; one within APART_S of another that is already there is left
    out.
    """
    found = []
    for i, s in enumerate(library.sounds):
        for j, cue in enumerate(s.on):
            for moment in _moments(cue, tl, ov):
                e = SoundEffect(asset=f"sfx/{s.file}", volume=s.volume, by="auto", **moment)
                t = when(e, tl, ov)
                if t is None:
                    continue
                near = " ".join(
                    w.text for w, start, end, _ in tl.words if start < t + 0.3 and end > t - 0.3
                )
                e.note = (
                    f'{f'"{near}", ' if near else ""}{t:.2f} s, for "{cue}". Sound: {s.credit}'
                )
                found.append((i, j, t, e))
    kept = [(t if (t := when(e, tl, ov)) is not None else np.inf, e) for e in mine]
    for _, _, t, e in sorted(found, key=lambda f: f[:3]):
        if all(abs(t - other) >= APART_S for other, _ in kept):
            kept.append((t, e))
    return [e for _, e in sorted(kept, key=lambda k: k[0])]


def write(edit: Path, folder: Path = LIBRARY, sounds: Path = SOUNDS) -> None:
    """Propose sound effects for the edit, into its sfx.json.

    Their sounds are from the library `folder`, analysed anew into `sounds`. They replace the ones
    proposed before (by: auto); yours (by: user) stay.
    """
    log.info("step sfx 1/1")
    # as the render shows it
    cut = with_own_shots(Cut.model_validate_json((edit / "cut.json").read_text()), edit)
    mine = [e for e in read(edit / "sfx.json", SoundEffects).effects if e.by == "user"]
    effects = propose(
        timeline(cut), read(edit / "overlays.json", Overlays), analyse(folder, sounds), mine
    )
    (edit / "sfx").mkdir(exist_ok=True)
    for name in {Path(e.asset).name for e in effects if e.by == "auto"}:
        shutil.copy2(folder / name, edit / "sfx" / name)
    save(edit / "sfx.json", SoundEffects(effects=effects), exclude_none=True)
    for e in effects:
        log.info("%s%s", "" if e.by == "auto" else "yours: ", f"{e.asset}: {e.note}")
    log.info(
        "%d sound effects proposed, %d of yours kept, in %s",
        sum(e.by == "auto" for e in effects),
        sum(e.by == "user" for e in effects),
        edit / "sfx.json",
    )
