"""The user's library: which of its files an entry of the edit means.

And how that file gets into the edit: `reel creative`, `reel sfx` and the page do it the same way.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

from .base import put
from .overlays import Icon, Meme
from .sfx import SoundEffect

SOUND_ENDINGS = (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".aif", ".aiff")


def folders_for(e: Icon | Meme | SoundEffect) -> tuple[str, ...]:
    """The folders of the library that an entry's file can come from."""
    if isinstance(e, SoundEffect):
        return ("sfx",)
    return ("logos", "memes") if isinstance(e, Icon) else ("memes",)


def comes_from(name: str, stem: str) -> bool:
    """Whether a picture of an edit is a file of the library, by their names without endings.

    "cat-2" is the library's "cat".
    """
    return name == stem or name.startswith(f"{stem}-")


def pick(files: Iterable[Path], to: Path) -> Path | None:
    """Of these files, the one that has the name of `to`.

    With the same ending, or else the first.
    """
    found = [f for f in files if f.stem == to.stem]
    return next(
        (f for f in found if f.suffix.lower() == to.suffix.lower()), found[0] if found else None
    )


def copy_as(src: Path, to: Path) -> None:
    """Copy a library's file, in the format that the name `to` asks for: whole, or not there."""
    part = to.with_name(f".{to.name}")
    try:
        if src.suffix.lower() == to.suffix.lower():
            # what is in it alone: a copy of one that is locked is locked, and cannot get its name
            shutil.copyfile(src, part)
        else:
            still = ["-frames:v", "1", "-update", "1"] if to.suffix.lower() == ".png" else []
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-i", str(src), *still, str(part)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=True,
            )
        put(part, to)
    finally:
        part.unlink(missing_ok=True)
