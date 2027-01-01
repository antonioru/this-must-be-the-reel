"""What differs between macOS, Windows and Linux.

A program in a group of its own, its end, and the lock that it holds. The server and the engine
both ask here: no other module asks which system it runs on to start, stop or lock something.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from functools import cache
from pathlib import Path
from typing import Any

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"

if WINDOWS:
    import _winapi
    import msvcrt
else:
    import fcntl


@cache
def curl_options() -> list[str]:
    """For curl's command.

    Windows' own asks whether a certificate was called back, and refuses when nobody answers, as
    behind the filter of a company's network. With this it goes on then; one that is known as
    called back is refused still. Before 7.70, curl does not know that option.
    """
    best = ["--ssl-revoke-best-effort"]
    return (
        best
        if WINDOWS
        and not subprocess.run(
            ["curl", *best, "--version"], stdin=subprocess.DEVNULL, capture_output=True
        ).returncode
        else []
    )


def start(cmd: list[str], lock: int | None = None, **how: Any) -> subprocess.Popen:
    """Start a program in a group of its own.

    Ctrl+C in the terminal does not reach it, and `end` ends all that it started too. lock: a
    descriptor that `take` gave. The program holds the lock as long as it lives, also when we are
    gone.
    """
    if WINDOWS:
        startup = subprocess.STARTUPINFO()
        if lock is not None:
            handle = msvcrt.get_osfhandle(lock)
            os.set_handle_inheritable(handle, True)
            startup.lpAttributeList = {"handle_list": [handle]}
        return subprocess.Popen(
            cmd, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW, **how
        )
    return subprocess.Popen(
        cmd, start_new_session=True, pass_fds=() if lock is None else (lock,), **how
    )


def end(pid: int, hard: bool) -> None:
    """Ends a program that `start` started, with all that it started.

    hard: without asking it first.
    """
    if WINDOWS:  # it has no way to ask a program without a window
        # ponytail: by the parents' numbers: what a program that is gone has left running is not
        # found. A job object if that ever shows
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
        )
        return
    # gone, or (macOS) only its dead leader is left
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL if hard else signal.SIGTERM)


def wait(proc: subprocess.Popen) -> int:
    """Wait until a program that `start` started has ended, and give its exit code.

    Ends what it left running (an ffmpeg, after a crash).
    """
    # (macOS: from Python 3.13) dead, but its number not free yet for another process:
    if hasattr(os, "waitid") and proc.returncode is None:
        os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT)
        end(proc.pid, hard=True)
    return proc.wait()


def stop(proc: subprocess.Popen, seconds: float = 5) -> None:
    """End a program that `start` started, and all that it started.

    It is asked first, and `seconds` later not asked.
    """
    # they may be in groups of their own, which `end` does not reach
    others = _family(proc.pid) if proc.poll() is None else []
    end(proc.pid, hard=False)
    with suppress(subprocess.TimeoutExpired):
        proc.wait(seconds)
    end(proc.pid, hard=True)
    for pid in others:
        with suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)
    with suppress(subprocess.TimeoutExpired):
        proc.wait(seconds)


def _family(pid: int) -> list[int]:
    """The programs that this one started, and those that they did.

    On Windows none: there `end` reaches them all.
    """
    if WINDOWS:
        return []
    rows = subprocess.run(
        ["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True
    ).stdout.splitlines()
    pairs, found = [tuple(map(int, r.split())) for r in rows], [pid]
    for parent in found:
        found += [child for child, of in pairs if of == parent and child not in found]
    return found[1:]


IN_USE = "in-use"  # the file by which whoever makes something in a folder holds it


@contextmanager
def making(beside: Path, name: str = ".making-") -> Iterator[str]:
    """A folder to make something in, on the disk where it goes.

    It goes away by itself. What a program has left that was ended hard goes now. name: what the
    names of such folders begin with.
    """
    for left in beside.glob(f"{name}*"):  # one where somebody is at work holds its `in-use`
        # on Windows, somebody can have a file in it open: it goes the next time
        with suppress(OSError):
            # who begins has the folder, then the lock, then a file in it: for a minute, an empty
            # one is not even looked at (macOS can add `._in-use`)
            if (
                any(not f.endswith(IN_USE) for f in os.listdir(left))
                or time.time() - left.stat().st_mtime > 60
            ) and not held(left / IN_USE):
                shutil.rmtree(left)
    # what cannot be deleted now (on Windows a virus scanner still looks at it) goes the next time:
    # what was made is good
    with tempfile.TemporaryDirectory(prefix=name, dir=beside, ignore_cleanup_errors=True) as d:
        lock = take(Path(d) / IN_USE)
        assert lock is not None  # the folder is new: nobody else has it
        with open(lock, "rb"):
            yield d


def plain(path: Path | str) -> str:
    r"""A font's path for OpenCV, without accents where there is a way.

    On Windows, OpenCV opens no font whose path has an accent (C:\Users\José), says nothing, and
    takes a font of its own. So this gives the way there from the folder we are in, which mostly
    has the accent behind it already, or else the short names of its folders, which have none.
    """
    if not WINDOWS or str(path).isascii():
        return str(path)
    with suppress(ValueError):  # it is on another disk
        if (near := os.path.relpath(path)).isascii():
            return near
    import ctypes

    short = ctypes.create_unicode_buffer(32768)
    # ponytail: a disk can be set to keep no short names, and the path stays as it is then. The
    # launcher starts us in the app's own folder, where its font is, so the way above is there
    return (
        short.value
        if ctypes.windll.kernel32.GetShortPathNameW(str(path), short, len(short))
        else str(path)
    )


# ---------- the lock ----------
#
# A file that one program at a time holds, until it lets go or ends. On Windows it is held by being
# open: nobody else may open it to write.


def take(file: Path) -> int | None:
    """The lock's descriptor, held; None when another program holds it.

    None also when one only looks (`held`) in this moment.
    """
    if WINDOWS:
        try:
            # others may read; made if need be
            handle = _winapi.CreateFile(
                str(file), _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 1, 0, 4, 0, 0
            )
        except PermissionError as e:
            # 32: another program has it open. Any other: Windows does not let us write here
            if e.winerror != 32:
                raise
            return None
        return msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
    fd = os.open(file, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def held(file: Path) -> bool:
    """Whether a program holds the lock."""
    try:
        if WINDOWS:
            try:
                _winapi.CloseHandle(
                    _winapi.CreateFile(
                        str(file), _winapi.GENERIC_READ, 1, 0, _winapi.OPEN_EXISTING, 0, 0
                    )
                )
            except PermissionError:
                return True
        else:
            with file.open("rb") as f:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)  # closing it lets go again
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False
