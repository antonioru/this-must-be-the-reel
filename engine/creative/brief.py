"""What Claude starts from to make the ideas of a reel (`reel creative brief`).

Into creative/, beside the edit: brief.md (what the reel says and when, the script, the library,
what was kept and turned down), storyboard/ (the reel's frames, scene by scene) and memes/ (a
picture of each logo of the library). engine/creative/skill/SKILL.md says what Claude does with
them, ideas.py starts it, and check.py looks at what it made.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from collections.abc import Sequence
from itertools import accumulate
from pathlib import Path

import cv2
import numpy as np
import resvg_py

from engine import language
from engine.config import find_inputs
from engine.video import captions
from engine.video.overlays import Drawer
from engine.video.render import draw, grader, read_frames
from engine.video.timeline import Timeline, crop_at, timeline
from shared import (
    Color,
    Cut,
    Faces,
    Overlay,
    Overlays,
    Project,
    Reel,
    Removed,
    Sound,
    SoundEffect,
    SoundEffects,
    load,
    name_of,
    read,
    with_own_shots,
)
from shared.library import asset_of

log = logging.getLogger(__name__)

PAUSE_S = 0.3  # a silence this long between two words starts a new line of the brief
THUMB = 240  # px wide: a frame of the storyboard
AROUND_S = 3  # the words this close to a moment are told with it


def played(reel: Reel) -> tuple[Timeline, Cut]:
    """The reel as the render plays it, and its cut."""
    if not reel.cut.exists():
        raise ValueError(f"{reel.cut} not found. The analysis has not run yet.")
    cut = load(reel.cut, Cut)
    return timeline(
        with_own_shots(cut, reel.shots), read(reel.color, Color), read(reel.sound, Sound)
    ), cut


class Stills:
    """Single frames of the reel, drawn as the render draws them but for the skin smoothing."""

    def __init__(self, tl: Timeline) -> None:
        self.tl = tl
        self.grade = grader(tl.color)
        self.paint = captions.Painter(tl.width, tl.height)
        # the frames the shots start on
        self.starts = list(accumulate((s.frames for s in tl.shots), initial=0))

    def __call__(self, t: float, overlays: Drawer | None = None) -> np.ndarray:
        """The frame at second `t` of the reel, with its caption and its `overlays`."""
        tl = self.tl
        n = min(int(t * tl.fps), self.starts[-1] - 1)
        i = max(k for k, f in enumerate(self.starts[:-1]) if f <= n)
        s = tl.shots[i]
        # the recording's second on that frame
        at = s.start + (n - self.starts[i]) * s.speed / tl.fps
        frames = read_frames(tl.source.path, at, 1, tl.source.width, tl.source.height)
        frame = next(frames)
        frames.close()
        img = self.grade(draw(frame, crop_at(s, at), tl.width, tl.height, s.crop_end is not None))
        higher = overlays(img, n / tl.fps) if overlays else 0
        mid = (n + 0.5) / tl.fps
        if page := next((p for p in tl.pages if p.start <= mid < p.end), None):
            self.paint(img, page.text, mid - page.start, higher)
        return img


def lines(tl: Timeline) -> list[dict]:
    """What the reel says, as lines: the words with no pause and no cut between them.

    Each has its scene, when it starts and ends (reel seconds), its words and when each starts, and
    what comes before it: the pause, the cuts.
    """
    starts = [f / tl.fps for f in accumulate((s.frames for s in tl.shots), initial=0)]
    out: list[dict] = []
    last: tuple[int, float] | None = None  # the word before: its shot, and when it ends
    for w, a, b, scene in tl.words:
        k = max(i for i, t in enumerate(starts[:-1]) if t <= a + 1e-6)
        before = []
        if last:
            shot, end = last
            if a - end >= PAUSE_S:
                before.append(f"a pause of {a - end:.2f} s")
            for j in range(shot + 1, k + 1):
                old, new = tl.shots[j - 1], tl.shots[j]
                what = (
                    f"to scene {new.scene}"
                    if new.scene != old.scene
                    else f"a pause is cut out, {new.level}"
                    if abs(old.end - new.start) > 1e-3
                    else (
                        "the picture goes "
                        f"{'closer' if new.crop.zoom > old.crop.zoom else 'wider'}, {new.level}"
                    )
                )
                before.append(f"✂ a cut at {starts[j]:.2f} s ({what})")
        if not last or before:
            out.append(dict(scene=scene, start=a, end=b, words=[w.text], times=[a], before=before))
        else:
            out[-1]["words"].append(w.text)
            out[-1]["times"].append(a)
            out[-1]["end"] = b
        last = k, b
    assert [x for line in out for x in line["words"]] == [w.text for w, *_ in tl.words], (
        "a word was lost"
    )
    return out


def around(tl: Timeline, t: float) -> str:
    """What is said around second `t` of the reel, with [HERE] where that is."""
    return " ".join(
        "[HERE] " * after
        + " ".join(
            w.text
            for w, start, _, _ in tl.words
            if (start >= t) == after and abs(start - t) < AROUND_S
        )
        for after in (False, True)
    )


def contact_sheet(pics: list[np.ndarray], row: int = 5) -> np.ndarray:
    """The pictures, all of one size, in rows of `row` on one sheet."""
    rows = [pics[i : i + row] for i in range(0, len(pics), row)]
    return np.vstack(
        [
            np.hstack(r + [np.zeros_like(pics[0])] * ((row - len(r)) * (len(rows) > 1)))
            for r in rows
        ]
    )


def files_in(folder: Path) -> list[Path]:
    """The files of a folder but the hidden ones, by name. None when there is no such folder."""
    return (
        sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
        if folder.is_dir()
        else []
    )


def write_picture(to: Path, img: np.ndarray, how: Sequence[int] = ()) -> None:
    """Write a picture as cv2.imwrite does, but where a folder's name has an accent too.

    There, on Windows, cv2.imwrite writes nothing and says nothing.
    """
    to.write_bytes(cv2.imencode(to.suffix, img, how)[1])


def on_grey(img: np.ndarray) -> np.ndarray:
    """A picture as cv2 reads it, in three colours.

    What is transparent in it is grey, where black and white both show.
    """
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    # half the memory: a logo can have 5000 x 5000 pixels
    alpha = img[..., 3:] / np.float32(255) if img.shape[2] == 4 else 1
    return (img[..., :3] * alpha + 128 * (1 - alpha)).astype(np.uint8)


def _logos(library: Path, out: Path) -> list[str]:
    """A row of the brief for each logo of the library, and a picture of each into `out`.

    The logo is on grey there, where black and white both show.
    """
    rows = []
    for f in files_in(library / "logos"):
        try:
            data = (
                bytes(
                    resvg_py.svg_to_bytes(svg_string=f.read_text(), width=240, height=7200, dpi=96)
                )
                if f.suffix.lower() == ".svg"
                else f.read_bytes()
            )
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        except (ValueError, OSError, cv2.error):
            # the last one: an empty file, or one that says it has billions of pixels
            img = None
        # as in web_search.py: a reel draws it by its width, so one that is very thin and high
        # would take gigabytes there
        if img is None or img.dtype != np.uint8 or img.shape[0] > 30 * img.shape[1]:
            rows.append(f"| {f.name} | not a picture that can be used | |")
            continue
        h, w = img.shape[:2]
        write_picture(out / f"logo-{f.stem}.png", on_grey(img))
        rows.append(
            f"| `{asset_of(f)}` | {w / h:.2f} times as wide as high | `memes/logo-{f.stem}.png` |"
        )
    return rows


def _told(e: Overlay | SoundEffect) -> str:
    """An entry in a line of the brief."""
    on = next(
        (k, v)
        for k in ("words", "overlay", "scene", "at")
        if (v := getattr(e, k, None)) is not None
    )
    return (
        f"- `{name_of(e)}`, {on[0]} "
        f"{json.dumps(on[1], ensure_ascii=False)}{': ' * bool(e.note)}{' '.join(e.note.split())}"
    )


def _script(reel: Reel) -> Path:
    """The script the reel was recorded from: the project's, or the one that its analysis wrote.

    Without a project, that of input/.
    """
    if reel.root is None:
        f = find_inputs(Path("input")).script
    else:
        f = reel.script if Project.load(reel.root).script else reel.made_script
    if f is None or not f.exists():
        raise ValueError(f"no {f.name if f else 'script'}")
    return f


def _scene(
    scene: str, said: list[dict], stills: Stills, heads: Drawer, storyboard: Path
) -> list[str]:
    """What the brief says of a scene: its lines, when their words start, the room above the head.

    Writes the scene's picture into `storyboard`, with a frame for each line. `said` has the lines
    of the whole reel.
    """
    tl = stills.tl
    mine = [x for x in said if x["scene"] == scene]
    spans = [
        (a, b) for s, a, b in zip(tl.shots, stills.starts, stills.starts[1:]) if s.scene == scene
    ]
    md = [
        f"### {scene}: {spans[0][0] / tl.fps:.2f}-{spans[-1][1] / tl.fps:.2f} s "
        f"(`storyboard/{scene}.jpg`)",
        "",
    ]
    pics = []
    for x in mine:
        md += [f"    ({'; '.join(x['before'])})"] * bool(x["before"] and x is not said[0])
        when = ", ".join(f"{w.strip(',.')} {t:.2f}" for w, t in zip(x["words"], x["times"]))
        room = (
            f"; {max(0, round(min(heads.head_at(t)[3] for t in x['times']) * tl.height))} px "
            "above the head"
            if heads.faces.size
            else ""
        )
        md += [
            f"- {x['start']:.2f}-{x['end']:.2f} s: {' '.join(x['words'])}",
            f"    ({when}{room})",
        ]
        pic = cv2.resize(
            stills((x["start"] + x["end"]) / 2),
            (THUMB, round(THUMB * tl.height / tl.width)),
            interpolation=cv2.INTER_AREA,
        )
        for colour, thick in (((0, 0, 0), 5), ((255, 255, 255), 2)):
            cv2.putText(
                pic,
                f"{x['start']:.1f} s",
                (8, 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                colour,
                thick,
                cv2.LINE_AA,
            )
        pics.append(pic)
    write_picture(
        storyboard / f"{scene}.jpg",
        contact_sheet(pics),
        [cv2.IMWRITE_JPEG_QUALITY, 88],
    )
    return [*md, ""]


def brief(reel: Reel, library: Path) -> None:
    """Writes the brief for the reel's edit, with its pictures."""
    out = reel.creative
    for d in ("storyboard", "memes"):
        shutil.rmtree(out / d, ignore_errors=True)
        (out / d).mkdir(parents=True)
    tl, _ = played(reel)
    stills = Stills(tl)
    total = stills.starts[-1] / tl.fps
    said = lines(tl)
    md = [
        "# The brief for the creative analysis",
        "",
        f"The reel is {total:.2f} s long, {tl.width}×{tl.height} px, {tl.fps:g} frames a second. "
        "Every time below is a "
        "second of the reel.",
        "",
        *(
            [
                f"It is spoken in the language `{language.current}` (ISO 639-1). Every word that "
                "you put on the screen is in that language too, "
                "also one in a drawing or in a meme. The pen of the drawings (`write()`) has no "
                "accents and no other alphabet: a word that needs them goes in an overlay of the "
                "kind `text`, and is never spelled without them.",
                "",
            ]
            if language.current != "en"
            else []
        ),
        "## What the reel says, and when",
        "",
        "A line is what is said with no pause and no cut in it, spelled as the captions show it. "
        "Under a line: the second that each of its words starts at, how much of the frame is "
        "free above the head by then, and what comes before the next line. "
        '`until: "cut"` ends an overlay on the next ✂. Each scene has a picture of its frames, '
        "one per line, each marked with the "
        "second its line starts on.",
        "",
    ]
    heads = Drawer(
        tl,
        Overlays(),
        load(reel.faces, Faces) if reel.faces.exists() else Faces(faces=[]),
        reel.edit,
    )
    for scene in dict.fromkeys(x["scene"] for x in said):
        md += _scene(scene, said, stills, heads, out / "storyboard")
    md += [
        f"The reel ends {total - said[-1]['end']:.2f} s after its last word.",
        "",
        "## The script",
        "",
    ]
    try:
        script = _script(reel)
        md += [
            f"`{script.name}`, made from the recording: names are as they were heard."
            if script.name == reel.made_script.name
            else (
                f"`{script.name}`, as it was written before the recording. The presenter may "
                "have said it differently: "
                "the lines above are what the reel says. Words in [brackets] are the author's "
                "directions for what should be on screen there."
            ),
            "",
            "```",
            # what the analysis left out (write_script.py) is no direction of the author's
            re.sub(r"\[Left out at [^\]]*\]\s*", "", script.read_text()).strip(),
            "```",
            "",
        ]
    except ValueError as e:
        md += [f"None was found ({e}).", ""]
    md += [
        "## The library",
        "",
        "### Memes",
        "",
        "The library's memes are not used again, in no reel: every video gets fresh ones. Where "
        "a moment wants a meme, find one on the web that is not in this list, under another name "
        "either.",
        "",
        *([f"- {f.stem}" for f in files_in(library / "memes")] or ["(none yet)"]),
        "",
        "### Logos",
        "",
        "Name one in `overlays.json` as an icon, as the first column has it: the check copies it "
        "into the edit. Its picture is on grey here; the file has no background of its own "
        "unless you see one.",
        "",
        "| name it | shape | its picture |",
        "|---|---|---|",
        *(_logos(library, out / "memes") or ["| (none) | | |"]),
        "",
        "### Sounds",
        "",
        "Name one in `sfx.json` as the first column has it. `volume` is what the library's "
        "analysis gives it, for all the sounds to seem about as loud. `engine/video/SFX.md` "
        "says what each one sounds like.",
        "",
        "| name it | lasts | volume | made for | from |",
        "|---|---|---|---|---|",
    ]
    stock = json.loads(reel.sounds.read_text())["sounds"] if reel.sounds.exists() else []
    md += [
        f"| `sfx/{s['file']}` | {s['seconds']} s | {s['volume']:g} | "
        f"{', '.join(s['on']) or 'nothing by its name'} | {s['credit']} |"
        for s in stock
    ] or ["| (none: run `reel sfx` or `reel analyze` first) | | | | |"]
    ovl = read(reel.overlays, Overlays).overlays
    sfx = read(reel.sfx, SoundEffects).effects
    kept = [e for e in (*ovl, *sfx) if e.by == "user"]
    md += [
        "",
        "## The edit as it stands",
        "",
        f"`overlays.json` has {len(ovl)} overlays and `sfx.json` has {len(sfx)} sound effects.",
        "",
    ]
    if kept:
        md += [
            "Kept by the reel's owner, or made by hand. They stay as they are: add around them.",
            "",
            *map(_told, kept),
            "",
        ]
    no = read(reel.removed, Removed)
    if gone := [*no.overlays, *no.effects]:
        md += [
            "## Turned down",
            "",
            "The reel's owner took these out: do not propose these again.",
            "",
            *map(_told, gone),
            "",
        ]
    reel.brief.write_text("\n".join(md))
    log.info(
        "%s: %d lines in %d scenes, %.2f s",
        reel.brief,
        len(said),
        len({x["scene"] for x in said}),
        total,
    )
