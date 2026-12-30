"""The jobs: the pipeline's commands, run in the background, one at a time on this computer (C5 and C6 of
roadmap/dev/00-contracts.md). And what the server's parts share: a reel's Place, and Fail with the error texts.

A job is a process of its own that holds projects_dir()/.lock (reel_ir.system) as long as it lives: two servers, or a server that
died and the next one, never run two. Its state is in <the reel>/jobs/<kind>.json, and all it says in <kind>.log, from
which the step, the count and the last "now …" line are read.
"""

# ponytail: no queue (a second start is refused, with what is running), and no events: the page asks once a second

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, NamedTuple, get_args

from reel_ir import IconStyle, Language, Model, projects_dir, save, system

from .ffmpeg import TOOLS

log = logging.getLogger(__name__)

PIPELINE = [sys.executable, "-m", "reel_pipeline"]  # tests replace it with a stand-in
OPTIONS: dict[str, dict[str, tuple]] = {  # each kind's options, and all the values they can have
    "models": {"language": get_args(Language)}, "analyze": {},
    "creative": {"icons": get_args(IconStyle)}, "check": {}, "sfx": {}, "render": {}, "export": {"size": ("4k", "1080")}}
DEFAULTS = {"models": {"language": "en"}, "creative": {"icons": "hand"}, "export": {"size": "4k"}}
NAMES = {"models": "The download", "analyze": "The analysis", "creative": "The creative analysis", "check": "The check",
         "sfx": "The search for sounds", "render": "The preview", "export": "The export"}
TERM_S, KILL_S = 10, 2  # how long a stopped job may take to clean up, and then to die
# A full disk: in the words of Python and ffmpeg; by the numbers of Windows, whose words are in the user's language; and by ffmpeg's exit status, -28,
# where nobody kept its words
FULL = re.compile(r"No space left on device|\[WinError (39|112)\]|exit status (228|4294967268)\.")

# The sentences of roadmap/ux.md ("Errors"), by code: those that the server says itself (the rest come from the pipeline).
TEXT = {
    "no_file": "There is no file at {path}.",
    "not_video": "{name} is not a video that can be opened here. A MOV or MP4 file works best.",
    "no_ffmpeg": "The tool that reads videos is missing. Ask Claude to open the editor again: that fetches it.",
    "no_room": "Not enough room on the disk: {free} free, about {needed} needed.",
    "disk_full": "The disk is full. Make room on it, then try again.",
    "not_readable": "This computer did not let the app open {name}. Ask Claude to help you allow it.",
    "bad_script": "There are no spoken words in {name}.",
    "script_type": "{name} is not a .md, .txt, .srt or .vtt file.",
    "recording_moved": "The recording is not where it was: {path}. Put it back there to go on.",
    "busy": '{job} of "{project}" is running. One job at a time: wait for it, or stop it.',
    "interrupted": "It was cut off when the app closed. Start it again.",
    "cut_off": "It was cut off before the end. Close other programs, then start it again.",
    "not_analysed": "The analysis has not run yet.",
    "scenes_first": "Save the scenes first: that is the button Next in the step Scenes.",
    "too_large": "{name} is too large ({size}; at most {most}).",
    # for Claude to read (claude.py)
    "no_page_open": "The editor is ready, and no page shows it now. Open {url} in the browser pane, as the skill says, then ask again.",
    "page_busy": "The page is still at work on something. Ask again in a moment.",
    "page_silent": "The page did not answer in time. Look at what it shows, then ask again.",
    "nothing_left": "At least one scene has to stay in the video.",
    "no_page": "The page is not built yet. In a terminal: cd apps/ui/web && pnpm install && pnpm build",
}


class Fail(Exception):
    """A request that is refused: the server answers {error, code} and `more` (such as "entries") with this status.
    The error is the code's own sentence, filled in with `words`, unless another is given."""

    def __init__(self, status: int, code: str, error: str | None = None, more: dict | None = None, **words: object):
        self.status, self.code, self.error, self.more = status, code, error or TEXT[code].format(**words), more or {}
        super().__init__(self.error)


