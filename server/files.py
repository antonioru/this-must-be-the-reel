"""Files by a name that the page sent, and files that a command made.

They are looked at before they are used.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path

from pydantic import BaseModel

from .errors import RequestError

log = logging.getLogger(__name__)


def is_plain(name: str) -> bool:
    """Whether it is one file name: no folder, not hidden, and not longer than a disk takes."""
    return (
        bool(re.fullmatch(r"[^./\\\x00-\x1f\x7f][^/\\\x00-\x1f\x7f]*", name))
        and len(name.encode()) <= 200
    )


def plain(name: str) -> str:
    """A name of the user's own with nothing in it that a disk or a command line minds."""
    letters = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9._-]+", "-", letters).strip(".-")


def inside(base: Path, *names: str) -> Path:
    """A file by a name that the page sent.

    It is a regular one, right in that folder of `base`, reached by no link.
    """
    f = base.resolve().joinpath(*names)
    if not (is_plain(names[-1]) and f.is_file() and f.resolve() == f):
        raise RequestError(404, "invalid", "There is no such file.")
    return f


def type_of(f: Path, types: dict[str, str]) -> str:
    """The content type of a file, by its ending: one of these, or it is not given."""
    if not (kind := types.get(f.suffix.lower())):
        raise RequestError(404, "invalid", "There is no such file.")
    return kind


def saved[M: BaseModel](f: Path, kind: type[M]) -> M | None:
    """A file, None when there is none. One that cannot be read is said, and never written over."""
    try:
        return kind.model_validate_json(f.read_bytes())
    except FileNotFoundError:
        return None
    except ValueError as e:
        raise RequestError(500, "invalid", f"{f}: {e}") from None


def made[M: BaseModel](f: Path, kind: type[M]) -> M | None:
    """The same of a file that a command makes anew: one that cannot be read is as good as none."""
    try:
        return saved(f, kind)
    except RequestError as e:
        log.warning("%s", e)
        return None


def rows(f: Path, field: str) -> list[dict]:
    """The entries of a file of any reel, which may be missing or broken.

    That is that reel's trouble, not this list's.
    """
    try:
        return [x for x in json.loads(f.read_text())[field] if isinstance(x, dict)]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("%s: %s", f, e)
        return []
