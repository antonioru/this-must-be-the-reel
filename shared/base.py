"""What all formats share: the strict model, the version, the time, reading and writing."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from . import os_differences

log = logging.getLogger(__name__)

SCHEMA_VERSION = "3.0"
# ponytail: one save at a time in this program, whichever file. A second name for each save, and
# who clears up those that a crash leaves, if two programs ever save one file in the same moment
_saving = threading.Lock()


class Model(BaseModel):
    """What every format is made of.

    A field that it does not know is an error, so a wrong name in a file is never overlooked.
    """

    model_config = ConfigDict(extra="forbid")


def iso(t: float) -> str:
    """A time in seconds, as a file has it (st_mtime), as text in UTC."""
    return datetime.fromtimestamp(t, UTC).isoformat(timespec="seconds")


def now() -> str:
    """This moment, as every file has it: ISO 8601, in UTC."""
    return iso(time.time())


def load[M: Model](path: Path, model: type[M]) -> M:
    """A file of one of these formats. Fail when there is none."""
    return model.model_validate_json(path.read_text())


def read[M: Model](path: Path, model: type[M]) -> M:
    """The same of a file that can be missing: an empty one then."""
    return load(path, model) if path.exists() else model()


def save(path: Path, model: BaseModel, exclude_none: bool = False) -> None:
    """Write a file of any of these formats: whole, or not at all.

    exclude_none: without the fields that are None.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    save_text(path, model.model_dump_json(indent=1, exclude_none=exclude_none))


def save_text(path: Path, text: str) -> None:
    """Write a text file: whole, or not at all."""
    part = path.with_suffix(".tmp")  # who looks for *.json does not find it
    with _saving:  # two saves of one file in the same moment would take `part` from each other
        part.write_text(text)
        put(part, path)


@contextmanager
def writing(to: Path) -> Iterator[Path]:
    """A hidden file beside `to`, to write. It becomes `to` at the end, and goes when that fails.

    So `to` is whole, or not there. Its ending is that of `to`, as ffmpeg goes by it.
    """
    part = to.with_name(f".{to.name}")
    try:
        yield part
        put(part, to)
    finally:
        # it became the file. Or Windows still holds it: that must not hide why there is none
        with suppress(OSError):
            part.unlink()


def set_aside(path: Path) -> None:
    """Move a file that cannot be read to `<name>.unreadable.json`: a new one takes its place."""
    backup = path.with_name(f"{path.stem}.unreadable.json")
    put(path, backup)
    log.warning("%s could not be read: moved to %s", path, backup)


def put(part: Path, to: Path) -> None:
    """Put a file or a folder, whole by now, where it belongs.

    A file takes the place of the one that is there; a folder goes where there is none. Windows
    refuses that while somebody has the old file open, or a file in the folder: a virus scanner
    does so with new, large ones, for some seconds.
    """
    # its content goes to the disk before its name: a computer that loses its power then has the
    # old file or the new one, never an empty one. Windows does that only for a file that is open
    # for writing; on macOS, that can kill a program (the ffmpeg that we fetch). What does not
    # open, as a folder or a file that we may not write, moves as before
    with suppress(OSError), part.open("rb+" if os_differences.WINDOWS else "rb") as f:
        os.fsync(f.fileno())
    move = part.rename if part.is_dir() else part.replace
    for wait in (0.02, 0.1, 0.4, 1, 2, 4, 8):
        with suppress(PermissionError):
            move(to)
            return
        time.sleep(wait)
    move(to)
