"""The jobs: the engine's commands, run in the background, one at a time on this computer.

See C5 and C6 of docs/contracts.md.

A job is a process of its own that holds projects_dir()/.lock (shared.os_differences) as long as it
lives: two servers, or a server that died and the next one, never run two. Its state is in <the
reel>/jobs/<kind>.json, and all it says in <kind>.log, from which the step, the count and the last
"now …" line are read, and whether it ended well when its server was killed.
"""

# ponytail: no queue (a second start is refused, with what is running), and no events: the page
# asks once a second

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
from pathlib import Path
from typing import Literal, NamedTuple, get_args

from shared import IconStyle, Language, Model, iso, now, os_differences, projects_dir, save

from .errors import FULL, TEXT, RequestError
from .install_ffmpeg import TOOLS
from .reel_folder import Place

log = logging.getLogger(__name__)

ENGINE = [sys.executable, "-m", "engine"]  # tests replace it with a stand-in
TERM_S, KILL_S = 10, 2  # how long a stopped job may take to clean up, and then to die


class Kind(NamedTuple):
    """A kind of job. Which command of the engine it runs is in `command`."""

    name: str  # in a message to the user
    # all the values that each can have. The first is taken when none is given
    options: dict[str, tuple]


KINDS = {
    "models": Kind("The download", {"language": get_args(Language)}),
    "analyze": Kind("The analysis", {}),
    "creative": Kind("The creative analysis", {"icons": get_args(IconStyle)}),
    "check": Kind("The check", {}),
    "sfx": Kind("The search for sounds", {}),
    "render": Kind("The preview", {}),
    "export": Kind("The export", {"size": ("4k", "1080")}),
}


class BusyError(RequestError):
    """Another job runs: one at a time on this computer."""

    def __init__(self, running: dict) -> None:
        self.running = running
        kind = KINDS.get(running["kind"])
        super().__init__(
            409,
            "busy",
            job=kind.name if kind else "A job",
            project=running["name"] or "the models",
        )


class State(Model):
    """jobs/<kind>.json. What the job said is in its log, not here."""

    kind: str
    state: Literal["idle", "running", "done", "failed", "stopped", "interrupted"] = "idle"
    started: str | None = None
    ended: str | None = None
    error: str | None = None
    options: dict[str, str | int] = {}
    # why it is being ended, set before it is told to
    ending: Literal["stopped", "interrupted"] | None = None


guard = threading.RLock()  # of this server's looks at the lock, its starts, and the state files
# the jobs this server started, until their end is written
_mine: dict[tuple[Path, str], tuple[Place, threading.Thread]] = {}
# the ends that could not be written, on a full disk: only this server knows them
_unwritten: dict[tuple[Path, str], State] = {}


def models_place() -> Place:
    """Where the `models` job is kept, which is about no reel."""
    d = projects_dir() / ".jobs"
    return Place("", "", d, None, d, d)


def _log(place: Place, kind: str) -> Path:
    if place.root is None and kind == "export":  # single mode: beside its video, as it always was
        return place.exports / "reel-4k.log"
    return place.jobs / f"{kind}.log"


def _with_defaults(kind: str, options: dict) -> dict:
    return {k: allowed[0] for k, allowed in KINDS[kind].options.items()} | options


def command(kind: str, place: Place, options: dict) -> list[str]:
    """The command line of a job.

    ValueError for anything that is not in the lists: of what the page sends, only the reel's slug
    (in its folder's path) and these values get here.
    """
    if kind not in KINDS:
        raise ValueError(f"There is no job {kind!r}.")
    for k, v in options.items():
        allowed = KINDS[kind].options.get(k, ())
        if v not in allowed:
            raise ValueError(
                f"{kind} does not take {k} = {v!r}"
                + (f": one of {', '.join(map(str, allowed))}" if allowed else "")
            )
    o = _with_defaults(kind, options)
    if kind == "models":
        return [*ENGINE, "download-models", "--language", o["language"]]
    if place.root is None:
        if kind != "export" or o["size"] != "4k":
            raise ValueError("Only a 4K export can be made here.")
        return [
            *ENGINE,
            "render",
            "--4k",
            "--edit",
            str(place.edit),
            "--out",
            str(place.exports / "reel-4k.mp4"),
        ]
    of = ["--project", str(place.root)]
    if kind == "creative":
        return [*ENGINE, "creative", "run", *of, "--icons", o["icons"]]
    if kind == "check":
        return [*ENGINE, "creative", "check", *of]
    if kind == "export":
        out = place.exports / f"reel-{o['size']}-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
        return [*ENGINE, "render", *of, f"--{o['size']}", "--out", str(out)]
    return [*ENGINE, kind, *of]


