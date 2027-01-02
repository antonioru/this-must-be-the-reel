"""The library: the logos, memes and sounds that the user keeps for all their reels.

What a reel uses of them, a new file, and what the user said of a sound's licence (C9 and C10 of
docs/contracts.md).
"""

from __future__ import annotations

import itertools
import logging
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import Field, RootModel

from shared import Model, Reel, library_dir, os_differences, projects_dir, put
from shared.library import SOUND_TYPES, comes_from

from . import files
from .errors import RequestError

log = logging.getLogger(__name__)


UPLOAD = 50_000_000  # the largest library file, in bytes
PHOTOS = (".png", ".jpg", ".webp")
KINDS = {"logos": (".svg", *PHOTOS), "sfx": tuple(SOUND_TYPES), "memes": (".gif", *PHOTOS)}
TAKES = {
    "logos": "an SVG, PNG, JPG or WebP picture",
    "sfx": "an MP3, M4A or WAV sound",
    "memes": "a GIF, PNG, JPG or WebP picture",
}


class Licence(Model):
    """What the user said of a sound: no credit is needed, this one is, or it is their own."""

    licence: Literal["none", "credit", "own"]
    text: str = Field("", max_length=300)


class Licences(RootModel[dict[str, Licence]]):
    """projects/credits.json: what the user said of the library's sounds, by "sfx/<file>"."""

    root: dict[str, Licence] = {}


def listed(kind: str) -> list[Path]:
    """The files of one of its folders."""
    folder = library_dir() / kind
    return (
        sorted(
            f
            for f in folder.iterdir()
            if f.is_file() and not f.is_symlink() and not f.name.startswith(".")
        )
        if folder.is_dir()
        else []
    )


def uses(reel: Reel) -> dict[str, set[str]]:
    """The library files that a reel uses, by kind.

    Pictures by the name's stem, as memes_used finds them ("cat-2.png" is cat.gif), but of two that
    fit the longer one.
    """
    found: dict[str, set[str]] = {k: set() for k in KINDS}
    pictures = [(k, f) for k in ("logos", "memes") for f in listed(k)]
    for name in (str(o.get("asset") or "") for o in files.rows(reel.overlays, "overlays")):
        fit = [
            (k, f)
            for k, f in pictures
            if name.startswith("overlays/") and comes_from(Path(name).stem, f.stem)
        ]
        longest = max((len(f.stem) for _, f in fit), default=0)
        for k, f in fit:
            if len(f.stem) == longest:
                found[k].add(f.name)
    heard = {str(e.get("asset") or "") for e in files.rows(reel.sfx, "effects")}
    found["sfx"] = {f.name for f in listed("sfx") if f"sfx/{f.name}" in heard}
    return found


def _picture(data: bytes) -> str | None:
    """The ending that a picture should have, by its content.

    What is saved from the web is often called something else.
    """
    for ext, it_is in (
        (".gif", data[:6] in (b"GIF87a", b"GIF89a")),
        (".png", data[:8] == b"\x89PNG\r\n\x1a\n"),
        (".jpg", data[:3] == b"\xff\xd8\xff"),
        (".webp", data[:4] == b"RIFF" and data[8:12] == b"WEBP"),
    ):
        if it_is:
            return ext
    try:
        return ".svg" if ET.fromstring(data).tag == "{http://www.w3.org/2000/svg}svg" else None
    except (ET.ParseError, ValueError, LookupError):
        return None


def _is_sound(ext: str, f: Path) -> bool:
    """Whether ffprobe finds a sound in it.

    It is read as what its name says, and from this file only (a playlist would open others).
    """
    kind = {".m4a": "mov", ".opus": "ogg", ".aif": "aiff"}.get(ext, ext[1:])
    r = subprocess.run(
        [
            *("ffprobe", "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", kind),
            *("-select_streams", "a:0", "-show_entries", "stream=codec_type"),
            *("-of", "csv=p=0", str(f)),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return r.returncode == 0 and "audio" in r.stdout


def upload(kind: str, name: str, size: int, read: Callable[[int], bytes]) -> dict:
    """Put a file into library/<kind>/, under its own name made plain.

    With a number when another file has it: never over one that is there. `read` gives what is
    sent, of so many bytes at most.
    """
    called = re.split(r"[/\\]", name)[-1]
    stem, ending = os.path.splitext(called)
    stem = files.plain(stem)[:100] or "file"
    wrong = RequestError(400, "library_type", name=called or "This file", types=TAKES[kind])
    if size > UPLOAD:
        raise RequestError(
            413,
            "too_large",
            name=called,
            size=f"{size / 1e6:.0f} MB",
            most=f"{UPLOAD / 1e6:.0f} MB",
        )
    data, folder = read(UPLOAD), library_dir() / kind
    ext = ending.lower() if kind == "sfx" else _picture(data)
    if not ext or ext not in KINDS[kind]:
        raise wrong
    folder.mkdir(parents=True, exist_ok=True)
    # an edit finds a picture by its stem
    have = {
        f.stem: f for k in (("sfx",) if kind == "sfx" else ("logos", "memes")) for f in listed(k)
    }
    with os_differences.making(folder) as d:
        part = Path(d) / f"part{ext}"
        part.write_bytes(data)
        if kind == "sfx" and not _is_sound(ext, part):
            raise wrong
        for i in itertools.count(1):
            name = f"{stem}-{i}{ext}" if i > 1 else stem + ext
            old = have.get(Path(name).stem)
            if old and old == folder / name and old.read_bytes() == data:
                break  # the same file again
            if not old:
                try:
                    (folder / name).open("xb").close()  # the name is ours now, or another file's
                except OSError:
                    if not os.path.lexists(folder / name):
                        raise
                    continue  # or a folder's, which Windows calls forbidden
                try:
                    put(part, folder / name)
                    break
                except OSError:
                    # a full disk: an empty file would pass for the one that is asked for
                    (folder / name).unlink()
                    raise
    log.info("%s added to the library's %s", name, kind)
    return {"kind": kind, "file": name}


def source_of(name: str) -> str:
    """The library's file that a reel's sound is a copy of, maybe in another format.

    The sound's own name when there is none.
    """
    alike = [f.name for f in listed("sfx") if f.stem == Path(name).stem]
    return name if name in alike or not alike else alike[0]


def licences() -> Licences:
    """What the user said of the sounds before version 0.2.0: nothing asks for it now."""
    return files.saved(projects_dir() / "credits.json", Licences) or Licences()
