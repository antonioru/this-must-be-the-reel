"""The exports of a reel (C9 and C10 of docs/contracts.md).

Its videos, what of the edit the next one cannot show, and whom to credit under the post.
"""

from __future__ import annotations

import re
from pathlib import Path

from shared import Check, SoundEffect, entry_key, iso

from . import files, ideas, library, projects
from .errors import RequestError
from .reel_folder import Place


def file(place: Place, name: str) -> Path:
    """An exported video by its file's name."""
    if not projects.EXPORT.fullmatch(name):
        raise RequestError(404, "invalid", "There is no such export.")
    return files.inside(place.root, "exports", name)


def _to_check(video: Path) -> list[dict]:
    """The words of its captions that the engine heard as others (check_captions.check)."""
    f = video.with_name(f"{video.stem}.captions.md")
    # it is written after the video: an older one is of another
    if not f.is_file() or f.stat().st_mtime < video.stat().st_mtime:
        return []
    todo = f.read_text().partition("\n## To check\n")[2].partition("\n## ")[0]
    return [
        {"at": float(t), "text": what}
        for t, what in re.findall(r"^- (\d+\.\d\d) s:? (.*)$", todo, re.M)
    ]


def _shown(place: Place, video: Path) -> dict:
    return {
        "file": video.name,
        "size": "4k" if video.name.startswith("reel-4k") else "1080",
        "made_at": iso(video.stat().st_mtime),
        "stale": projects.stale(place, video),
        "to_check": _to_check(video),
    }


def _made_here(place: Place, name: str) -> bool:
    """Whether a sound was made for this reel.

    A run's report, or a script that such a run kept, names it.
    """
    here = place.creative
    # a later run puts away the report, and a script of the same name
    folders = [here, *here.glob("history/*")]
    if any(
        a.get("name") == f"sfx/{name}"
        for d in folders
        for a in files.rows(d / "report.json", "added")
    ):
        return True
    # as ideas._made_by looks
    named = re.compile(rf"""(?<![\w-]){re.escape(name)}|["']{re.escape(Path(name).stem)}["']""")
    return any(
        named.search(f.read_text(errors="replace")) for d in folders for f in d.glob("make/*.py")
    )


def _credits(place: Place, effects: list[SoundEffect]) -> list[dict]:
    """The licence of each sound of the reel (C9), the first that applies."""
    stock = {s.get("file"): str(s.get("credit") or "") for s in files.rows(place.sounds, "sounds")}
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


def listing(place: Place) -> dict:
    """What the page shows in the step Export (Exports of C10)."""
    now, check = ideas.current(place), files.made(place.check, Check)
    entries = [*now.overlays, *now.effects]
    broken = {x.key for x in check.refused} if check else set()
    lost = {x.key for x in check.left_out} if check else set()
    return {
        "refused": sum(entry_key(e) in broken for e in entries),
        "left_out": sum(e.by == "user" and entry_key(e) in lost for e in entries),
        "exports": [_shown(place, f) for f in projects.exports(place) if not f.is_symlink()],
        "credits": _credits(place, now.effects),
    }
