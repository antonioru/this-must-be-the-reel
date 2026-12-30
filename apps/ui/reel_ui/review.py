"""The creative review and what goes with it: what Claude proposed and the user decided, the pictures and sounds, the library, the
exports, the cover and the credits (C7 to C10 of roadmap/dev/00-contracts.md; server.py hands these routes over).

A save writes the edit's overlays.json and sfx.json and the reel's creative/removed.json, all or nothing of what was sent: only on
the files that the page has seen (`rev`), never while a job that writes them runs, and never with an entry gone missing. An
entry that is new or changed is first checked by the pipeline (`reel creative check --candidate`), which writes nothing.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from pydantic import Field, RootModel, ValidationError

from reel_ir import (ROOT, Check, Cover, Cut, Icon, Model, Overlay, Overlays, Project, Refused, Removed, Report, SoundEffect, SoundEffects,
                     Text, entry_key, library_dir, memes_used, projects_dir, put, save, system)

from . import claude, cover, jobs, projects
from .jobs import TEXT, Busy, Fail, Place

log = logging.getLogger(__name__)

TEXT.update({  # ux.md's sentences that only this part says
    "refused": "Not saved. {entry}: {why}",
    "changed_elsewhere": "The edit was changed somewhere else since you opened it. Reload to see it; your last change was not saved.",
    "library_type": "{name} does not work here. Use {types}.",
})
REVEAL = ["open", "-R"]  # tests replace it with a stand-in
UPLOAD = 50_000_000  # the largest library file, in bytes
CHECK_S = 300  # how long the check of a save may take: seconds, but more beside a 4K export
# files from Claude or the web: a picture opened by itself runs nothing. A frame keeps its name when it is drawn again: no cache
SAFE = {"X_Content_Type_Options": "nosniff", "Cache_Control": "no-cache",
        "Content_Security_Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"}
SOUNDS = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".ogg": "audio/ogg", ".opus": "audio/ogg",
          ".flac": "audio/flac", ".aif": "audio/aiff", ".aiff": "audio/aiff"}
MEDIA = {"overlays": ("edit", {".svg": "image/svg+xml", ".png": "image/png", ".gif": "image/gif"}), "sfx": ("edit", SOUNDS),
         "check": ("creative", {".jpg": "image/jpeg", ".png": "image/png", ".wav": "audio/wav"})}  # the folder each area is in, and what it serves
PHOTOS = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}
LIBRARY = {"logos": {".svg": "image/svg+xml"} | PHOTOS, "sfx": SOUNDS, "memes": {".gif": "image/gif"} | PHOTOS}
TAKES = {"logos": "an SVG, PNG, JPG or WebP picture", "sfx": "an MP3, M4A or WAV sound", "memes": "a GIF, PNG, JPG or WebP picture"}
EXPORT = re.compile(r"(reel(?:-(4k|1080)(?:-\d{8}-\d{6})?)?)\.(mp4|srt|jpg)")
TYPES = {"mp4": "video/mp4", "srt": "text/plain; charset=utf-8", "jpg": "image/jpeg"}
_saving = threading.Lock()  # one save at a time: each reads what it then replaces


class Edited(Model):
    """What the page sends (CreativeSave of C10), and the same of the files as they are."""

    rev: str
    overlays: list[Overlay]
    effects: list[SoundEffect]
    removed: Removed


class Licence(Model):
    licence: Literal["none", "credit", "own"]
    text: str = Field("", max_length=300)


class Licences(RootModel[dict[str, Licence]]):
    """projects/credits.json: what the user said of the library's sounds, by "sfx/<file>"."""

    root: dict[str, Licence] = {}


