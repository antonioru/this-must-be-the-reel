"""What the render would say of the ideas of a reel, without rendering.

check (`reel creative check`)
    What the render would say of overlays.json and sfx.json: what it refuses, what it leaves out,
    when each one shows, and how much they show in all (HOW MUCH), as creative/check.json
    (shared.Check). It copies the library files they name into the edit, and draws a frame of the
    reel with each overlay in place, and a second one near the end of a meme that stays over a
    second, into creative/check/: those that are missing or out of date.
candidate (`reel creative check --candidate FILE`)
    The same of a file with both lists, before they are saved: nothing is written.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
import wave
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from engine.ffmpeg import RATE
from engine.video.overlays import Drawer, NotInReelError, Shown
from engine.video.sfx import Heard, Mixer
from engine.video.timeline import Timeline
from shared import (
    Amount,
    Check,
    Cut,
    Faces,
    Icon,
    LeftOutEntry,
    Line,
    Meme,
    Overlay,
    Overlays,
    Reel,
    Refused,
    ShownEntry,
    SoundEffect,
    SoundEffects,
    Text,
    Warned,
    entry_key,
    load,
    memes_used,
    name_of,
    now,
    read,
    save,
    writing,
)
from shared.library import comes_from, copy_as, files_of, folders_for, pattern_of, pick

from .brief import Stills, files_in, lines, played, write_picture

log = logging.getLogger(__name__)

ALONE_S = 4  # a stretch this long with the presenter alone is told
JPEG = [cv2.IMWRITE_JPEG_QUALITY, 88]


def amount(shown: list[Shown], tl: Timeline) -> Amount:
    """How much the overlays show, in the measures SKILL.md gives of the owner's own reel."""
    # the reel's frames with something on them
    busy = np.zeros(sum(s.frames for s in tl.shots), bool)
    for p in shown:
        busy[round(p.start * tl.fps) : round(p.end * tl.fps)] = True
    # the stretches with the presenter alone: (frames, the frame each starts on)
    alone, run = [], 0
    for i, b in enumerate([*busy, True]):
        if not b:
            run += 1
        elif run:
            alone.append((run, i - run))
            run = 0
    assert sum(n for n, _ in alone) == len(busy) - busy.sum(), "a frame was counted twice, or lost"
    total = len(busy) / tl.fps
    return Amount(
        overlays=len(shown),
        seconds=round(total, 2),
        every_s=round(total / len(shown), 1) if shown else None,
        on_screen=round(float(busy.mean()), 3),
        alone=[
            (round(k / tl.fps, 2), round((k + n) / tl.fps, 2))
            for n, k in alone
            if n >= ALONE_S * tl.fps
        ],
    )


def how_much(a: Amount, shown: list[Shown]) -> str:
    """The same as a line of the check."""
    widths = sorted(p.o.width for p in shown if p.o.type != "meme")
    memes = sorted(round(p.end - p.start, 1) for p in shown if p.o.type == "meme")
    return (
        f"HOW MUCH: {a.overlays} overlays in {a.seconds:.0f} s"
        f"{f', one every {a.every_s:.1f} s' if a.every_s else ''}. Something is on screen "
        f"{100 * a.on_screen:.0f} % of the time. Stretches of {ALONE_S} s or more with the "
        f"presenter alone: {', '.join(f'{x:.1f}-{y:.1f} s' for x, y in a.alone) or 'none'}. "
        + (
            f"Icons and texts: {widths[len(widths) // 2]} of the width at the median, "
            f"{widths[0]} to {widths[-1]}. "
            if widths
            else "No icons or texts. "
        )
        + (f"Memes stay {', '.join(map(str, memes))} s." if memes else "No memes.")
    )


# ---------- the check ----------


def _from_library(e: Icon | Meme | SoundEffect, name: str, library: Path, to: Path) -> bool:
    """Copy the library's file that the entry calls `name` into `to`, in the format it asks for.

    That is its picture or its sound, or else the pattern behind it. False when the library has
    none.
    """
    src = (
        pick((f for d in folders_for(e) for f in files_in(library / d)), to)
        if name == e.asset
        else pattern_of(name, library)
    )
    if src is None:
        return False
    to.parent.mkdir(parents=True, exist_ok=True)
    try:
        copy_as(src, to)
    except subprocess.SubprocessError:  # it failed, or took too long
        raise ValueError(
            f"the library has it as {src.name}, which cannot be made a {to.suffix.lower()}: name "
            "that file"
        ) from None
    log.info("copied %s to %s", src, to)
    return True


