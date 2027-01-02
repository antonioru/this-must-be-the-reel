"""`reel new` and `--project`: a reel's own folder in projects/.

It is a shared.Project (docs/contracts.md, C2 to C4). The recording is looked at where
it is, never copied or changed. What is wrong with it is said as {code, text}, with the texts of
docs/ux.md ("Errors"), which the page shows as they are.
"""

from __future__ import annotations

import errno
import re
import shutil
import subprocess
import tempfile
import unicodedata
from collections.abc import Callable
from pathlib import Path

import cv2

from shared import (
    PROBLEMS,
    SCRIPT_ENDINGS,
    SLUG,
    Project,
    Recording,
    Source,
    models_dir,
    now,
    projects_dir,
    put,
)

from . import ffmpeg, script
from .config import load_settings
from .download_models import models_present

NEEDED = 10**9  # bytes free, for the analysis, the previews and an export or two
THUMB_W = 360


def slug_for(name: str, taken: Callable[[str], bool]) -> str:
    """The folder's name for a recording's file name (without its extension).

    Accents go: macOS spells one letter in two ways, and both must give the same.
    """
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    slug = re.sub("[^a-z0-9]+", "-", plain.lower()).strip("-")[:50].strip("-") or "reel"
    n, out = 1, slug
    while taken(out):
        n += 1
        out = f"{slug}-{n}"
    return out


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f}".removesuffix(".0") + " GB"


def check_recording(video: Path, script_file: Path | None = None) -> dict:
    """What a new reel needs to know of a recording and its script (RecordingCheck of C4).

    Writes nothing.
    """
    video = video.expanduser().resolve()
    problems, src = _checked(video, script_file)
    return dict(
        ok=not problems,
        path=str(video),
        problems=problems,
        duration_s=src and src.duration_s,
        models=models_present(models_dir()),
    )


def _checked(video: Path, script_file: Path | None) -> tuple[list[dict[str, str]], Source | None]:
    """What is wrong with a recording and its script, and what ffprobe says of the recording."""
    problems: list[dict[str, str]] = []
    src = None

    def bad(code: str, **words: object) -> None:
        problems.append({"code": code, "text": PROBLEMS[code].format(**words)})

    def readable(f: Path) -> bool:
        try:
            if not f.is_file():
                bad("no_file", path=f)
                return False
            f.open("rb").close()
        except PermissionError:
            bad("not_readable", name=f.name)
            return False
        return True

    if readable(video):
        try:
            ffmpeg.require_ffmpeg()
        except RuntimeError:
            bad("no_ffmpeg")
        else:
            src = _look(video, bad)
    if script_file is not None and readable(script_file := script_file.expanduser().resolve()):
        if script_file.suffix.lower() not in SCRIPT_ENDINGS:
            bad("script_type", name=script_file.name)
        else:
            try:
                script.load(script_file, load_settings(None).non_spoken_headings)
            except ValueError:  # no words, or no text at all
                bad("bad_script", name=script_file.name)
    at = projects_dir()
    while not at.exists():
        at = at.parent
    free = shutil.disk_usage(at).free
    if free < NEEDED:
        bad("no_room", free=_gb(free), needed=_gb(NEEDED))
    return problems, src


def _look(video: Path, bad: Callable[..., None]) -> Source | None:
    """What the recording is, None when something is wrong with its streams."""
    try:
        found = ffmpeg.streams(video)
    except subprocess.CalledProcessError:
        bad("not_video", name=video.name)
        return None
    picture, sound = found["video"], found["audio"]
    if picture and picture.get("disposition", {}).get("attached_pic"):  # a song's cover
        picture = None
    if not picture and not sound:
        bad("not_video", name=video.name)
    elif not picture:
        bad("no_picture", name=video.name)
    elif not sound:
        bad("no_sound", name=video.name)
    else:
        try:
            return ffmpeg.probe(video)
        except (ValueError, KeyError, ZeroDivisionError):  # no length, no size or no frame rate
            bad("not_video", name=video.name)
    return None


def new(
    video: Path, script_file: Path | None = None, name: str | None = None, language: str = "en"
) -> dict:
    """Makes the reel's folder: {slug, folder}, or {ok: false, problems} and nothing written."""
    name = (name or "").strip()
    if len(name) > 80:
        raise ValueError("a reel's name has at most 80 characters")
    video = video.expanduser().resolve()
    problems, src = _checked(video, script_file)
    if problems or not src:
        return {"ok": False, "problems": problems}
    recording = Recording(**src.model_dump(include=set(Recording.model_fields)))
    projects = projects_dir()
    projects.mkdir(parents=True, exist_ok=True)
    # whole, or not there at all
    with tempfile.TemporaryDirectory(prefix=".new-", dir=projects) as d:
        folder = Path(d) / "reel"
        folder.mkdir()
        thumb = ffmpeg.grab_frame(video, recording.duration_s * 0.1, THUMB_W)
        (folder / "thumb.jpg").write_bytes(
            cv2.imencode(".jpg", thumb, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
        )
        if script_file is not None:
            (folder / "script.md").write_text(
                script.to_markdown(script_file.expanduser()), encoding="utf-8"
            )
        while True:
            slug = slug_for(video.stem, lambda s: (projects / s).exists())
            Project(
                slug=slug,
                name=name or video.stem.strip()[:80] or slug,
                recording=recording,
                made_at=now(),
                script="script.md" if script_file is not None else None,
                language=language,
            ).save(folder)
            try:
                put(folder, projects / slug)
            except OSError as e:
                # another `reel new` took the name since: a folder with files in it is never
                # replaced
                if e.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                    raise
            else:
                return {"slug": slug, "folder": str(projects / slug)}


def find(arg: str) -> Path:
    """The project that `--project` names: a folder, or a slug in projects_dir()."""
    folder = Path(arg).expanduser().absolute()
    if (folder / "project.json").is_file():
        return folder
    named = projects_dir() / arg
    if re.fullmatch(SLUG, arg) and (named / "project.json").is_file():
        return named
    raise ValueError(f"no reel {arg!r}: no project.json in {folder}, nor in {named}")