def handle(request) -> bool:
    """Answers a request for /api/projects/<p>/creative, …/media/…, …/exports…, …/cover… or /api/library…; False: there is no such
    route (the server answers 404).

    `request` is server.Handler. Its Host, its Origin and the slug are checked already. What it offers:
      request.command, .route (the path without the query, still %-encoded), .query (a dict), .place (None for the library)
      request.body(limit) -> bytes, request.model(Model) -> a checked body
      request.json(answer, status=200), request.send(status, body, type, **headers), request.file(path, type, **headers)
      raise Fail(status, code, …) for every refusal
    """
    place = request.place
    parts = [unquote(p) for p in request.route.split("/")[4 if place else 2:]]
    if place and place.root is None and parts[0] not in ("exports", "cover"):
        raise Fail(409, "invalid", projects.SINGLE)
    match [request.command, *parts]:
        case ["GET", "creative"]:
            _open(place)
            request.json(creative(place))
        case ["PUT", "creative"]:
            _open(place)
            request.json(save_creative(place, request.body()))
        case ["GET", "media", area, name] if area in MEDIA:
            folder, types = MEDIA[area]
            f = _file(place.root, folder, area, name)
            request.file(f, _type(f, types), **SAFE)
        case ["GET", "library"]:
            request.json(library())
        case ["GET", "library", kind, name] if kind in LIBRARY:
            f = _file(library_dir(), kind, name)
            request.file(f, _type(f, LIBRARY[kind]), **SAFE)
        case ["POST", "library", kind] if kind in LIBRARY:
            request.json(upload(kind, request), 201)
        case ["PUT", "library", "sfx", name, "credit"]:
            request.json(set_licence(name, request.model(Licence)))
        case ["GET", "exports"]:
            _open(place)
            request.json(exports(place))
        case ["GET", "exports", name]:
            f = _export(place, name, *TYPES)
            _give(request, f, f.name)
        case ["POST", "exports", name, "reveal"]:
            request.body()
            _reveal(request, _export(place, name, "mp4"))
        case ["GET", "cover"]:
            request.json(cover.read(place))
        case ["PUT", "cover"]:
            request.json(cover.write(place, request.model(Cover)))
        case ["POST", "cover", "auto"]:
            request.body()
            request.json(cover.auto(place, claude.listening))
        case ["GET", "cover", "cover.jpg"]:
            _give(request, _file(cover.folder(place), "cover.jpg"), f"{place.slug}-cover.jpg")
        case ["POST", "cover", "reveal"]:
            request.body()
            _reveal(request, _file(cover.folder(place), "cover.jpg"))
        case ["GET", "cover", "stickers", area, name] if at := cover.sticker_folder(place, area):
            f = _file(at, name)
            request.file(f, _type(f, cover.STICKERS), **SAFE)
        case ["DELETE", "exports", name]:
            request.body()
            f = _export(place, name, "mp4")
            if place.root is None:  # the terminal's files
                raise Fail(409, "invalid", projects.SINGLE)
            for ext in (".srt", ".captions.md", ".jpg", ".mp4"):  # the video last: while it is there, it can be deleted again
                f.with_name(f.stem + ext).unlink(missing_ok=True)
            log.info("%s deleted, with its subtitles and its cover", f)
            request.send(204, b"", "application/json")
        case _:
            return False
    return True


# ---------- files ----------


def _give(request, f: Path, name: str) -> None:
    """A file that the pipeline made: to show, or with ?download=1 to keep, under `name`."""
    headers = {"Content_Disposition": f'attachment; filename="{name}"'} if request.query.get("download") == "1" else {}
    request.file(f, TYPES[f.suffix[1:]], X_Content_Type_Options="nosniff", **headers)


def _reveal(request, f: Path) -> None:
    if sys.platform != "darwin":
        raise Fail(501, "invalid", "Only a Mac has a Finder to show it in.")
    subprocess.run([*REVEAL, str(f)], stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=20)
    request.send(204, b"", "application/json")


def _plain(name: str) -> bool:
    """Whether it is one file name: no folder, not hidden, and not longer than a disk takes."""
    return bool(re.fullmatch(r"[^./\\\x00-\x1f\x7f][^/\\\x00-\x1f\x7f]*", name)) and len(name.encode()) <= 200