class Place(NamedTuple):
    """Where a reel is. In single mode (`reel-ui --analysis A --edit E`) there is no project: `root` is None."""

    slug: str
    name: str
    jobs: Path  # state and logs of its jobs
    root: Path | None
    edit: Path
    analysis: Path  # read only


class Busy(Fail):
    def __init__(self, running: dict):
        self.running = running
        super().__init__(409, "busy", job=NAMES.get(running["kind"], "A job"), project=running["name"] or "the models")


class State(Model):
    """jobs/<kind>.json. What the job said is in its log, not here."""

    kind: str
    state: Literal["idle", "running", "done", "failed", "stopped", "interrupted"] = "idle"
    started: str | None = None
    ended: str | None = None
    error: str | None = None
    options: dict[str, str | int] = {}
    ending: Literal["stopped", "interrupted"] | None = None  # why it is being ended, set before it is told to


_guard = threading.RLock()  # of this server's looks at the lock, its starts, and the state files
_mine: dict[tuple[Path, str], tuple[Place, threading.Thread]] = {}  # the jobs this server started, until their end is written
_unwritten: dict[tuple[Path, str], State] = {}  # the ends that could not be written, on a full disk: only this server knows them


def models_place() -> Place:
    """Where the `models` job is kept, which is about no reel."""
    d = projects_dir() / ".jobs"
    return Place("", "", d, None, d, d)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _log(place: Place, kind: str) -> Path:
    if place.root is None and kind == "export":  # single mode: beside its video, as it always was
        return place.edit.parent / "reel-4k.log"
    return place.jobs / f"{kind}.log"


def command(kind: str, place: Place, options: dict) -> list[str]:
    """The command line of a job. ValueError for anything that is not in the lists: of what the page sends, only the reel's
    slug (in its folder's path) and these values get here."""
    if kind not in OPTIONS:
        raise ValueError(f"There is no job {kind!r}.")
    for k, v in options.items():
        allowed = OPTIONS[kind].get(k, ())
        if not any(type(v) is type(a) and v == a for a in allowed):  # 15, not "15", 15.0 or True
            raise ValueError(f"{kind} does not take {k} = {v!r}" + (f": one of {', '.join(map(str, allowed))}" if allowed else ""))
    o = DEFAULTS.get(kind, {}) | options
    if kind == "models":
        return [*PIPELINE, "download-models", "--language", o["language"]]
    if place.root is None:
        if kind != "export" or o["size"] != "4k":
            raise ValueError("Only a 4K export can be made here.")
        return [*PIPELINE, "render", "--4k", "--edit", str(place.edit), "--out", str(place.edit.parent / "reel-4k.mp4")]
    of = ["--project", str(place.root)]
    if kind == "creative":
        return [*PIPELINE, "creative", "run", *of, "--icons", o["icons"]]
    if kind == "check":
        return [*PIPELINE, "creative", "check", *of]
    if kind == "export":
        out = place.root / "exports" / f"reel-{o['size']}-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
        return [*PIPELINE, "render", *of, f"--{o['size']}", "--out", str(out)]
    return [*PIPELINE, kind, *of]


# ---------- the lock ----------


def _take() -> int:
    """The lock's descriptor, held; Busy when a job holds it."""
    f = projects_dir() / ".lock"
    f.parent.mkdir(parents=True, exist_ok=True)
    while (fd := system.take(f)) is None:
        if held := _held():
            raise Busy(held)
        time.sleep(0.01)  # no job: another server is looking whether it is free, which holds it too for a moment
    return fd


def _held() -> dict | None:
    """What the job that holds the lock wrote into it: project, name, kind, pid, started. None: the lock is free."""
    f = projects_dir() / ".lock"
    with _guard:
        for _ in range(20):
            if not system.held(f):
                return None
            try:
                return json.loads(f.read_bytes())
            except ValueError:
                time.sleep(0.02)  # another server is just writing it
    return {"project": "", "name": "", "kind": "", "pid": None, "started": ""}


