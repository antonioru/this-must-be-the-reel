"""The pipeline's side of the creative analysis: what Claude starts from, and what the render would say of its proposals.
.claude/skills/creative-analysis/SKILL.md says what Claude does in between, and creative_run.py starts it.

brief      (`reel creative brief`) into creative/, beside the edit: brief.md (what the reel says and when, the script, the
           library, what was kept and turned down), storyboard/ (the reel's frames, scene by scene) and memes/ (a
           picture of each logo of the library)
check      (`reel creative check`) what the render would say of overlays.json and sfx.json, without rendering: what it
           refuses, what it leaves out, when each one shows, and how much they show in all (HOW MUCH), as
           creative/check.json (reel_ir.Check). It copies the library files they name into the edit, and draws a frame of
           the reel with each overlay in place, and a second one near the end of a meme that stays over a second, into
           creative/check/: those that are missing or out of date
candidate  (`reel creative check --candidate FILE`) the same of a file with both lists, before they are saved: nothing is written
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
import tempfile
import wave
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import cache
from itertools import accumulate
from pathlib import Path
from typing import Callable

import cv2
import numpy as np
import resvg_py
from reel_ir import (ROOT, Amount, Check, Color, Cut, Faces, Icon, LeftOutEntry, Line, Meme, Model, Overlay, Overlays, Project,
                     Refused, Removed, ShownEntry, Sound, SoundEffect, SoundEffects, Text, Warned, entry_key, memes_used, put,
                     save, with_own_shots)

from . import captions, language
from .config import find_inputs
from .overlays import Drawer, Shown, file_of
from .render import RATE, Timeline, _frames, crop_at, draw, grader, timeline
from .sfx import Mixer

log = logging.getLogger(__name__)

PAUSE_S = 0.3  # a silence this long between two words starts a new line of the brief
THUMB = 240  # px wide: a frame of the storyboard
ALONE_S = 4  # a stretch this long with the presenter alone is told
JPEG = [cv2.IMWRITE_JPEG_QUALITY, 88]


def read(file: Path, model: type[Model]):
    """A file of the edit; an empty one when there is none."""
    return model.model_validate_json(file.read_text()) if file.exists() else model()


def load(edit: Path) -> tuple[Timeline, Cut]:
    """The reel as the render plays it, and its cut."""
    if not (edit / "cut.json").exists():
        raise ValueError(f"{edit / 'cut.json'} not found. The analysis has not run yet.")
    cut = Cut.model_validate_json((edit / "cut.json").read_text())
    return timeline(with_own_shots(cut, edit), read(edit / "color.json", Color), read(edit / "sound.json", Sound)), cut


def name_of(e: Overlay | SoundEffect) -> str:
    return e.text if isinstance(e, Text) else e.asset


@cache
def pens():
    """styles.py of the creative-analysis skill: a pen for each style that icons are drawn in."""
    sys.path.append(str(ROOT / ".claude/skills/creative-analysis"))  # where hand.py is too, which it imports
    import styles

    return styles


class Stills:
    """Single frames of the reel, drawn as the render draws them but for the skin smoothing."""

    def __init__(self, tl: Timeline):
        self.tl, self.grade, self.paint = tl, grader(tl.color), captions.Painter(tl.width, tl.height)
        self.starts = list(accumulate((s.frames for s in tl.shots), initial=0))  # the frames the shots start on

    def __call__(self, t: float, overlays=None) -> np.ndarray:
        tl = self.tl
        n = min(int(t * tl.fps), self.starts[-1] - 1)
        i = max(k for k, f in enumerate(self.starts[:-1]) if f <= n)
        s = tl.shots[i]
        at = s.start + (n - self.starts[i]) * s.speed / tl.fps  # the recording's second on that frame
        frames = _frames(tl.source.path, at, 1, tl.source.width, tl.source.height)
        frame = next(frames)
        frames.close()
        img = self.grade(draw(frame, crop_at(s, at), tl.width, tl.height, s.crop_end is not None))
        higher = overlays(img, n / tl.fps) if overlays else 0
        mid = (n + 0.5) / tl.fps
        if page := next((p for p in tl.pages if p.start <= mid < p.end), None):
            self.paint(img, page.text, mid - page.start, higher)
        return img


def lines(tl: Timeline) -> list[dict]:
    """What the reel says, as lines: the words with no pause and no cut between them. Each has its scene, when it
    starts and ends (reel seconds), its words and when each starts, and what comes before it: the pause, the cuts."""
    starts = [f / tl.fps for f in accumulate((s.frames for s in tl.shots), initial=0)]
    out: list[dict] = []
    shot = end = None
    for w, a, b, scene in tl.words:
        k = max(i for i, t in enumerate(starts[:-1]) if t <= a + 1e-6)
        before = []
        if shot is not None:
            if a - end >= PAUSE_S:
                before.append(f"a pause of {a - end:.2f} s")
            for j in range(shot + 1, k + 1):
                was, now = tl.shots[j - 1], tl.shots[j]
                what = (f"to scene {now.scene}" if now.scene != was.scene else
                        f"a pause is cut out, {now.level}" if abs(was.end - now.start) > 1e-3 else
                        f"the picture goes {'closer' if now.crop.zoom > was.crop.zoom else 'wider'}, {now.level}")
                before.append(f"✂ a cut at {starts[j]:.2f} s ({what})")
        if shot is None or before:
            out.append(dict(scene=scene, start=a, end=b, words=[w.text], times=[a], before=before))
        else:
            out[-1]["words"].append(w.text)
            out[-1]["times"].append(a)
            out[-1]["end"] = b
        shot, end = k, b
    assert [x for line in out for x in line["words"]] == [w.text for w, *_ in tl.words], "a word was lost"
    return out


def _sheet(pics: list[np.ndarray], row: int = 5) -> np.ndarray:
    rows = [pics[i: i + row] for i in range(0, len(pics), row)]
    return np.vstack([np.hstack(r + [np.zeros_like(pics[0])] * ((row - len(r)) * (len(rows) > 1))) for r in rows])


def _listed(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")) if folder.is_dir() else []


def _write(to: Path, img: np.ndarray, how: list[int] = []) -> None:
    """cv2.imwrite, but where a folder's name has an accent too: there, on Windows, it writes nothing and says nothing."""
    to.write_bytes(cv2.imencode(to.suffix, img, how)[1])