def _file(base: Path, *inside: str) -> Path:
    """A file by a name that the page sent: a regular one, right in that folder of `base`, reached by no link."""
    f = base.resolve().joinpath(*inside)
    if not (_plain(inside[-1]) and f.is_file() and f.resolve() == f):
        raise Fail(404, "invalid", "There is no such file.")
    return f


def _type(f: Path, types: dict[str, str]) -> str:
    if not (kind := types.get(f.suffix.lower())):
        raise Fail(404, "invalid", "There is no such file.")
    return kind


def _load[M: Model](f: Path, kind: type[M]) -> M | None:
    """A file, None when there is none. One that cannot be read is said, and never written over."""
    try:
        return kind.model_validate_json(f.read_bytes())
    except FileNotFoundError:
        return None
    except ValueError as e:
        raise Fail(500, "invalid", f"{f}: {e}") from None


def _made[M: Model](f: Path, kind: type[M]) -> M | None:
    """The same of a file that a command makes anew: one that cannot be read is as good as none."""
    try:
        return _load(f, kind)
    except Fail as e:
        log.warning("%s", e)
        return None


# ---------- the review ----------


def _open(place: Place) -> None:
    """Fail while Creative and Export are blocked (C11)."""
    if place.root and not (place.edit / "cut.json").exists():
        raise Fail(409, "not_analysed")
    if place.root and not Project.load(place.root).scenes_saved_at:
        raise Fail(409, "scenes_first")


def _files(place: Place) -> tuple[Path, Path, Path]:
    return place.edit / "overlays.json", place.edit / "sfx.json", (place.root or place.edit.parent) / "creative" / "removed.json"


def _now(place: Place) -> Edited:
    """The three files as they are, and `rev`, which names their bytes."""
    raw, read = [f.read_bytes() if f.exists() else b"" for f in _files(place)], []
    for f, data, kind in zip(_files(place), raw, (Overlays, SoundEffects, Removed)):
        try:
            read.append(kind.model_validate_json(data) if data else kind())
        except ValueError as e:
            raise Fail(500, "invalid", f"{f}: {e}") from None
    return Edited(rev=hashlib.sha1(b"".join(raw)).hexdigest()[:12], overlays=read[0].overlays, effects=read[1].effects, removed=read[2])


def _check_of(place: Place, now: Edited) -> tuple[Check | None, bool]:
    """The last check, and whether it is out of date: another cut, framing or colour, or an entry that it says nothing of."""
    check = _made(place.root / "creative" / "check.json", Check)
    if not check:
        return None, True
    told = {x.key for part in (check.overlays, check.sounds, check.left_out, check.refused) for x in part}
    cut, made = _load(place.edit / "cut.json", Cut), (place.root / "creative" / "check.json").stat().st_mtime
    moved = any(f.exists() and f.stat().st_mtime > made for f in (place.edit / "shots.json", place.edit / "color.json"))
    return check, moved or check.cut_saved_at != cut.saved_at or any(entry_key(e) not in told for e in (*now.overlays, *now.effects))


def creative(place: Place) -> dict:
    now = _now(place)
    check, stale = _check_of(place, now)
    report = _made(place.root / "creative" / "report.json", Report)

    def items(entries: list) -> list[dict]:
        return [{"key": entry_key(e), "entry": e.model_dump(mode="json")} for e in entries]

    return {"rev": now.rev, "overlays": items(now.overlays), "effects": items(now.effects),
            "removed": {"overlays": items(now.removed.overlays), "effects": items(now.removed.effects)},
            "check": check and check.model_dump(mode="json"), "check_stale": stale, "report": report and report.model_dump(mode="json"),
            "seconds": check.amount.seconds if check else 0}


def _name(e: Overlay | SoundEffect) -> str:
    return e.text if isinstance(e, Text) else e.asset