def _write(fd: int, held: dict) -> None:
    body = json.dumps(held).encode()
    os.lseek(fd, 0, os.SEEK_SET)
    os.ftruncate(fd, 0)
    os.write(fd, body)


def running() -> dict | None:
    """The job that runs on this computer (Running of C10), whichever server started it."""
    held = _held()
    return held and {k: held[k] for k in ("project", "name", "kind", "started")}


# ---------- a job's state ----------


def _load(place: Place, kind: str) -> State:
    f = place.jobs / f"{kind}.json"
    try:
        s, end = State.model_validate_json(f.read_text()), _unwritten.get((place.jobs, kind))
        return end if end and end.started == s.started else s
    except FileNotFoundError:
        return State(kind=kind)
    except ValueError as e:
        log.warning("%s cannot be read, as if it never ran: %s", f, e)
        return State(kind=kind)


def _alive(place: Place, s: State) -> dict | None:
    """The lock's content, when it is this very run that holds it."""
    held = _held()
    return held if held and (held["project"], held["kind"], held["started"]) == (place.slug, s.kind, s.started) else None


def tools_gone() -> bool:
    """ffmpeg is not there any more: a virus scanner can take it away while the page is open. What Windows says then does not name it."""
    return not all(map(shutil.which, TOOLS))


def said(text: str) -> dict:
    """What a log tells (C5): the last step, how far it is (0 to 1), the last "now …" line, and what went wrong."""
    step = progress = detail = error = last = None
    lines = text.splitlines()  # \r ends one too: ffmpeg's own counter
    for line in lines:
        m = re.match(r"\d\d:\d\d:\d\d ([A-Z]+) +[\w.]+: (.*)", line)
        if not m:
            if line[:1] not in " [":  # ffmpeg's and OpenCV's own lines begin so. They are no reason: ffmpeg writes some when the job is gone
                # Windows ends no job for want of memory: numpy says it, or OpenCV
                last = None if re.search("MemoryError|Insufficient memory", line) else line.strip()
            continue
        last = None  # it was at work then. If nothing else comes, something outside ended it: a computer that is out of memory
        if m[1] == "ERROR":
            error = m[2]
        if s := re.fullmatch(r"step ([a-z-]+) (\d+)/(\d+)", m[2]):
            step, progress = {"name": s[1], "i": int(s[2]), "n": int(s[3])}, None
        elif c := re.fullmatch(r"(\w[\w ]*?) (\d+) of (\d+) (frames|seconds|MB)", m[2]):
            progress = round(min(1.0, int(c[2]) / int(c[3])), 4) if step and int(c[3]) else None
        elif d := re.fullmatch(r"now (.+)", m[2]):
            detail = d[1]
    error = TEXT["disk_full"] if FULL.search(text) else (error or last or TEXT["cut_off"])[:300]
    return {"step": step, "progress": progress, "detail": detail, "error": error, "log": "\n".join(lines[-40:])}


def _said(place: Place, kind: str) -> dict:
    # ponytail: the whole log each time, of 100 KB at most in practice; from its end when a job ever says megabytes
    try:
        return said(_log(place, kind).read_text(errors="replace"))
    except FileNotFoundError:
        return said("")


def read(place: Place, kind: str) -> dict:
    """The job's last run (Job of C10), or idle."""
    for patience in (0.3, 0):  # another server's job may have ended a moment ago, its state not written yet
        with _guard:
            s = _load(place, kind)
            if s.state != "running" or (place.jobs, kind) in _mine or _alive(place, s):
                break
            if not patience:  # nobody saw its end: its server was killed
                f = _log(place, kind)
                at = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat(timespec="seconds") if f.exists() else _now()
                s = _end_state(place, s, s.ending or "interrupted", at)
        time.sleep(patience)
    told = _said(place, kind) if s.state != "idle" else said("")
    return {k: told[k] for k in ("step", "progress", "detail", "log")} | s.model_dump(exclude={"ending"})


