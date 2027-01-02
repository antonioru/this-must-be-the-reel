"""The creative review: what Claude proposed, and what the user decided on it.

See C7 and C10 of docs/contracts.md. A save writes the edit's overlays.json and sfx.json
and the reel's creative/removed.json, all or nothing of what was sent: only on the files that the
page has seen (`rev`), never while a job that writes them runs, and never with an entry gone
missing. An entry that is new or changed is first checked by the engine (`reel creative check
--candidate`), which writes nothing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import tempfile
import threading
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from shared import (
    Check,
    Cut,
    Model,
    Overlay,
    Overlays,
    Project,
    Refused,
    Removed,
    Report,
    SoundEffect,
    SoundEffects,
    Text,
    entry_key,
    library_dir,
    name_of,
    save,
)
from shared.library import copy_as, files_of, folders_for, pattern_of, pick

from . import files, jobs, library
from .errors import TEXT, RequestError
from .jobs import BusyError
from .reel_folder import Place

log = logging.getLogger(__name__)


CHECK_S = 300  # how long the check of a save may take: seconds, but more beside a 4K export
_saving = threading.Lock()  # one save at a time: each reads what it then replaces


class Edited(Model):
    """What the page sends (CreativeSave of C10), and the same of the files as they are."""

    rev: str
    overlays: list[Overlay]
    effects: list[SoundEffect]
    removed: Removed


def require_open(place: Place) -> None:
    """Fail while Creative and Export are blocked (C11)."""
    if not place.cut.exists():
        raise RequestError(409, "not_analysed")
    if not Project.load(place.root).scenes_saved_at:
        raise RequestError(409, "scenes_first")


def current(place: Place) -> Edited:
    """The three files as they are, and `rev`, which names their bytes."""
    raw = {
        f: f.read_bytes() if f.exists() else b""
        for f in (place.overlays, place.sfx, place.removed)
    }

    def checked[M: Model](f: Path, kind: type[M]) -> M:
        try:
            return kind.model_validate_json(raw[f]) if raw[f] else kind()
        except ValueError as e:
            raise RequestError(500, "invalid", f"{f}: {e}") from None

    return Edited(
        rev=hashlib.sha1(b"".join(raw.values())).hexdigest()[:12],
        overlays=checked(place.overlays, Overlays).overlays,
        effects=checked(place.sfx, SoundEffects).effects,
        removed=checked(place.removed, Removed),
    )


def last_check(place: Place, now: Edited) -> tuple[Check | None, bool]:
    """The last check, and whether it is out of date.

    It is with another cut, framing or colour, or an entry that it says nothing of.
    """
    check = files.made(place.check, Check)
    if not check:
        return None, True
    told = {
        x.key
        for part in (check.overlays, check.sounds, check.left_out, check.refused)
        for x in part
    }
    cut = files.saved(place.cut, Cut)
    made = place.check.stat().st_mtime
    moved = any(f.exists() and f.stat().st_mtime > made for f in (place.shots, place.color))
    same = cut is not None and check.cut_saved_at == cut.saved_at
    return check, moved or not same or any(
        entry_key(e) not in told for e in (*now.overlays, *now.effects)
    )


def creative(place: Place) -> dict:
    """The review as the page shows it (Creative of C10)."""
    now = current(place)
    check, stale = last_check(place, now)
    report = files.made(place.report, Report)

    def items(entries: list) -> list[dict]:
        return [{"key": entry_key(e), "entry": e.model_dump(mode="json")} for e in entries]

    return {
        "rev": now.rev,
        "overlays": items(now.overlays),
        "effects": items(now.effects),
        "removed": {
            "overlays": items(now.removed.overlays),
            "effects": items(now.removed.effects),
        },
        "check": check and check.model_dump(mode="json"),
        "check_stale": stale,
        "report": report and report.model_dump(mode="json"),
    }


def _refuse(entries: list[Refused]) -> RequestError:
    return RequestError(
        400,
        "refused",
        more={"entries": [r.model_dump() for r in entries]},
        entry=entries[0].name,
        why=entries[0].error,
    )


def _sent(body: bytes) -> Edited:
    """What the page sent.

    An entry that is none is refused by its name: it has no key, as that is made of a valid one.
    """
    try:
        return Edited.model_validate_json(body)
    except ValidationError as e:
        wrong: dict[tuple, Refused] = {}
        for x in e.errors():
            at = x["loc"][: 3 if x["loc"][:1] == ("removed",) else 2]
            if len(at) < 2 or not isinstance(at[-1], int) or at in wrong:
                continue
            raw = json.loads(body)
            for k in at:
                raw = raw[k]
            name = next(
                (
                    v
                    for k in ("asset", "text")
                    if isinstance(raw, dict) and isinstance(v := raw.get(k), str) and v
                ),
                "An entry",
            )
            field = ".".join(
                str(k)
                for k in x["loc"][len(at) :]
                if k not in ("icon", "text", "meme") or k == x["loc"][-1]
            )
            wrong[at] = Refused(
                key="",
                name=name,
                error=f"{field}: " * bool(field) + x["msg"].removeprefix("Value error, "),
            )
        if not wrong:
            raise
        raise _refuse(list(wrong.values())) from None


def _free(place: Place) -> None:
    r = jobs.running()
    # what else writes these files
    if r and r["project"] == place.slug and r["kind"] in ("creative", "analyze"):
        raise BusyError(r)


def _same_as_seen(place: Place, rev: str) -> Edited:
    now = current(place)
    if now.rev != rev:
        raise RequestError(409, "changed_elsewhere")
    return now


def _moment(e: Overlay | SoundEffect) -> tuple:
    """When an entry says it is.

    Without the count of an overlay's name: the page moves that when another of the name goes.
    """
    on = getattr(e, "overlay", None)
    return (
        e.at,
        e.words,
        on,
        getattr(e, "scene", None),
        getattr(e, "until", None),
        getattr(e, "offset", None) if isinstance(e, SoundEffect) else None,
        e.event,
        None if on else e.nth,
    )


def save_creative(place: Place, body: bytes) -> dict:
    """The page's decisions into the edit, and how all stands then."""
    _free(place)
    new = _sent(body)
    with _saving:
        was = _same_as_seen(place, new.rev)
        before = [*was.overlays, *was.effects]
        known = {entry_key(e) for e in (*before, *was.removed.overlays, *was.removed.effects)}
        # what was there already is no path of the page's
        elsewhere = [
            Refused(key=entry_key(e), name=e.asset, error=f"its file goes in {home}/")
            for home, entries in (
                ("overlays", (*new.overlays, *new.removed.overlays)),
                ("sfx", (*new.effects, *new.removed.effects)),
            )
            for e in entries
            if not isinstance(e, Text)
            and entry_key(e) not in known
            and not all(
                name.startswith(f"{home}/") and files.is_plain(name[len(home) + 1 :])
                for name in files_of(e)
            )
        ]
        if elsewhere:
            raise _refuse(elsewhere)
        for old, now in (
            ((*was.overlays, *was.removed.overlays), (*new.overlays, *new.removed.overlays)),
            ((*was.effects, *was.removed.effects), (*new.effects, *new.removed.effects)),
        ):
            # a changed one has another key, but it is there: so they are counted
            if len(now) < len(old):
                names = {entry_key(e): name_of(e) for e in old}
                gone = Counter(map(entry_key, old)) - Counter(map(entry_key, now))
                raise RequestError(
                    400,
                    "invalid",
                    f"Not saved: {', '.join(names[k] for k in gone)} would be lost, neither kept "
                    "nor removed.",
                )
        there = {entry_key(e) for e in before}
        fresh = [e for e in (*new.overlays, *new.effects) if entry_key(e) not in there]
        check = _candidate(place, new) if fresh else None
        if check:
            # a moment that is not in the reel only leaves an entry out; but one that the user
            # gives it now is a mistake
            moments = {_moment(e) for e in (*before, *was.removed.overlays, *was.removed.effects)}
            asked = {entry_key(e) for e in fresh if _moment(e) not in moments}
            wrong = check.refused + [
                Refused(key=x.key, name=x.name, error=x.why)
                for x in check.left_out
                if x.key in asked
            ]
            if wrong:
                raise _refuse(wrong)
        # no job of this server starts from here on; what came while the check ran is not written
        # over
        with jobs.guard:
            _free(place)
            _same_as_seen(place, new.rev)
            for e in fresh:
                _fetch(place, e)
            _write(place, was, new)
            if check:
                save(place.check, check)
                # a frame it does not name shows something else than now: the next check draws it
                for x in check.overlays:
                    for which in ("",) * (x.frame is None) + ("-end",) * (x.frame_end is None):
                        (place.check_files / f"{x.key}{which}.jpg").unlink(missing_ok=True)
        log.info(
            "%s: %d overlays, %d sounds, %d removed",
            place.edit,
            len(new.overlays),
            len(new.effects),
            len(new.removed.overlays) + len(new.removed.effects),
        )
        return creative(place)