def _refuse(entries: list[Refused]) -> Fail:
    return Fail(400, "refused", more={"entries": [r.model_dump() for r in entries]}, entry=entries[0].name, why=entries[0].error)


def _sent(body: bytes) -> Edited:
    """What the page sent. An entry that is none is refused by its name: it has no key, as that is made of a valid one."""
    try:
        return Edited.model_validate_json(body)
    except ValidationError as e:
        wrong: dict[tuple, Refused] = {}
        for x in e.errors():
            at = x["loc"][:3 if x["loc"][:1] == ("removed",) else 2]
            if len(at) < 2 or not isinstance(at[-1], int) or at in wrong:
                continue
            raw = json.loads(body)
            for k in at:
                raw = raw[k]
            name = next((v for k in ("asset", "text") if isinstance(raw, dict) and isinstance(v := raw.get(k), str) and v), "An entry")
            field = ".".join(str(k) for k in x["loc"][len(at):] if k not in ("icon", "text", "meme") or k == x["loc"][-1])
            wrong[at] = Refused(key="", name=name, error=f"{field}: " * bool(field) + x["msg"].removeprefix("Value error, "))
        if not wrong:
            raise
        raise _refuse(list(wrong.values())) from None


def _free(place: Place) -> None:
    r = jobs.running()
    if r and r["project"] == place.slug and r["kind"] in ("creative", "sfx", "analyze"):  # what else writes these files
        raise Busy(r)


def _same_as_seen(place: Place, rev: str) -> Edited:
    now = _now(place)
    if now.rev != rev:
        raise Fail(409, "changed_elsewhere")
    return now


def _moment(e: Overlay | SoundEffect) -> tuple:
    """When an entry says it is. Without the count of an overlay's name: the page moves that when another of the name goes."""
    on = getattr(e, "overlay", None)
    return (e.at, e.words, on, getattr(e, "scene", None), getattr(e, "until", None), getattr(e, "offset", None) if isinstance(e, SoundEffect)
            else None, e.event, None if on else e.nth)


def save_creative(place: Place, body: bytes) -> dict:
    """The page's decisions into the edit, and how all stands then."""
    _free(place)
    new = _sent(body)
    with _saving:
        was = _same_as_seen(place, new.rev)
        before = [*was.overlays, *was.effects]
        known = {entry_key(e) for e in (*before, *was.removed.overlays, *was.removed.effects)}
        elsewhere = [Refused(key=entry_key(e), name=e.asset, error=f"its file goes in {home}/")  # what was there already is no path of the page's
                     for home, entries in (("overlays", (*new.overlays, *new.removed.overlays)), ("sfx", (*new.effects, *new.removed.effects)))
                     for e in entries if not isinstance(e, Text) and entry_key(e) not in known
                     and not (e.asset.startswith(f"{home}/") and _plain(e.asset[len(home) + 1:]))]
        if elsewhere:
            raise _refuse(elsewhere)
        for old, now in (((*was.overlays, *was.removed.overlays), (*new.overlays, *new.removed.overlays)),
                         ((*was.effects, *was.removed.effects), (*new.effects, *new.removed.effects))):
            if len(now) < len(old):  # a changed one has another key, but it is there: so they are counted
                names = {entry_key(e): _name(e) for e in old}
                gone = Counter(map(entry_key, old)) - Counter(map(entry_key, now))
                raise Fail(400, "invalid", f"Not saved: {', '.join(names[k] for k in gone)} would be lost, neither kept nor removed.")
        there = {entry_key(e) for e in before}
        fresh = [e for e in (*new.overlays, *new.effects) if entry_key(e) not in there]
        check = _candidate(place, new) if fresh else None
        if check:
            # a moment that is not in the reel only leaves an entry out; but one that the user gives it now is a mistake
            moments = {_moment(e) for e in (*before, *was.removed.overlays, *was.removed.effects)}
            asked = {entry_key(e) for e in fresh if _moment(e) not in moments}
            wrong = check.refused + [Refused(key=x.key, name=x.name, error=x.why) for x in check.left_out if x.key in asked]
            if wrong:
                raise _refuse(wrong)
        with jobs._guard:  # no job of this server starts from here on; what came while the check ran is not written over
            _free(place)
            _same_as_seen(place, new.rev)
            for e in fresh:
                _fetch(place, e)
            _write(place, was, new)
            if check:
                save(place.root / "creative" / "check.json", check)
                for x in check.overlays:  # a frame it does not name shows something else than now: the next check draws it
                    for which in ("",) * (x.frame is None) + ("-end",) * (x.frame_end is None):
                        (place.root / "creative" / "check" / f"{x.key}{which}.jpg").unlink(missing_ok=True)
        log.info("%s: %d overlays, %d sounds, %d removed", place.edit, len(new.overlays), len(new.effects),
                 len(new.removed.overlays) + len(new.removed.effects))
        return creative(place)


