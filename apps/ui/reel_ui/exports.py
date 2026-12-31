"""The exports of a reel (C9 and C10 of docs/contracts.md).

Its videos, what stands open before the next one, and whom to credit under the post.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from reel_ir import SoundEffect, Text, entry_key, iso

from . import files, library, projects, review
from .base import Place, RequestError

log = logging.getLogger(__name__)


EXPORT = re.compile(r"(reel(?:-(4k|1080)(?:-\d{8}-\d{6})?)?)\.(mp4|srt|jpg)")
TYPES = {"mp4": "video/mp4", "srt": "text/plain; charset=utf-8", "jpg": "image/jpeg"}


def file(place: Place, name: str, *kinds: str) -> Path:
    """An export by its file's name, of one of these kinds (TYPES)."""
    m = EXPORT.fullmatch(name)
    if not m or m[3] not in kinds or place.root is None and m[1] not in ("reel", "reel-4k"):
        raise RequestError(404, "invalid", "There is no such export.")
    return (
        files.inside(place.root, "exports", name)
        if place.root
        else files.inside(place.edit.parent, name)
    )


def _captions(video: Path) -> dict | None:
    """What the pipeline's check of the captions found (captions.check).

    None when this video's were not checked.
    """
    f = video.with_name(f"{video.stem}.captions.md")
    # it is written after the video: an older one is of another
    if not f.is_file() or f.stat().st_mtime < video.stat().st_mtime:
        return None
    text = f.read_text()
    m = re.search(r"(\d+) words: (\d+) heard while on screen", text)
    todo = text.partition("\n## To check\n")[2].partition("\n## ")[0]
    return m and {
        "words": int(m[1]),
        "heard": int(m[2]),
        "to_check": [
            {"at": float(t), "text": what}
            for t, what in re.findall(r"^- (\d+\.\d\d) s:? (.*)$", todo, re.M)
        ],
    }


def _shown(place: Place, video: Path) -> dict:
    at, srt, still = video.stat(), video.with_suffix(".srt"), video.with_suffix(".jpg")
    size = EXPORT.fullmatch(video.name)
    return {
        "file": video.name,
        "size": size[2] if size and size[2] else "preview",
        "made_at": iso(at.st_mtime),
        "bytes": at.st_size,
        "stale": projects.stale(place, video),
        "srt": srt.name if srt.is_file() else None,
        # written after the video: an older one is of a video that this one replaced
        "cover": still.name if still.is_file() and still.stat().st_mtime >= at.st_mtime else None,
        "captions": _captions(video),
    }


def _open_items(place: Place, now: review.Edited) -> list[dict]:
    """What the user may want to see to before an export. None of it stops one."""

    def item(code: str, text: str, stage: str) -> dict:
        return {"code": code, "text": text, "stage": stage}

    problem = projects.card(place)["problem"]
    out = [item("problem", problem["text"], "analysis")] if problem else []
    if place.root is None:
        return out
    entries = [*now.overlays, *now.effects]
    if projects.script_source(place) == "generated":
        out.append(item("script", "The script was never confirmed", "analysis"))
    if todo := projects.undecided(place)[1]:
        out.append(
            item("not_reviewed", f"{todo} proposal{'s' * (todo > 1)} not reviewed", "creative")
        )
    check, stale = review.last_check(place, now)
    if stale and entries:
        out.append(
            item(
                "check_stale",
                "What is on screen was not checked since the last change",
                "creative",
            )
        )
    lost = {x.key for x in check.left_out} if check else set()
    broken = {x.key for x in check.refused} if check else set()
    for e in entries:
        if entry_key(e) in broken:  # the render stops on it: said before minutes are spent
            out.append(
                item(
                    "refused",
                    "The export will stop on "
                    f'"{e.text if isinstance(e, Text) else Path(e.asset).name}": mend it, or '
                    "remove it",
                    "creative",
                )
            )
        if e.by == "user" and entry_key(e) in lost:
            kind = "sound" if isinstance(e, SoundEffect) else e.type
            out.append(
                item(
                    "left_out",
                    f"1 {kind} lost its moment: "
                    f'"{e.text if isinstance(e, Text) else Path(e.asset).name}"',
                    "creative",
                )
            )
    return out


def _made_here(place: Place, name: str) -> bool:
    """Whether a sound was made for this reel.

    A run's report, or a script that such a run kept, names it.
    """
    here = place.home / "creative"
    # a later run puts away the report, and a script of the same name
    folders = [here, *here.glob("history/*")]
    if any(
        a.get("name") == f"sfx/{name}"
        for d in folders
        for a in files.rows(d / "report.json", "added")
    ):
        return True
    # as creative_run._made_by looks
    named = re.compile(rf"""(?<![\w-]){re.escape(name)}|["']{re.escape(Path(name).stem)}["']""")
    return any(
        named.search(f.read_text(errors="replace")) for d in folders for f in d.glob("make/*.py")
    )


def _credits(place: Place, effects: list[SoundEffect]) -> list[dict]:
    """The licence of each sound of the reel (C9), the first that applies."""
    sounds = (
        place.analysis / "sounds.json" if place.root else place.analysis.parent / "sounds.json"
    )
    stock = {s.get("file"): str(s.get("credit") or "") for s in files.rows(sounds, "sounds")}
    said, kept, out = library.licences().root, library.listed("sfx"), []
    for name in dict.fromkeys(Path(e.asset).name for e in effects):
        src = library.source_of(name)  # one that has left the library is known by its analysis
        credit = stock.get(src, "")
        licence, text = "unknown", ""
        if mine := said.get(f"sfx/{src}"):  # the user's word is above all others
            licence, text = mine.licence, mine.text
        elif re.search(r"\bCC[ -]?0", credit) or (
            src not in stock and not any(f.name == src for f in kept) and _made_here(place, name)
        ):
            licence = "none"
        elif re.search(r"\bCC[ -]?BY(?!-N)", credit):
            # not NC and ND: a credit alone does not settle those
            licence, text = "credit", credit
        out.append({"file": name, "licence": licence, "text": text})
    return out


def delete(video: Path) -> None:
    """An export, with its subtitles and its cover."""
    # the video last: while it is there, it can be deleted again
    for ext in (".srt", ".captions.md", ".jpg", ".mp4"):
        video.with_name(video.stem + ext).unlink(missing_ok=True)
    log.info("%s deleted, with its subtitles and its cover", video)


def listing(place: Place) -> dict:
    """What the page shows in the step Export (Exports of C10)."""
    now, uses = review.current(place), library.uses(place.edit)
    preview = (place.root / "exports" if place.root else place.edit.parent) / "reel.mp4"
    return {
        "open": _open_items(place, now),
        "exports": [_shown(place, f) for f in projects.exports(place) if not f.is_symlink()],
        "preview": _shown(place, preview)
        if preview.is_file() and not preview.is_symlink()
        else None,
        "credits": _credits(place, now.effects),
        "pictures": sorted(uses["logos"] | uses["memes"]),
    }
