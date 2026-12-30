"""The reel's cover, the still for its post: what it is made of (cover/cover.json, reel_ir.Cover), its picture, and the files it can
show. The pipeline draws it (`reel cover`), in a few seconds and beside whatever runs: a save answers with the new picture."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, NamedTuple

from reel_ir import Cover, Cut, put, save

from . import jobs, projects
from .jobs import Fail, Place

log = logging.getLogger(__name__)

STICKERS = {".svg": "image/svg+xml", ".png": "image/png"}
CLAUDE_S = 150  # how long the page waits for Claude's ideas: a minute, when it does nothing else
DRAW_S = 180  # how long a drawing may take: seconds, but a 4K export may run beside it
_drawing = threading.Lock()  # one at a time: the last one asked for is the one that stays


def folder(place: Place) -> Path:
    return (place.root or place.edit.parent) / "cover"


def sticker_folder(place: Place, area: str) -> Path | None:
    return {"overlays": place.edit / "overlays", "cover": folder(place)}.get(area)


def _stickers(place: Place) -> list[str]:
    """What the cover can show: the edit's still pictures, and those of its own folder."""
    return [f"{area}/{f.name}" for area in ("cover", "overlays") if (d := sticker_folder(place, area)).is_dir() for f in sorted(d.iterdir())
            if f.suffix.lower() in STICKERS and f.is_file() and not f.is_symlink() and not f.name.startswith(".")]


def _cut(place: Place) -> Cut:
    f = place.edit / "cut.json"
    if not f.exists():
        raise Fail(409, "not_analysed")
    return Cut.model_validate_json(f.read_text())


def read(place: Place, heights: list[float] = []) -> dict:
    """The cover as saved, or what a first one starts from: a moment of the reel's first scene, and no words yet."""
    cut, own, picture = _cut(place), folder(place) / "cover.json", folder(place) / "cover.jpg"
    if own.exists():
        try:
            cover = Cover.model_validate_json(own.read_text())
        except ValueError as e:
            raise Fail(500, "invalid", f"{own}: {e}") from None
    else:
        cover = Cover(at=round((cut.scenes[0].start + cut.scenes[0].end) / 2, 2) if cut.scenes else 0)
    made = picture.stat().st_mtime if own.exists() and picture.is_file() else None
    look = place.edit / "color.json"
    return {"cover": cover.model_dump(mode="json"), "made_at": made and projects._iso(made), "heights": heights,
            "stale": bool(made and look.exists() and look.stat().st_mtime > made), "duration": cut.source.duration_s,
            "stickers": _stickers(place)}


def write(place: Place, cover: Cover) -> dict:
    """Draws it, and saves it once it is drawn: with one that cannot be drawn, the next export would have no cover."""
    _cut(place)
    projects.ready_for(place, "cover")
    to = folder(place)
    with _drawing, tempfile.TemporaryDirectory() as d:
        settings, picture = Path(d) / "cover.json", Path(d) / "cover.jpg"
        save(settings, cover)
        of = ["--project", str(place.root)] if place.root else ["--edit", str(place.edit)]
        try:
            r = subprocess.run([*jobs.PIPELINE, "cover", *of, "--from", str(settings), "--out", str(picture)],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=DRAW_S)
        except subprocess.TimeoutExpired:
            raise Fail(500, "invalid", "Not saved: drawing the cover took too long. Try again when nothing else runs.") from None
        if r.returncode:
            why = jobs.said(r.stderr)["error"].rstrip(".")
            raise Fail(400, "invalid", f"Not saved. {why[0].upper()}{why[1:]}.")
        heights, data = json.loads(r.stdout)["heights"], picture.read_bytes()
        to.mkdir(exist_ok=True)
        save(to / "cover.json", cover)
        part = to / ".cover.jpg"  # whole, or not there
        part.write_bytes(data)
        put(part, to / "cover.jpg")
    return read(place, heights)


class Wanted(NamedTuple):
    """The page waits for a cover of Claude's: claude.py tells the conversation."""

    since: float
    there: threading.Event


wanted: dict[str, Wanted] = {}  # by the reel's slug


def _ideas(place: Place) -> Path:
    return folder(place) / "ideas.json"


def give(place: Place, covers: list[dict]) -> None:
    """Claude's covers for it: the first one is drawn now, by the request that waits for it if there is one. The others wait for the button."""
    folder(place).mkdir(exist_ok=True)
    _ideas(place).write_text(json.dumps(covers))
    if w := wanted.pop(place.slug, None):
        w.there.set()
    else:
        auto(place, lambda: False)


def auto(place: Place, listening: Callable[[], bool]) -> dict:
    """A cover that makes itself: the next of Claude's ideas for it. When they are used up, new ones, if a conversation hears that we want some
    (listening). Else a plain one, without Claude: "plain" says so."""
    if place.root is None:
        raise Fail(409, "invalid", projects.SINGLE)
    _cut(place)
    projects.ready_for(place, "cover")
    kept = _ideas(place)
    left = lambda: json.loads(kept.read_text()) if kept.exists() else []
    if not left() and listening():
        w = wanted.setdefault(place.slug, Wanted(time.time(), threading.Event()))
        w.there.wait(CLAUDE_S)
        wanted.pop(place.slug, None)
    if ideas := left():
        first = ideas[0]
        kept.write_text(json.dumps(ideas[1:]))
    else:
        r = subprocess.run([*jobs.PIPELINE, "cover", "--auto", "--project", str(place.root)], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if r.returncode:
            raise Fail(500, "invalid", jobs.said(r.stderr)["error"])
        plain, now = json.loads(r.stdout)["covers"], read(place)["cover"]["at"]
        first = plain[next((i + 1 for i, c in enumerate(plain) if c["at"] == now), 0) % len(plain)]  # another one each time
    cover = Cover.model_validate(first)
    try:
        made = write(place, cover)
    except Fail as e:  # most often: nobody was found to cut out
        log.warning("%s: the photo stays whole", e)
        made = write(place, cover.model_copy(update={"cutout": False}))
    return made | {"plain": not ideas}