def _write(place: Place, was: Edited, new: Edited) -> None:
    """The files that changed. What is put back leaves removed.json last: cut short, an entry is in two files, never in none."""
    overlays, effects, removed = _files(place)

    def with_old(now: list, old: list) -> list:
        return now + [e for e in old if e not in now]

    both = Removed(overlays=with_old(new.removed.overlays, was.removed.overlays), effects=with_old(new.removed.effects, was.removed.effects))
    if both != was.removed:
        save(removed, both)
    if new.effects != was.effects:
        save(effects, SoundEffects(effects=new.effects), exclude_none=True)
    if new.overlays != was.overlays:
        save(overlays, Overlays(overlays=new.overlays), exclude_none=True)
    if new.removed != both or not removed.exists():
        save(removed, new.removed)


def _candidate(place: Place, new: Edited) -> Check:
    """What the pipeline says of it. Nothing is written."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "candidate.json"
        f.write_text(json.dumps({k: [e.model_dump(mode="json") for e in getattr(new, k)] for k in ("overlays", "effects")}))
        try:
            r = subprocess.run([*jobs.PIPELINE, "creative", "check", "--project", str(place.root), "--candidate", str(f), "--json",
                                "--frames", "none"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=CHECK_S)
        except subprocess.TimeoutExpired:
            raise Fail(500, "invalid", "Not saved: the check took too long. Try again when nothing else runs.") from None
    try:
        if r.returncode == 0:
            return Check.model_validate_json(r.stdout)
    except ValueError as e:
        log.error("the check's answer: %s", e)
    raise Fail(500, "invalid", f"Not saved: the check failed. {jobs.said(r.stderr)['error']}")


def _fetch(place: Place, e: Overlay | SoundEffect) -> None:
    """The library's file that an entry names, into the edit when it is not there, as the check does it (creative.fetch)."""
    if isinstance(e, Text) or os.path.lexists(to := place.edit / e.asset):
        return
    found = [f for k in (("sfx",) if isinstance(e, SoundEffect) else ("logos", "memes") if isinstance(e, Icon) else ("memes",))
             for f in _listed(k) if f.stem == to.stem]
    src = next((f for f in found if f.suffix.lower() == to.suffix.lower()), found[0] if found else None)
    to.parent.mkdir(exist_ok=True)
    if src is None or to.parent.resolve() != place.edit.resolve() / to.parent.name:
        raise _refuse([Refused(key=entry_key(e), name=e.asset, error=f"there is no file {e.asset} in this reel")])
    part = to.with_name(f".{to.name}")  # whole, or not there
    try:
        if src.suffix.lower() == to.suffix.lower():
            shutil.copyfile(src, part)  # what is in it alone: a copy of one that is locked is locked, and cannot get its name
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), *(["-frames:v", "1", "-update", "1"] if
                            to.suffix.lower() == ".png" else []), str(part)], stdin=subprocess.DEVNULL, capture_output=True, check=True)
        put(part, to)
    finally:
        part.unlink(missing_ok=True)


# ---------- the library ----------