def fetch(e: Overlay | SoundEffect, library: Path, to: Path, edit: Path | None = None) -> None:
    """The files an entry names, into the folder `to` when they are not there.

    Each comes from the edit, or else from the library. A ValueError says what is wrong with a
    name, or that there is no such file.
    """
    if isinstance(e, Text):
        return
    home = "sfx" if isinstance(e, SoundEffect) else "overlays"
    for name in files_of(e):
        if name != f"{home}/{Path(name).name}":  # nothing from elsewhere
            raise ValueError(f"its file goes in {home}/")
        if (to / name).exists():
            continue
        if edit and (edit / name).exists():
            (to / home).mkdir(parents=True, exist_ok=True)
            shutil.copy2(edit / name, to / name)
        elif not _from_library(e, name, library, to / name):
            raise ValueError(f"there is no file {name} in this reel")


def _wav(x: np.ndarray, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(to), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def examine(
    reel: Reel,
    tl: Timeline,
    cut: Cut,
    ovl: Overlays,
    sfx: SoundEffects,
    library: Path,
    pictures: Path | None = None,
    say: Callable[[str], None] = lambda _: None,
    heard: Path | None = None,
    only: str | None = None,
) -> tuple[Check, Drawer]:
    """What the render would say of `ovl` and `sfx` in the reel, each entry by itself.

    By itself, to name every one it would stop on and not the first: the check, without its frames,
    and the Drawer of the overlays that show. Their files are taken from the folder `pictures`,
    which gets those it does not have from the edit and the library; without it, from the edit
    itself. The folder `heard` gets each sound as the reel has it: from where it is heard, at its
    volume, with its fades. `only`: the key of the one entry to look at, the others being there for
    what it says of them.
    """
    at = pictures or reel.edit
    drawer = Drawer(tl, Overlays(), load(reel.faces, Faces), at)
    mixer = Mixer(tl, SoundEffects(), ovl, at)
    refused: list[Refused] = []
    left_out: list[LeftOutEntry] = []
    warnings: list[Warned] = []
    sounds: list[ShownEntry] = []
    for kind, entries in (("overlays", ovl.overlays), ("effects", sfx.effects)):
        for i, e in enumerate(entries):
            key, name = entry_key(e), name_of(e)
            if only and key != only:
                continue
            odd: list[str] = []
            try:
                fetch(e, library, at, reel.edit if pictures else None)
                found = mixer.add(e) if isinstance(e, SoundEffect) else drawer.add(e, odd.append)
            except NotInReelError as err:
                say(f"WARNING {kind}.{i} ({name}): {err}: left out")
                left_out.append(LeftOutEntry(key=key, name=name, why=str(err)))
                continue
            except (ValueError, OSError) as err:
                refused.append(Refused(key=key, name=name, error=str(err)))
                continue
            for text in odd:
                say(f"WARNING {kind}.{i} ({name}): {text}")
                warnings.append(Warned(key=key, text=text))
            say(f"INFO {kind}.{i} ({name}): {found}")
            if isinstance(found, Heard):
                sounds.append(
                    ShownEntry(key=key, start=round(found.start, 3), end=round(found.end, 3))
                )
                if heard:
                    _wav(found.sound, heard / f"{key}.wav")
    used = {Path(f).stem: where for f, where in memes_used(reel.root or reel.edit).items()}
    for e in ovl.overlays:
        stem = "" if isinstance(e, Text) else Path(e.asset).stem
        if where := next((w for meme, w in used.items() if comes_from(stem, meme)), None):
            warnings.append(
                Warned(
                    key=entry_key(e),
                    text="Already used in "
                    + ", ".join(
                        f"an earlier reel ({w})" if w.startswith("output/") else w for w in where
                    )
                    + ".",
                )
            )
    return Check(
        made_at=now(),
        cut_saved_at=cut.saved_at,
        ok=not refused,
        refused=refused,
        left_out=left_out,
        warnings=warnings,
        overlays=[ShownEntry(key=entry_key(p.o), start=p.start, end=p.end) for p in drawer.shown],
        sounds=sounds,
        lines=[
            Line(scene=x["scene"], start=x["start"], end=x["end"], text=" ".join(x["words"]))
            for x in lines(tl)
        ],
        amount=amount(drawer.shown, tl),
    ), drawer


def _last(reel: Reel, cut: Cut) -> Check | None:
    """The last check, when its frames still show the reel as it is cut, framed and coloured."""
    try:
        last, made = load(reel.check, Check), reel.check.stat().st_mtime
    except (OSError, ValueError):
        return None
    newer = any(
        f.exists() and f.stat().st_mtime > made for f in (reel.shots, reel.color, reel.faces)
    )
    return None if newer or last.cut_saved_at != cut.saved_at else last


def _frames_of(
    found: Check,
    ovl: Overlays,
    drawer: Drawer,
    last: Check | None,
    to: Path,
    at: Path,
    draw_them: bool | None,
    say: Callable[[str], None],
) -> None:
    """Puts the frames of the overlays into the check: those that are there and still hold.

    One that shows something else than now (another picture, or a neighbour that has come or gone
    since) is drawn again, as are the missing ones; with `draw_them` False it only goes, and with
    None it stays where it is.
    """
    stills = None

    def on(entries: list[ShownEntry], t: float) -> list[str]:
        return [x.key for x in entries if x.start <= t < x.end]

    for x, p in zip(found.overlays, drawer.shown):
        i = next(k for k, o in enumerate(ovl.overlays) if o is p.o)
        # in place, and still there
        times = {"": max(p.start, min(p.start + p.o.enter_dur + 0.1, p.end - 0.04))}
        # it plays on: how it looks near its end as well
        if p.o.type == "meme" and p.end - p.start > 1:
            times["-end"] = p.end - p.o.exit_dur - 0.08
        for which, t in times.items():
            f = to / f"{x.key}{which}.jpg"
            good = (
                last is not None
                and f.exists()
                and on(last.overlays, t) == on(found.overlays, t)
                and (
                    isinstance(p.o, Text) or (at / p.o.asset).stat().st_mtime <= f.stat().st_mtime
                )
            )
            if not good and draw_them:
                stills = stills or Stills(drawer.tl)
                f.parent.mkdir(parents=True, exist_ok=True)
                with writing(f) as part:
                    write_picture(part, stills(t, drawer), JPEG)
                good = True
            elif not good and draw_them is False:
                f.unlink(missing_ok=True)
            if good:
                setattr(x, "frame_end" if which else "frame", f"check/{f.name}")
                say(f"overlays.{i}: its frame at {t:.2f} s is {f}")


def check(
    reel: Reel,
    library: Path,
    frames: bool = True,
    candidate: Path | None = None,
    say: Callable[[str], None] = lambda _: None,
) -> Check:
    """Checks the edit's overlays and sounds into check.json, its frames into check/.

    A candidate, a file with both lists, is checked in their place, and nothing is written. `say`
    gets the lines a person reads.
    """
    if candidate:
        both = json.loads(candidate.read_text())
        if not isinstance(both, dict) or both.keys() - {"overlays", "effects"}:
            raise ValueError(f'{candidate} is not {{"overlays": […], "effects": […]}}')
        ovl = Overlays(overlays=both.get("overlays", []))
        sfx = SoundEffects(effects=both.get("effects", []))
    else:
        ovl, sfx = read(reel.overlays, Overlays), read(reel.sfx, SoundEffects)
    tl, cut = played(reel)
    last = _last(reel, cut)
    with tempfile.TemporaryDirectory() as d:
        pictures = Path(d) if candidate else None
        # without frames to draw, the pictures are only tried out: at half their size, in a third
        # of the time
        small = (
            tl
            if frames and not candidate
            else tl.model_copy(update=dict(width=tl.width // 2, height=tl.height // 2))
        )
        found, drawer = examine(
            reel,
            small,
            cut,
            ovl,
            sfx,
            library,
            pictures,
            say,
            None if candidate else reel.check_files,
        )
        for x, p in zip(found.overlays, drawer.shown):
            x.track = drawer.track(p)
            # as it is drawn: a text in the captions' letters, a picture without its margins
            if not candidate and not isinstance(p.o, Meme):
                pic = p.pics[0]
                a = pic[..., 3:]
                reel.check_files.mkdir(parents=True, exist_ok=True)
                write_picture(
                    reel.check_files / f"{x.key}.png",
                    np.concatenate([pic[..., :3] / np.maximum(a, 1e-3), a * 255], 2).round(),
                )
        for x in (*found.overlays, *found.sounds):
            x.media = next(
                (
                    f"check/{x.key}{ext}"
                    for ext in (".png", ".wav")
                    if (reel.check_files / f"{x.key}{ext}").exists()
                ),
                None,
            )
        _frames_of(
            found,
            ovl,
            drawer,
            last,
            reel.check_files,
            pictures or reel.edit,
            None if candidate else frames,
            say,
        )
    if not candidate:
        save(reel.check, found)
        # all was drawn again. What nothing names any more goes only now: the page showed it
        # meanwhile
        if last is None:
            named = {
                f
                for x in (*found.overlays, *found.sounds)
                for f in (x.media, x.frame, x.frame_end)
            }
            for f in reel.check_files.glob("*"):
                if f"check/{f.name}" not in named:
                    f.unlink()
    if drawer.shown:
        say(how_much(found.amount, drawer.shown))
    if found.refused:
        at = {
            entry_key(e): f"{kind}.{i}"
            for kind, es in (("overlays", ovl.overlays), ("effects", sfx.effects))
            for i, e in enumerate(es)
        }
        say(
            "\n".join(
                [
                    "REFUSED: the render would stop on each of these",
                    *(f"{at[r.key]} ({r.name}): {r.error}" for r in found.refused),
                ]
            )
        )
    else:
        say(
            f"OK: {len(drawer.shown)} of {len(ovl.overlays)} overlays show and the render would "
            f"accept all {len(sfx.effects)} sound effects (see above for any left out)"
        )
    return found