# ---------- the lock ----------


def _take() -> int:
    """The lock's descriptor, held; BusyError when a job holds it."""
    f = projects_dir() / ".lock"
    f.parent.mkdir(parents=True, exist_ok=True)
    while (fd := os_differences.take(f)) is None:
        if held := _held():
            raise BusyError(held)
        # no job: another server is looking whether it is free, which holds it too for a moment
        time.sleep(0.01)
    return fd


def _held() -> dict | None:
    """What the job that holds the lock wrote into it: project, name, kind, pid, started.

    None: the lock is free.
    """
    f = projects_dir() / ".lock"
    with guard:
        for _ in range(20):
            if not os_differences.held(f):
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
    """The job that runs on this computer (Running of C6), whichever server started it."""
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
    return (
        held
        if held
        and (held["project"], held["kind"], held["started"]) == (place.slug, s.kind, s.started)
        else None
    )


def tools_gone() -> bool:
    """Whether ffmpeg is not there any more.

    A virus scanner can take it away while the page is open. What Windows says then does not name
    it.
    """
    return not all(map(shutil.which, TOOLS))


def said(text: str) -> dict:
    """What a log tells (C5): the last step, how far it is (0 to 1), and what went wrong.

    And the last "now …" line, and whether it ended well.
    """
    step = progress = detail = error = last = None
    done = False
    lines = text.splitlines()  # \r ends one too: ffmpeg's own counter
    for line in lines:
        m = re.match(r"\d\d:\d\d:\d\d ([A-Z]+) +[\w.]+: (.*)", line)
        if not m:
            # ffmpeg's and OpenCV's own lines begin so. They are no reason: ffmpeg writes some when
            # the job is gone
            if line[:1] not in " [":
                # Windows ends no job for want of memory: numpy says it, or OpenCV
                last = None if re.search("MemoryError|Insufficient memory", line) else line.strip()
            continue
        # it was at work then. If nothing else comes, something outside ended it: a computer that
        # is out of memory
        last = None
        done = m[2] == "done"
        if m[1] == "ERROR":
            error = m[2]
        if s := re.fullmatch(r"step ([a-z-]+) (\d+)/(\d+)", m[2]):
            step, progress = {"name": s[1], "i": int(s[2]), "n": int(s[3])}, None
        elif c := re.fullmatch(r"(\w[\w ]*?) (\d+) of (\d+) (frames|seconds|MB)", m[2]):
            progress = round(min(1.0, int(c[2]) / int(c[3])), 4) if step and int(c[3]) else None
        elif d := re.fullmatch(r"now (.+)", m[2]):
            detail = d[1]
    error = TEXT["disk_full"] if FULL.search(text) else (error or last or TEXT["cut_off"])[:300]
    return {
        "step": step,
        "progress": progress,
        "detail": detail,
        "error": error,
        "done": done,
        "log": "\n".join(lines[-40:]),
    }


def _said(place: Place, kind: str) -> dict:
    # ponytail: the whole log each time, of 100 KB at most in practice; from its end when a job
    # ever says megabytes
    try:
        return said(_log(place, kind).read_text(errors="replace"))
    except FileNotFoundError:
        return said("")


def read(place: Place, kind: str) -> dict:
    """The job's last run (Job of C6), or idle."""
    # another server's job may have ended a moment ago, its state not written yet
    for patience in (0.3, 0):
        with guard:
            s = _load(place, kind)
            if s.state != "running" or (place.jobs, kind) in _mine or _alive(place, s):
                break
            if not patience:  # nobody saw its end, as its server was killed: its log tells
                f = _log(place, kind)
                at = iso(f.stat().st_mtime) if f.exists() else now()
                state = "done" if _said(place, kind)["done"] else s.ending or "interrupted"
                s = _end_state(place, s, state, at)
        time.sleep(patience)
    told = _said(place, kind) if s.state != "idle" else said("")
    return {k: told[k] for k in ("step", "progress", "detail", "log")} | s.model_dump(
        exclude={"ending"}
    )