def on_grey(img: np.ndarray) -> np.ndarray:
    """A picture as cv2 reads it, in three colours: what is transparent in it is grey, where black and white both show."""
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    alpha = img[..., 3:] / np.float32(255) if img.shape[2] == 4 else 1  # half the memory: a logo can have 5000 x 5000 pixels
    return (img[..., :3] * alpha + 128 * (1 - alpha)).astype(np.uint8)


def _logos(library: Path, out: Path) -> list[str]:
    """A row of the brief for each logo of the library, and the logo on grey, where black and white both show, into out."""
    rows = []
    for f in _listed(library / "logos"):
        try:
            data = bytes(resvg_py.svg_to_bytes(svg_string=f.read_text(), width=240, height=7200, dpi=96)) if f.suffix.lower() == ".svg" else f.read_bytes()
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        except (ValueError, OSError, cv2.error):  # the last one: an empty file, or one that says it has billions of pixels
            img = None
        # as in web.py: a reel draws it by its width, so one that is very thin and high would take gigabytes there
        if img is None or img.dtype != np.uint8 or img.shape[0] > 30 * img.shape[1]:
            rows.append(f"| {f.name} | not a picture that can be used | |")
            continue
        h, w = img.shape[:2]
        _write(out / f"logo-{f.stem}.png", on_grey(img))
        name = f.name if f.suffix.lower() in (".svg", ".png") else f"{f.stem}.png"
        rows.append(f"| `overlays/{name}` | {w / h:.2f} times as wide as high | `memes/logo-{f.stem}.png` |")
    return rows


