"""The user's library: which of its files an entry of the edit means.

And how that file gets into the edit: `reel creative` and the page do it the same way.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

from .base import writing
from .overlays import Icon, Meme
from .sfx import SoundEffect

# how long ffmpeg may take to convert a picture: a second, or a quarter of a minute for the
# largest that the page takes, but a 4K export may run beside it
CONVERT_S = 180
# the files that are a sound, by their endings, each with what a browser calls it
SOUND_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".flac": "audio/flac",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
}


# the pictures that a pattern can be, which the render and a browser both read: the same list as
# Meme.pattern has
PATTERN_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
PATTERN = "pattern-"  # the name of a pattern's copy in an edit begins so


def patterns(library: Path) -> list[Path]:
    """The patterns that an article's page lies on: the pictures of library/patterns/, by name."""
    folder = library / "patterns"
    return sorted(
        f
        for f in (folder.iterdir() if folder.is_dir() else ())
        if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in PATTERN_TYPES
    )


def pattern_asset(file: Path) -> str:
    """What a pattern is called in an edit, as Meme.pattern names it."""
    return f"overlays/{PATTERN}{file.name}"


def pattern_of(asset: str, library: Path) -> Path | None:
    """The pattern that an edit calls so, to copy there as it is. None when there is none."""
    return next((f for f in patterns(library) if pattern_asset(f) == asset), None)


def files_of(e: Icon | Meme | SoundEffect) -> list[str]:
    """The files of its edit that an entry names: its own, and the pattern behind a meme."""
    return [e.asset, *([e.pattern] if isinstance(e, Meme) and e.pattern else [])]


def folders_for(e: Icon | Meme | SoundEffect) -> tuple[str, ...]:
    """The folders of the library that an entry's file can come from."""
    if isinstance(e, SoundEffect):
        return ("sfx",)
    return ("logos", "memes") if isinstance(e, Icon) else ("memes",)


def asset_of(file: Path) -> str:
    """What a file of the library is called in an edit, where copy_as brings it under that name.

    A picture that no overlay can show as it is comes as a PNG there: an icon is no GIF. The page
    names them so too (doc.ts).
    """
    folder, ending = file.parent.name, file.suffix.lower()
    if folder == "sfx":
        return f"sfx/{file.name}"
    as_it_is = ending in (".svg", ".png") or ending == ".gif" and folder == "memes"
    return f"overlays/{file.name if as_it_is else f'{file.stem}.png'}"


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
    with writing(to) as part:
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
                timeout=CONVERT_S,
            )