def _listed(kind: str) -> list[Path]:
    folder = library_dir() / kind
    return sorted(f for f in folder.iterdir() if f.is_file() and not f.is_symlink() and not f.name.startswith(".")) if folder.is_dir() else []


def _json(f: Path, field: str) -> list[dict]:
    """The entries of a file of any reel, which may be missing or broken: that reel's trouble, not this list's."""
    try:
        return [x for x in json.loads(f.read_text())[field] if isinstance(x, dict)]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("%s: %s", f, e)
        return []


def _uses(edit: Path) -> dict[str, set[str]]:
    """The library files that an edit uses, by kind. Pictures by the name's stem, as memes_used finds them ("cat-2.png" is cat.gif), but of
    two that fit the longer one."""
    found: dict[str, set[str]] = {k: set() for k in LIBRARY}
    pictures = [(k, f) for k in ("logos", "memes") for f in _listed(k)]
    for name in (str(o.get("asset") or "") for o in _json(edit / "overlays.json", "overlays")):
        fit = [(k, f) for k, f in pictures if name.startswith("overlays/")
               and ((stem := Path(name).stem) == f.stem or stem.startswith(f"{f.stem}-"))]
        longest = max((len(f.stem) for _, f in fit), default=0)
        for k, f in fit:
            if len(f.stem) == longest:
                found[k].add(f.name)
    heard = {str(e.get("asset") or "") for e in _json(edit / "sfx.json", "effects")}
    found["sfx"] = {f.name for f in _listed("sfx") if f"sfx/{f.name}" in heard}
    return found


def library() -> dict:
    """Every file of the library that the page can show, who uses it, and what the last analysis of the sounds says of it."""
    used: dict[tuple[str, str], list[str]] = {("memes", m): where for m, where in memes_used().items()}
    reels = [(p.name, p.edit) for f in sorted(projects_dir().glob("*/project.json")) if (p := _reel(f.parent.name))]
    for where, edit in reels + [(f"output/{e.name}", e) for e in sorted(ROOT.glob("output/edit*")) if e.is_dir()]:
        for kind, names in _uses(edit).items():
            for name in names if kind != "memes" else ():
                used.setdefault((kind, name), []).append(where)
    told = [f for f in (*projects_dir().glob("*/analysis/sounds.json"), ROOT / "output/sounds.json") if f.exists()]
    stock = {s.get("file"): s for f in sorted(told, key=lambda f: f.stat().st_mtime) for s in _json(f, "sounds")}  # the newest wins
    return {"files": [_entry(k, f, used, stock) for k, types in LIBRARY.items() for f in _listed(k) if f.suffix.lower() in types]}


def _reel(slug: str) -> Place | None:
    try:
        return projects.place(slug)
    except (ValueError, OSError) as e:
        log.warning("%s is left out: %s", slug, e)
        return None


def _entry(kind: str, f: Path, used: dict, stock: dict) -> dict:
    s = stock.get(f.name, {}) if kind == "sfx" else {}
    return {"kind": kind, "file": f.name, "used_in": used.get((kind, f.name), [])} | {
        k: s[k] for k in ("seconds", "volume") if isinstance(s.get(k), (int, float))}


def _picture(data: bytes) -> str | None:
    """The ending that a picture should have, by its content: what is saved from the web is often called something else."""
    for ext, it_is in ((".gif", data[:6] in (b"GIF87a", b"GIF89a")), (".png", data[:8] == b"\x89PNG\r\n\x1a\n"),
                       (".jpg", data[:3] == b"\xff\xd8\xff"), (".webp", data[:4] == b"RIFF" and data[8:12] == b"WEBP")):
        if it_is:
            return ext
    try:
        return ".svg" if ET.fromstring(data).tag == "{http://www.w3.org/2000/svg}svg" else None
    except (ET.ParseError, ValueError, LookupError):
        return None


