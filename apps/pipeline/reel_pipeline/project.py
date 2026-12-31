"""`reel new` and `--project`: a reel's own folder in projects/.

It is a reel_ir.Project (docs/contracts.md, C2 to C4). The recording is looked at where
it is, never copied or changed. What is wrong with it is said as {code, text}, with the texts of
docs/ux.md ("Errors"), which the page shows as they are.
"""

from __future__ import annotations

import errno
import re
import shutil
import tempfile
import unicodedata
from collections.abc import Callable
from pathlib import Path

import cv2
from reel_ir import SLUG, Project, Recording, models_dir, now, projects_dir, put

from . import media, script
from .config import load_settings
from .models import models_present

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
    problems: list[dict[str, str]] = []
    out = dict(
        ok=False,
        path=str(video),
        name=video.name,
        problems=problems,
        duration_s=None,
        width=None,
        height=None,
        fps=None,
        size_bytes=None,
        models=models_present(models_dir()),
    )

    def bad(code: str, text: str) -> None:
        problems.append({"code": code, "text": text})

    def readable(f: Path) -> bool:
        try:
            if not f.is_file():
                bad("no_file", f"There is no file at {f}.")
                return False
            f.open("rb").close()
        except PermissionError:
            bad(
                "not_readable",
                f"This computer did not let the app open {f.name}. Ask Claude to help you allow "
                "it.",
            )
            return False
        return True

    if readable(video):
        out["size_bytes"] = video.stat().st_size
        try:
            media.require_ffmpeg()
        except RuntimeError:
            bad(
                "no_ffmpeg",
                "The tool that reads videos is missing. Ask Claude to open the editor again: "
                "that fetches it.",
            )
        else:
            _look(video, out, bad)
    if script_file is not None and readable(script_file := script_file.expanduser().resolve()):
        if script_file.suffix.lower() not in script.FORMATS:
            bad("script_type", f"{script_file.name} is not a .md, .txt, .srt or .vtt file.")
        else:
            try:
                script.load(script_file, load_settings(None).non_spoken_headings)
            except ValueError:  # no words, or no text at all
                bad("bad_script", f"There are no spoken words in {script_file.name}.")
    at = projects_dir()
    while not at.exists():
        at = at.parent
    free = shutil.disk_usage(at).free
    if free < NEEDED:
        bad(
            "no_room",
            f"Not enough room on the disk: {_gb(free)} free, about {_gb(NEEDED)} needed.",
        )
    return out | dict(ok=not problems, free_bytes=free, needed_bytes=NEEDED)


def _look(video: Path, out: dict, bad: Callable[[str, str], None]) -> None:
    """The recording's length and picture into `out`, or what is wrong with its streams."""
    unreadable = (
        "not_video",
        f"{video.name} is not a video that can be opened here. A MOV or MP4 file works best.",
    )
    try:
        found = media.streams(video)
    except RuntimeError:
        return bad(*unreadable)
    picture, sound = found["video"], found["audio"]
    if picture and picture.get("disposition", {}).get("attached_pic"):  # a song's cover
        picture = None
    if not picture and not sound:
        bad(*unreadable)
    elif not picture:
        bad("no_picture", f"{video.name} has no picture, only sound.")
    elif not sound:
        bad(
            "no_sound",
            f"{video.name} has no sound. The takes are found by what you say, so it needs one.",
        )
    else:
        try:
            src = media.probe(video)
        except (ValueError, KeyError, ZeroDivisionError):  # no length, no size or no frame rate
            return bad(*unreadable)
        out.update(duration_s=src.duration_s, width=src.width, height=src.height, fps=src.fps)


def new(
    video: Path, script_file: Path | None = None, name: str | None = None, language: str = "en"
) -> dict:
    """Makes the reel's folder: {slug, folder}, or {ok: false, problems} and nothing written."""
    name = (name or "").strip()
    if len(name) > 80:
        raise ValueError("a reel's name has at most 80 characters")
    found = check_recording(video, script_file)
    if not found["ok"]:
        return {"ok": False, "problems": found["problems"]}
    video = Path(found["path"])
    recording = Recording(
        mtime=video.stat().st_mtime,
        **{k: found[k] for k in ("path", "size_bytes", "duration_s", "width", "height", "fps")},
    )
    projects = projects_dir()
    projects.mkdir(parents=True, exist_ok=True)
    # whole, or not there at all
    with tempfile.TemporaryDirectory(prefix=".new-", dir=projects) as d:
        folder = Path(d) / "reel"
        folder.mkdir()
        thumb = media.grab_frame(video, recording.duration_s * 0.1, THUMB_W)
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