def _told(e: Overlay | SoundEffect) -> str:
    """An entry in a line of the brief."""
    on = next(((k, v) for k in ("words", "overlay", "scene", "at") if (v := getattr(e, k, None)) is not None))
    return f"- `{name_of(e)}`, {on[0]} {json.dumps(on[1], ensure_ascii=False)}{': ' * bool(e.note)}{' '.join(e.note.split())}"


def _script(project: Path | None) -> Path:
    """The script the reel was recorded from: the project's, or the one that its analysis wrote; without a project, that of input/."""
    if project is None:
        return find_inputs(Path("input")).script
    f = project / (Project.load(project).script or "analysis/script.generated.md")
    if not f.exists():
        raise ValueError(f"no {f.name}")
    return f


def brief(edit: Path, out: Path, library: Path, sounds: Path, project: Path | None = None) -> None:
    """Writes the brief for `edit` into `out`."""
    for d in ("storyboard", "memes"):
        shutil.rmtree(out / d, ignore_errors=True)
        (out / d).mkdir(parents=True)
    tl, _ = load(edit)
    stills = Stills(tl)
    total = stills.starts[-1] / tl.fps
    said = lines(tl)
    md = ["# The brief for the creative analysis", "",
          f"The reel is {total:.2f} s long, {tl.width}×{tl.height} px, {tl.fps:g} frames a second. Every time below is a "
          "second of the reel.", "",
          *([f"It is spoken in the language `{language.current}` (ISO 639-1). Every word that you put on the screen is in that language too, "
             "also one in a drawing or in a meme. The pen of the drawings (`write()`) has no accents and no other alphabet: a word that needs them goes in "
             "an overlay of the kind `text`, and is never spelled without them.", ""] if language.current != "en" else []),
          "## What the reel says, and when", "",
          "A line is what is said with no pause and no cut in it, spelled as the captions show it. Under a line: the second that each "
          "of its words starts at, how much of the frame is free above the head by then, and what comes before the next line. "
          "`until: \"cut\"` ends an overlay on the next ✂. Each scene has a picture of its frames, one per line, each marked with the "
          "second its line starts on.", ""]
    heads = Drawer(tl, Overlays(), read_faces(edit) if (edit / "faces.json").exists() else Faces(faces=[]), edit)
    for scene in dict.fromkeys(x["scene"] for x in said):
        mine = [x for x in said if x["scene"] == scene]
        spans = [(a, b) for s, a, b in zip(tl.shots, stills.starts, stills.starts[1:]) if s.scene == scene]
        md += [f"### {scene}: {spans[0][0] / tl.fps:.2f}-{spans[-1][1] / tl.fps:.2f} s (`storyboard/{scene}.jpg`)", ""]
        pics = []
        for x in mine:
            md += [f"    ({'; '.join(x['before'])})"] * bool(x["before"] and x is not said[0])
            when = ", ".join(f"{w.strip(',.')} {t:.2f}" for w, t in zip(x["words"], x["times"]))
            room = f"; {max(0, round(min(heads._head(t)[3] for t in x['times']) * tl.height))} px above the head" if heads.faces.size else ""
            md += [f"- {x['start']:.2f}-{x['end']:.2f} s: {' '.join(x['words'])}", f"    ({when}{room})"]
            pic = cv2.resize(stills((x["start"] + x["end"]) / 2), (THUMB, round(THUMB * tl.height / tl.width)),
                             interpolation=cv2.INTER_AREA)
            for colour, thick in (((0, 0, 0), 5), ((255, 255, 255), 2)):
                cv2.putText(pic, f"{x['start']:.1f} s", (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.75, colour, thick, cv2.LINE_AA)
            pics.append(pic)
        _write(out / "storyboard" / f"{scene}.jpg", _sheet(pics), [cv2.IMWRITE_JPEG_QUALITY, 88])
        md += [""]
    md += [f"The reel ends {total - said[-1]['end']:.2f} s after its last word.", "", "## The script", ""]
    try:
        script = _script(project)
        md += [f"`{script.name}`, made from the recording: names are as they were heard." if script.name == "script.generated.md" else
               f"`{script.name}`, as it was written before the recording. The presenter may have said it differently: "
               "the lines above are what the reel says. Words in [brackets] are the author's directions for what "
               "should be on screen there.", "", "```", script.read_text().strip(), "```", ""]
    except ValueError as e:
        md += [f"None was found ({e}).", ""]
    md += ["## The library", "", "### Memes", "",
           "The library's memes are not used again, in no reel: every video gets fresh ones. Where a moment wants a meme, find one on "
           "the web that is not in this list, under another name either.", "",
           *([f"- {f.stem}" for f in _listed(library / "memes")] or ["(none yet)"]), "", "### Logos", "",
           "Name one in `overlays.json` as an icon, as the first column has it: the check copies it into the edit. Its "
           "picture is on grey here; the file has no background of its own unless you see one.", "",
           "| name it | shape | its picture |", "|---|---|---|",
           *(_logos(library, out / "memes") or ["| (none) | | |"]), "", "### Sounds", "",
           "Name one in `sfx.json` as the first column has it. `volume` is what the library's analysis gives it, for "
           "all the sounds to seem about as loud. `apps/pipeline/SFX.md` says what each one sounds like.", "",
           "| name it | lasts | volume | made for | from |", "|---|---|---|---|---|"]
    stock = json.loads(sounds.read_text())["sounds"] if sounds.exists() else []
    md += [f"| `sfx/{s['file']}` | {s['seconds']} s | {s['volume']:g} | {', '.join(s['on']) or 'nothing by its name'} | "
           f"{s['credit']} |" for s in stock] or ["| (none: run `reel sfx` or `reel analyze` first) | | | | |"]
    ovl, sfx = read(edit / "overlays.json", Overlays).overlays, read(edit / "sfx.json", SoundEffects).effects
    kept = [e for e in (*ovl, *sfx) if e.by == "user"]
    md += ["", "## The edit as it stands", "",
           f"`overlays.json` has {len(ovl)} overlays and `sfx.json` has {len(sfx)} sound effects.", ""]
    if kept:
        md += ["Kept by the reel's owner, or made by hand. They stay as they are: add around them.", "", *map(_told, kept), ""]
    no = read(out / "removed.json", Removed)
    if gone := [*no.overlays, *no.effects]:
        md += ["## Turned down", "", "The reel's owner took these out: do not propose these again.", "", *map(_told, gone), ""]
    (out / "brief.md").write_text("\n".join(md))
    log.info("%s: %d lines in %d scenes, %.2f s", out / "brief.md", len(said), len({x["scene"] for x in said}), total)


def amount(shown: list[Shown], tl: Timeline) -> Amount:
    """How much the overlays show, in the measures SKILL.md gives of the owner's own reel."""
    busy = np.zeros(sum(s.frames for s in tl.shots), bool)  # the reel's frames with something on them
    for p in shown:
        busy[round(p.start * tl.fps):round(p.end * tl.fps)] = True
    alone, run = [], 0  # the stretches with the presenter alone: (frames, the frame each starts on)
    for i, b in enumerate([*busy, True]):
        if not b:
            run += 1
        elif run:
            alone.append((run, i - run))
            run = 0
    assert sum(n for n, _ in alone) == len(busy) - busy.sum(), "a frame was counted twice, or lost"
    total = len(busy) / tl.fps
    return Amount(overlays=len(shown), seconds=round(total, 2), every_s=round(total / len(shown), 1) if shown else None,
                  on_screen=round(float(busy.mean()), 3),
                  alone=[(round(k / tl.fps, 2), round((k + n) / tl.fps, 2)) for n, k in alone if n >= ALONE_S * tl.fps])


def how_much(a: Amount, shown: list[Shown]) -> str:
    """The same as a line of the check."""
    widths = sorted(p.o.width for p in shown if p.o.type != "meme")
    memes = sorted(round(p.end - p.start, 1) for p in shown if p.o.type == "meme")
    return (f"HOW MUCH: {a.overlays} overlays in {a.seconds:.0f} s"
            f"{f', one every {a.every_s:.1f} s' if a.every_s else ''}. Something is on screen {100 * a.on_screen:.0f} % of the "
            f"time. Stretches of {ALONE_S} s or more with the presenter alone: "
            f"{', '.join(f'{x:.1f}-{y:.1f} s' for x, y in a.alone) or 'none'}. "
            + (f"Icons and texts: {widths[len(widths) // 2]} of the width at the median, {widths[0]} to {widths[-1]}. "
               if widths else "No icons or texts. ")
            + (f"Memes stay {', '.join(map(str, memes))} s." if memes else "No memes."))


# ---------- the check ----------


def _from_library(asset: str, folders: tuple[str, ...], library: Path, to: Path) -> bool:
    """The library's file of that name into `to`, in the format the name asks for; False when it has none."""
    found = [f for d in folders for f in _listed(library / d) if f.stem == to.stem]
    src = next((f for f in found if f.suffix.lower() == to.suffix.lower()), found[0] if found else None)
    if src is None:
        return False
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(f".{to.name}")  # whole, or not there
    if src.suffix.lower() == to.suffix.lower():
        shutil.copyfile(src, part)  # what is in it alone: a copy of one that is locked is locked, and cannot get its name
    elif subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), *(["-frames:v", "1", "-update", "1"] if
                         to.suffix.lower() == ".png" else []), str(part)], capture_output=True).returncode:
        part.unlink(missing_ok=True)
        raise ValueError(f"the library has it as {src.name}, which cannot be made a {to.suffix.lower()}: name that file")
    put(part, to)
    log.info("copied %s to %s", src, to)
    return True