def _write(place: Place, was: Edited, new: Edited) -> None:
    """The files that changed.

    What is put back leaves removed.json last: cut short, an entry is in two files, never in none.
    """

    def with_old(now: list, old: list) -> list:
        return now + [e for e in old if e not in now]

    both = Removed(
        overlays=with_old(new.removed.overlays, was.removed.overlays),
        effects=with_old(new.removed.effects, was.removed.effects),
    )
    if both != was.removed:
        save(place.removed, both)
    if new.effects != was.effects:
        save(place.sfx, SoundEffects(effects=new.effects), exclude_none=True)
    if new.overlays != was.overlays:
        save(place.overlays, Overlays(overlays=new.overlays), exclude_none=True)
    if new.removed != both or not place.removed.exists():
        save(place.removed, new.removed)


def _candidate(place: Place, new: Edited) -> Check:
    """What the engine says of it. Nothing is written."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "candidate.json"
        f.write_text(
            json.dumps(
                {
                    k: [e.model_dump(mode="json") for e in getattr(new, k)]
                    for k in ("overlays", "effects")
                }
            )
        )
        of = ("--project", str(place.root), "--candidate", str(f), "--json", "--frames", "none")
        try:
            return Check.model_validate_json(jobs.ask("creative", "check", *of, seconds=CHECK_S))
        except subprocess.TimeoutExpired:
            raise RequestError(
                500,
                "invalid",
                "Not saved: the check took too long. Try again when nothing else runs.",
            ) from None
        except RequestError as e:
            why = e.error
        except ValueError as e:  # of an engine that was replaced by another version meanwhile
            log.error("the check's answer: %s", e)
            why = TEXT["cut_off"]
    raise RequestError(500, "invalid", f"Not saved: the check failed. {why}")


def _fetch(place: Place, e: Overlay | SoundEffect) -> None:
    """Put the library's files that an entry names into the edit when they are not there.

    Its picture or its sound, and the pattern behind a meme: as the check does it (check.fetch).
    """
    if isinstance(e, Text):
        return
    for name in files_of(e):
        if os.path.lexists(to := place.edit / name):
            continue
        src = (
            pick((f for kind in folders_for(e) for f in library.listed(kind)), to)
            if name == e.asset
            else pattern_of(name, library_dir())
        )
        to.parent.mkdir(exist_ok=True)
        if src is None or to.parent.resolve() != place.edit.resolve() / to.parent.name:
            raise _refuse(
                [
                    Refused(
                        key=entry_key(e),
                        name=e.asset,
                        error=f"there is no file {name} in this reel",
                    )
                ]
            )
        copy_as(src, to)