def _end_state(place: Place, s: State, state: str, at: str) -> State:
    error = {
        "failed": lambda: TEXT["no_ffmpeg"] if tools_gone() else _said(place, s.kind)["error"],
        "interrupted": lambda: TEXT["interrupted"],
    }.get(state)
    s = s.model_copy(
        update={"state": state, "ended": at, "error": error and error(), "ending": None}
    )
    try:
        save(place.jobs / f"{s.kind}.json", s)
    except OSError as e:  # without an answer, the page would show the job running for ever
        log.error("%s", e)
        if s.error and FULL.search(str(e)):  # its log is on the same disk, and could not say it
            s = s.model_copy(update={"error": TEXT["disk_full"]})
        _unwritten[place.jobs, s.kind] = s
    return s


# ---------- a question to the engine ----------


def ask(*args: str, seconds: float, sent: str = "") -> str:
    """What a short command of the engine prints, which is JSON.

    It is no job: it runs beside one. subprocess.TimeoutExpired when it takes longer than
    `seconds`, and RequestError with the command's own words when it fails.
    """
    r = subprocess.run(
        [*ENGINE, *args],
        input=sent,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=seconds,
    )
    if r.returncode or not r.stdout:
        raise RequestError(500, "invalid", said(r.stderr)["error"])
    return r.stdout


# ---------- start and stop ----------


def start(place: Place, kind: str, options: dict) -> dict:
    """Starts it, and its state (Job).

    ValueError for options not in the lists, BusyError when a job runs. Only a check of the same
    reel makes room: it is for the preview alone, and the page has it made again.
    """
    cmd = command(kind, place, options)
    if kind != "check":
        _end(place, "check", "stopped")
    with guard:
        fd, proc = _take(), None
        s = State(kind=kind, state="running", started=now(), options=_with_defaults(kind, options))
        try:
            held = {
                "project": place.slug,
                "name": place.name,
                "kind": kind,
                "pid": None,
                "started": s.started,
            }
            _write(fd, held)
            place.jobs.mkdir(parents=True, exist_ok=True)
            with _log(place, kind).open("w") as out:
                # before it starts: whatever happens then, it is known that it ran
                save(place.jobs / f"{kind}.json", s)
                proc = os_differences.start(
                    cmd,
                    fd,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=subprocess.STDOUT,
                    env=os.environ | {"PYTHONUNBUFFERED": "1"},
                )
            t = threading.Thread(target=_watch, args=(proc, place, kind), daemon=True)
            _mine[place.jobs, kind] = place, t
            t.start()
            _write(fd, held | {"pid": proc.pid})
        except OSError as e:  # no room, no such command
            log.error("%s could not start: %s", kind, e)
            if proc:
                os_differences.end(proc.pid, hard=True)
            else:
                # it is our own Python that is gone, or forbidden: Windows does not say which
                # program it was. The rest in the system's words
                why = (
                    TEXT["not_readable"].format(name=e.filename or cmd[0])
                    if isinstance(e, (FileNotFoundError, PermissionError))
                    else TEXT["disk_full"]
                    if FULL.search(str(e))
                    else str(e)[:300]
                )
                save(
                    place.jobs / f"{kind}.json",
                    s.model_copy(update={"state": "failed", "ended": now(), "error": why}),
                )
        finally:
            os.close(fd)  # the job has its own copy: the lock is free when the job is gone
        log.info("%s started: %s", kind, " ".join(cmd))
    return read(place, kind)


def _watch(proc: subprocess.Popen, place: Place, kind: str) -> None:
    """Waits for the job's end and writes it down."""
    code = os_differences.wait(proc)
    with guard:
        # else the next run is written there already
        if _mine.get((place.jobs, kind), (None, None))[1] is threading.current_thread():
            try:
                s = _load(place, kind)
                _end_state(place, s, "done" if code == 0 else s.ending or "failed", now())
            finally:
                del _mine[place.jobs, kind]
    log.info("%s ended (%s)", kind, code)


def _end(place: Place, kind: str, why: str) -> None:
    with guard:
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
        with guard:
            # never a number whose lock is free: it may be another process by now
            if not _alive(place, s):
                break
            os_differences.end(held["pid"], hard)
        until = time.monotonic() + patience
        while time.monotonic() < until and _alive(place, s):
            time.sleep(0.05)
    if thread:
        thread.join(KILL_S)


def stop(place: Place, kind: str) -> dict:
    """Ends it with all that it started, and its state then.

    One that does not run stays as it is.
    """
    _end(place, kind, "stopped")
    return read(place, kind)


def close() -> None:
    """The server ends, and the job that it started with it."""
    for (_, kind), (place, _) in list(_mine.items()):
        _end(place, kind, "interrupted")