def fetch(e: Overlay | SoundEffect, library: Path, to: Path, edit: Path | None = None) -> None:
    """The file an entry names, into the folder `to` when it is not there: from the edit, or else from the library. A
    ValueError says what is wrong with the name, or that there is no such file."""
    if isinstance(e, Text):
        return
    home, folders = ("sfx", ("sfx",)) if isinstance(e, SoundEffect) else \
        ("overlays", ("logos", "memes") if isinstance(e, Icon) else ("memes",))
    if e.asset != f"{home}/{Path(e.asset).name}":  # nothing from elsewhere
        raise ValueError(f"its file goes in {home}/")
    if (to / e.asset).exists():
        return
    if edit and (edit / e.asset).exists():
        (to / home).mkdir(parents=True, exist_ok=True)
        shutil.copy2(edit / e.asset, to / e.asset)
    elif not _from_library(e.asset, folders, library, to / e.asset):
        file_of(e, to)  # says that there is none


@contextmanager
def _heard():
    """What the Drawer and the Mixer log meanwhile, as (level, message), in place of the log."""
    said: list[tuple[int, str]] = []
    of, ear = logging.getLogger(__package__), logging.Handler(logging.INFO)
    ear.emit = lambda r: said.append((r.levelno, r.getMessage()))
    was = of.level, of.propagate
    of.addHandler(ear)
    of.setLevel(logging.INFO)
    of.propagate = False
    try:
        yield said
    finally:
        of.removeHandler(ear)
        of.setLevel(was[0])
        of.propagate = was[1]