def _is_sound(ext: str, f: Path) -> bool:
    """ffprobe finds a sound in it, read as what its name says and from this file only (a playlist would open others)."""
    kind = {".m4a": "mov", ".opus": "ogg", ".aif": "aiff"}.get(ext, ext[1:])
    r = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", kind, "-select_streams", "a:0",
                        "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(f)], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, timeout=60)
    return r.returncode == 0 and "audio" in r.stdout


def upload(kind: str, request) -> dict:
    """A file into library/<kind>/, under its own name made plain, with a number when another file has it: never over one that is there."""
    called = re.split(r"[/\\]", request.query.get("name", ""))[-1]
    stem, ext = os.path.splitext(called)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()).strip(".-")[:100] or "file"
    wrong = Fail(400, "library_type", name=called or "This file", types=TAKES[kind])
    if request.unread > UPLOAD:
        raise Fail(413, "too_large", name=called, size=f"{request.unread / 1e6:.0f} MB", most=f"{UPLOAD / 1e6:.0f} MB")
    data, folder = request.body(UPLOAD), library_dir() / kind
    ext = ext.lower() if kind == "sfx" else _picture(data)
    if ext not in LIBRARY[kind]:
        raise wrong
    folder.mkdir(parents=True, exist_ok=True)
    have = {f.stem: f for k in (("sfx",) if kind == "sfx" else ("logos", "memes")) for f in _listed(k)}  # an edit finds a picture by its stem
    with system.making(folder) as d:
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
                except OSError:  # a full disk: an empty file would pass for the one that is asked for
                    (folder / name).unlink()
                    raise
    log.info("%s added to the library's %s", name, kind)
    return next(x for x in library()["files"] if (x["kind"], x["file"]) == (kind, name))


def _source(name: str) -> str:
    """The library's file that a reel's sound is a copy of, maybe in another format; the sound's own name when there is none."""
    alike = [f.name for f in _listed("sfx") if f.stem == Path(name).stem]
    return name if name in alike or not alike else alike[0]


def set_licence(name: str, licence: Licence) -> dict:
    """For a sound of the library or of a reel, by the name that either has it under."""
    held = (*_listed("sfx"), *projects_dir().glob("*/edit/sfx/*"), *ROOT.glob("output/edit*/sfx/*"))
    if not _plain(name) or not any(f.name == name and f.is_file() and not f.is_symlink() for f in held):
        raise Fail(404, "invalid", "There is no such file.")
    licence.text = " ".join(licence.text.split())
    if licence.licence == "credit" and not licence.text:
        raise Fail(400, "invalid", "Write the credit to show under the post.")
    with _saving:
        all_ = _load(projects_dir() / "credits.json", Licences) or Licences()
        all_.root[f"sfx/{_source(name)}"] = licence
        save(projects_dir() / "credits.json", all_)
    return library()


# ---------- the exports ----------


def _export(place: Place, name: str, *kinds: str) -> Path:
    m = EXPORT.fullmatch(name)
    if not m or m[3] not in kinds or place.root is None and m[1] not in ("reel", "reel-4k"):
        raise Fail(404, "invalid", "There is no such export.")
    return _file(place.root, "exports", name) if place.root else _file(place.edit.parent, name)


def _captions(video: Path) -> dict | None:
    """What the pipeline's check of the captions found (captions.check): None when this video's were not checked."""
    f = video.with_name(f"{video.stem}.captions.md")
    if not f.is_file() or f.stat().st_mtime < video.stat().st_mtime:  # it is written after the video: an older one is of another
        return None
    text = f.read_text()
    m = re.search(r"(\d+) words: (\d+) heard while on screen", text)
    todo = text.partition("\n## To check\n")[2].partition("\n## ")[0]
    return m and {"words": int(m[1]), "heard": int(m[2]),
                  "to_check": [{"at": float(t), "text": what} for t, what in re.findall(r"^- (\d+\.\d\d) s:? (.*)$", todo, re.M)]}