def _end_state(place: Place, s: State, state: str, at: str) -> State:
    error = {"failed": lambda: TEXT["no_ffmpeg"] if tools_gone() else _said(place, s.kind)["error"],
             "interrupted": lambda: TEXT["interrupted"]}.get(state)
    s = s.model_copy(update={"state": state, "ended": at, "error": error and error(), "ending": None})
    try:
        save(place.jobs / f"{s.kind}.json", s)
    except OSError as e:  # without an answer, the page would show the job running for ever
        log.error("%s", e)
        if s.error and FULL.search(str(e)):  # its log is on the same disk, and could not say it
            s = s.model_copy(update={"error": TEXT["disk_full"]})
        _unwritten[place.jobs, s.kind] = s
    return s


# ---------- start and stop ----------


def start(place: Place, kind: str, options: dict) -> dict:
    """Starts it, and its state (Job). ValueError for options not in the lists, Busy when a job runs."""
    cmd = command(kind, place, options)
    with _guard:
        fd, proc = _take(), None
        s = State(kind=kind, state="running", started=_now(), options=DEFAULTS.get(kind, {}) | options)
        try:
            held = {"project": place.slug, "name": place.name, "kind": kind, "pid": None, "started": s.started}
            _write(fd, held)
            place.jobs.mkdir(parents=True, exist_ok=True)
            with _log(place, kind).open("w") as out:
                save(place.jobs / f"{kind}.json", s)  # before it starts: whatever happens then, it is known that it ran
                proc = system.start(cmd, fd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                    env=os.environ | {"PYTHONUNBUFFERED": "1"})
            t = threading.Thread(target=_watch, args=(proc, place, kind), daemon=True)
            _mine[place.jobs, kind] = place, t
            t.start()
            _write(fd, held | {"pid": proc.pid})
        except OSError as e:  # no room, no such command
            log.error("%s could not start: %s", kind, e)
            if proc:
                system.end(proc.pid, hard=True)
            else:  # it is our own Python that is gone, or forbidden: Windows does not say which program it was. The rest in the system's words
                why = TEXT["not_readable"].format(name=e.filename or cmd[0]) if isinstance(e, (FileNotFoundError, PermissionError)) else \
                    TEXT["disk_full"] if FULL.search(str(e)) else str(e)[:300]
                save(place.jobs / f"{kind}.json", s.model_copy(update={"state": "failed", "ended": _now(), "error": why}))
        finally:
            os.close(fd)  # the job has its own copy: the lock is free when the job is gone
        log.info("%s started: %s", kind, " ".join(cmd))
    return read(place, kind)


def _watch(proc: subprocess.Popen, place: Place, kind: str) -> None:
    """Waits for the job's end and writes it down."""
    code = system.wait(proc)
    with _guard:
        if _mine.get((place.jobs, kind), (None, None))[1] is threading.current_thread():  # else the next run is written there already
            try:
                s = _load(place, kind)
                _end_state(place, s, "done" if code == 0 else s.ending or "failed", _now())
            finally:
                del _mine[place.jobs, kind]
    log.info("%s ended (%s)", kind, code)


def _end(place: Place, kind: str, why: str) -> None:
    with _guard:
        s = _load(place, kind)
        held = _alive(place, s) if s.state == "running" else None
        if not (held and held["pid"]):
            return
        try:
            save(place.jobs / f"{kind}.json", s.model_copy(update={"ending": why}))
        except OSError as e:  # a full disk is a reason to stop it, not to go on
            log.error("%s", e)
        thread = _mine.get((place.jobs, kind), (None, None))[1]
    for hard, patience in ((False, TERM_S), (True, KILL_S)):
        with _guard:
            if not _alive(place, s):  # never a number whose lock is free: it may be another process by now
                break
            system.end(held["pid"], hard)
        until = time.monotonic() + patience
        while time.monotonic() < until and _alive(place, s):
            time.sleep(0.05)
    if thread:
        thread.join(KILL_S)


def stop(place: Place, kind: str) -> dict:
    """Ends it with all that it started, and its state then. One that does not run stays as it is."""
    _end(place, kind, "stopped")
    return read(place, kind)


def close() -> None:
    """The server ends, and the job that it started with it."""
    for (_, kind), (place, _) in list(_mine.items()):
        _end(place, kind, "interrupted")