def _wav(x: np.ndarray, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(to), "wb") as f:
        f.setnchannels(2), f.setsampwidth(2), f.setframerate(RATE)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def examine(edit: Path, tl: Timeline, cut: Cut, ovl: Overlays, sfx: SoundEffects, library: Path, project: Path | None,
            pictures: Path | None = None, say: Callable[[str], None] = lambda _: None, heard: Path | None = None,
            only: str | None = None) -> tuple[Check, list[Shown]]:
    """What the render would say of `ovl` and `sfx` in the reel of `edit`, each entry by itself, to name every one it would stop
    on and not the first: the check, without its frames, and the overlays that show. Their files are taken from the folder
    `pictures`, which gets those it does not have from the edit and the library; without it, from the edit itself. The folder
    `heard` gets each sound as the reel has it: from where it is heard, at its volume, with its fades. `only`: the key of the one
    entry to look at, the others being there for what it says of them."""
    at, faces = pictures or edit, read_faces(edit)
    refused, left_out, warnings, shown, sounds = [], [], [], [], []
    for kind, entries in (("overlays", ovl.overlays), ("effects", sfx.effects)):
        for i, e in enumerate(entries):
            key, name = entry_key(e), name_of(e)
            if only and key != only:
                continue
            try:
                fetch(e, library, at, edit if pictures else None)
                with _heard() as said:
                    made = Drawer(tl, Overlays(overlays=[e]), faces, at).shown if kind == "overlays" else \
                        Mixer(tl, SoundEffects(effects=[e]), ovl, at).played
            except (ValueError, OSError) as err:
                refused.append(Refused(key=key, name=name, error=str(err).removeprefix(f"{kind}.0 ({name}): ")))
                continue
            for level, text in said:
                text = text.removeprefix(f"{kind}.0 ({name}): ")
                say(f"{logging.getLevelName(level)} {kind}.{i} ({name}): {text}")
                if level >= logging.WARNING and made:
                    warnings.append(Warned(key=key, text=text))
                elif level >= logging.WARNING:
                    left_out.append(LeftOutEntry(key=key, name=name, why=text.removesuffix(": left out")))
            if kind == "overlays":
                shown += made
            else:
                sounds += [ShownEntry(key=key, start=round(t, 3), end=round(t + len(x) / RATE, 3)) for t, x in made]
                for _, x in made if heard else ():
                    _wav(x, heard / f"{key}.wav")
    used = {Path(f).stem: where for f, where in memes_used(project or edit).items()}
    for e in ovl.overlays:
        stem = "" if isinstance(e, Text) else Path(e.asset).stem
        if where := next((w for meme, w in used.items() if stem == meme or stem.startswith(f"{meme}-")), None):
            warnings.append(Warned(key=entry_key(e), text="Already used in " + ", ".join(
                f"an earlier reel ({w})" if w.startswith("output/") else w for w in where) + "."))
    return Check(made_at=now(), cut_saved_at=cut.saved_at, ok=not refused, refused=refused, left_out=left_out, warnings=warnings,
                 overlays=[ShownEntry(key=entry_key(p.o), start=p.start, end=p.end) for p in shown], sounds=sounds,
                 lines=[Line(scene=x["scene"], start=x["start"], end=x["end"], text=" ".join(x["words"])) for x in lines(tl)],
                 amount=amount(shown, tl)), shown


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_faces(edit: Path) -> Faces:
    return Faces.model_validate_json((edit / "faces.json").read_text())