def _shown(place: Place, video: Path) -> dict:
    at, srt, still = video.stat(), video.with_suffix(".srt"), video.with_suffix(".jpg")
    return {"file": video.name, "size": EXPORT.fullmatch(video.name)[2] or "preview", "made_at": projects._iso(at.st_mtime), "bytes": at.st_size,
            "stale": projects.stale(place, video), "srt": srt.name if srt.is_file() else None,
            # written after the video: an older one is of a video that this one replaced
            "cover": still.name if still.is_file() and still.stat().st_mtime >= at.st_mtime else None, "captions": _captions(video)}


def _open_items(place: Place, now: Edited) -> list[dict]:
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
        out.append(item("not_reviewed", f"{todo} proposal{'s' * (todo > 1)} not reviewed", "creative"))
    check, stale = _check_of(place, now)
    if stale and entries:
        out.append(item("check_stale", "What is on screen was not checked since the last change", "creative"))
    lost = {x.key for x in check.left_out} if check else set()
    broken = {x.key for x in check.refused} if check else set()
    for e in entries:
        if entry_key(e) in broken:  # the render stops on it: said before minutes are spent
            out.append(item("refused", f'The export will stop on "{e.text if isinstance(e, Text) else Path(e.asset).name}": mend it, or remove it', "creative"))
        if e.by == "user" and entry_key(e) in lost:
            kind = "sound" if isinstance(e, SoundEffect) else e.type
            out.append(item("left_out", f'1 {kind} lost its moment: "{e.text if isinstance(e, Text) else Path(e.asset).name}"', "creative"))
    return out


def _made_here(place: Place, name: str) -> bool:
    """Whether a sound was made for this reel: a run's report, or a script that such a run kept, names it."""
    here = (place.root or place.edit.parent) / "creative"
    folders = [here, *here.glob("history/*")]  # a later run puts away the report, and a script of the same name
    if any(a.get("name") == f"sfx/{name}" for d in folders for a in _json(d / "report.json", "added")):
        return True
    named = re.compile(rf"""(?<![\w-]){re.escape(name)}|["']{re.escape(Path(name).stem)}["']""")  # as creative_run._made_by looks
    return any(named.search(f.read_text(errors="replace")) for d in folders for f in d.glob("make/*.py"))


def _credits(place: Place, effects: list[SoundEffect]) -> list[dict]:
    """The licence of each sound of the reel (C9), the first that applies."""
    sounds = place.analysis / "sounds.json" if place.root else place.analysis.parent / "sounds.json"
    stock = {s.get("file"): str(s.get("credit") or "") for s in _json(sounds, "sounds")}
    said, files, out = (_load(projects_dir() / "credits.json", Licences) or Licences()).root, _listed("sfx"), []
    for name in dict.fromkeys(Path(e.asset).name for e in effects):
        src = _source(name)  # one that has left the library is known by its analysis
        credit = stock.get(src, "")
        if mine := said.get(f"sfx/{src}"):  # the user's word is above all others
            licence, text = mine.licence, mine.text
        elif src not in stock and not any(f.name == src for f in files) and _made_here(place, name):
            licence, text = "none", ""
        elif re.search(r"\bCC[ -]?0", credit):
            licence, text = "none", ""
        elif re.search(r"\bCC[ -]?BY(?!-N)", credit):  # not NC and ND: a credit alone does not settle those
            licence, text = "credit", credit
        else:
            licence, text = "unknown", ""
        out.append({"file": name, "licence": licence, "text": text})
    return out


def exports(place: Place) -> dict:
    now, uses = _now(place), _uses(place.edit)
    preview = (place.root / "exports" if place.root else place.edit.parent) / "reel.mp4"
    return {"open": _open_items(place, now), "exports": [_shown(place, f) for f in projects.exports(place) if not f.is_symlink()],
            "preview": _shown(place, preview) if preview.is_file() and not preview.is_symlink() else None,
            "credits": _credits(place, now.effects), "pictures": sorted(uses["logos"] | uses["memes"])}