def _last(edit: Path, out: Path, cut: Cut) -> Check | None:
    """The last check, when its frames still show the reel as it is cut, framed and coloured."""
    try:
        last, made = Check.model_validate_json((out / "check.json").read_text()), (out / "check.json").stat().st_mtime
    except (OSError, ValueError):
        return None
    newer = any(f.exists() and f.stat().st_mtime > made for f in (edit / n for n in ("shots.json", "color.json", "faces.json")))
    return None if newer or last.cut_saved_at != cut.saved_at else last


def _frames_of(found: Check, ovl: Overlays, drawer: Drawer, last: Check | None, out: Path, at: Path, draw_them: bool | None,
               say: Callable[[str], None]) -> None:
    """Puts the frames of the overlays into the check: those that are there and still hold. One that shows something
    else than now (another picture, or a neighbour that has come or gone since) is drawn again, as are the missing ones; with
    `draw_them` False it only goes, and with None it stays where it is."""
    stills = None

    def on(entries: list[ShownEntry], t: float) -> list[str]:
        return [x.key for x in entries if x.start <= t < x.end]
    for x, p in zip(found.overlays, drawer.shown):
        i = next(k for k, o in enumerate(ovl.overlays) if o is p.o)
        times = {"": max(p.start, min(p.start + p.o.enter_dur + 0.1, p.end - 0.04))}  # in place, and still there
        if p.o.type == "meme" and p.end - p.start > 1:  # it plays on: how it looks near its end as well
            times["-end"] = p.end - p.o.exit_dur - 0.08
        for which, t in times.items():
            f = out / "check" / f"{x.key}{which}.jpg"
            good = last is not None and f.exists() and on(last.overlays, t) == on(found.overlays, t) and (
                isinstance(p.o, Text) or (at / p.o.asset).stat().st_mtime <= f.stat().st_mtime)
            if not good and draw_them:
                stills = stills or Stills(drawer.tl)
                f.parent.mkdir(parents=True, exist_ok=True)
                _write(part := f.with_name(f".{f.name}"), stills(t, drawer), JPEG)
                put(part, f)
                good = True
            elif not good and draw_them is False:
                f.unlink(missing_ok=True)
            if good:
                setattr(x, "frame_end" if which else "frame", f"check/{f.name}")
                say(f"overlays.{i}: its frame at {t:.2f} s is {f}")


def check(edit: Path, out: Path, library: Path, project: Path | None = None, frames: bool = True, candidate: Path | None = None,
          say: Callable[[str], None] = lambda _: None) -> Check:
    """Checks the edit's overlays and sounds into out/check.json, its frames into out/check/. A candidate, a file with both
    lists, is checked in their place, and nothing is written. `say` gets the lines a person reads."""
    if candidate:
        both = json.loads(candidate.read_text())
        if not isinstance(both, dict) or both.keys() - {"overlays", "effects"}:
            raise ValueError(f'{candidate} is not {{"overlays": […], "effects": […]}}')
        ovl, sfx = Overlays(overlays=both.get("overlays", [])), SoundEffects(effects=both.get("effects", []))
    else:
        ovl, sfx = read(edit / "overlays.json", Overlays), read(edit / "sfx.json", SoundEffects)
    tl, cut = load(edit)
    last = _last(edit, out, cut)
    with tempfile.TemporaryDirectory() as d:
        pictures = Path(d) if candidate else None
        # without frames to draw, the pictures are only tried out: at half their size, in a third of the time
        small = tl if frames and not candidate else tl.model_copy(update=dict(width=tl.width // 2, height=tl.height // 2))
        found, shown = examine(edit, small, cut, ovl, sfx, library, project, pictures, say, None if candidate else out / "check")
        drawer = Drawer(small, Overlays(), read_faces(edit), edit)
        drawer.shown = shown  # made one by one above: not twice
        for x, p in zip(found.overlays, shown):
            x.track = drawer.track(p)
            if not candidate and not isinstance(p.o, Meme):  # as it is drawn: a text in the captions' letters, a picture without its margins
                a = p.pic[..., 3:]
                (out / "check").mkdir(parents=True, exist_ok=True)
                _write(out / "check" / f"{x.key}.png", np.concatenate([p.pic[..., :3] / np.maximum(a, 1e-3), a * 255], 2).round())
        for x in (*found.overlays, *found.sounds):
            x.media = next((f"check/{x.key}{ext}" for ext in (".png", ".wav") if (out / "check" / f"{x.key}{ext}").exists()), None)
        _frames_of(found, ovl, drawer, last, out, pictures or edit, None if candidate else frames, say)
    if not candidate:
        save(out / "check.json", found)
        if last is None:  # all was drawn again. What nothing names any more goes only now: the page showed it meanwhile
            named = {f for x in (*found.overlays, *found.sounds) for f in (x.media, x.frame, x.frame_end)}
            for f in (out / "check").glob("*"):
                if f"check/{f.name}" not in named:
                    f.unlink()
    if shown:
        say(how_much(found.amount, shown))
    if found.refused:
        at = {entry_key(e): f"{kind}.{i}" for kind, es in (("overlays", ovl.overlays), ("effects", sfx.effects)) for i, e in enumerate(es)}
        say("\n".join(["REFUSED: the render would stop on each of these",
                       *(f"{at[r.key]} ({r.name}): {r.error}" for r in found.refused)]))
    else:
        say(f"OK: {len(shown)} of {len(ovl.overlays)} overlays show and the render would accept all {len(sfx.effects)} sound "
            "effects (see above for any left out)")
    return found
