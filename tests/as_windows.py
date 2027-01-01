"""Runs a test as if this computer had Windows: without the modules, functions and programs that
only macOS and Linux have, and with stand-ins for the few of Windows' own that os_differences.py
calls. It finds what was forgotten. It is not Windows: that is what CI runs on.

    uv run python tests/as_windows.py tests/server/test_jobs.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MODULES = ("fcntl", "grp", "pwd", "resource", "termios")
# not getuid and geteuid: pytest and its plugins ask for them, and nothing of ours does
FUNCTIONS = (
    "chown",
    "fork",
    "getpgid",
    "getpgrp",
    "getgid",
    "killpg",
    "pread",
    "pwrite",
    "setsid",
    "uname",
    "waitid",
)
PROGRAMS = ("cp", "open", "osascript", "ps", "sh", "sleep", "xattr", "swiftc")
TASKKILL = """import os, subprocess, sys
rows = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines()
pairs, found = [tuple(map(int, r.split())) for r in rows], [int(sys.argv[1])]
for parent in found:
    found += [child for child, of in pairs if of == parent]
for pid in found:
    try:
        os.kill(pid, 9)
    except ProcessLookupError:
        pass"""  # noqa: E501


def pretend() -> None:
    """Changes this Python. Every Python that it starts does the same (sitecustomize, below)."""
    import ctypes
    import fcntl
    import importlib
    import signal
    import types

    start = subprocess.Popen.__init__

    def error(kind: type[OSError], errno: int, number: int, words: str) -> OSError:
        """As Windows' own CreateFile and CreateProcess give it: with their number and their words,
        and without the name of the file.
        """
        e = kind(f"[WinError {number}] {words}")
        e.errno, e.winerror = errno, number
        return e

    def create_file(
        name: str,
        access: int,
        share: int,
        security: int,
        disposition: int,
        flags: int,
        template: int,
    ) -> int:
        """A file opened to write, or to look, that lets others only read (share 1): two that
        write, or one that does and one that looks, do not go together. That is a PermissionError,
        as is a file that we may not write: only Windows' own number tells them apart.
        """
        assert share == 1 and (security, flags, template) == (0, 0, 0)
        writes = bool(access & winapi.GENERIC_WRITE)
        try:
            fd = os.open(
                name,
                (os.O_RDWR if writes else os.O_RDONLY) | (os.O_CREAT if disposition == 4 else 0),
                0o644,
            )
        except PermissionError:
            raise error(PermissionError, 13, 5, "Access is denied") from None
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if writes else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise error(
                PermissionError,
                13,
                32,
                "The process cannot access the file because it is being used by another process",
            ) from None
        return fd

    def begin(self, args, *more, startupinfo=None, creationflags=0, **how):
        first = str(args if isinstance(args, str) else args[0])
        missing = error(FileNotFoundError, 2, 2, "The system cannot find the file specified")
        assert not how.keys() & {"pass_fds", "start_new_session", "preexec_fn", "process_group"}, (
            "only for macOS and Linux"
        )
        if first in PROGRAMS:
            raise missing
        if first == "taskkill":  # /PID n /T /F
            args = [sys.executable, "-S", "-c", TASKKILL, args[args.index("/PID") + 1]]
        elif Path(first).is_file() and Path(first).read_bytes()[:2] == b"#!":
            raise error(OSError, 8, 193, "%1 is not a valid Win32 application")
        handles = (startupinfo.lpAttributeList or {}).get("handle_list", ()) if startupinfo else ()
        try:
            start(
                self, args, *more, pass_fds=handles, start_new_session=bool(creationflags), **how
            )
        except FileNotFoundError as e:  # the program, or the folder to start it in
            raise (missing if str(e.filename) == first else e) from None

    which = shutil.which
    shutil.which = lambda name, *more, **how: (
        None if name in PROGRAMS else which(name, *more, **how)
    )

    def no_link(*_, **__):
        raise OSError(1314, "A required privilege is not held by the client")

    # short names: here simply the path
    ctypes.windll = types.SimpleNamespace(
        kernel32=types.SimpleNamespace(
            GetShortPathNameW=lambda path, buffer, size: (
                setattr(buffer, "value", path) or len(path)
            )
        )
    )
    winapi = types.SimpleNamespace(
        GENERIC_READ=0x80000000,
        GENERIC_WRITE=0x40000000,
        OPEN_EXISTING=3,
        CreateFile=create_file,
        CloseHandle=os.close,
    )
    crt = types.SimpleNamespace(
        open_osfhandle=lambda handle, flags: handle, get_osfhandle=lambda fd: fd
    )
    os.O_BINARY, os.set_handle_inheritable, os.symlink = 0, os.set_inheritable, no_link
    subprocess.STARTUPINFO = type("STARTUPINFO", (), {"lpAttributeList": None})
    subprocess.CREATE_NO_WINDOW = 0x08000000
    from shared import os_differences

    sys.modules |= {"_winapi": winapi, "msvcrt": crt} | dict.fromkeys(MODULES)
    platform, sys.platform = sys.platform, "win32"
    importlib.reload(os_differences)  # it asks which system this is only once: now
    sys.platform = platform
    subprocess.Popen.__init__ = begin
    subprocess.Popen.kill = subprocess.Popen.terminate = lambda self: (
        self.poll() is None and os.kill(self.pid, 9)
    )
    for name in FUNCTIONS:
        delattr(os, name)
    del signal.SIGKILL


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "sitecustomize.py").write_text(
            f"import runpy; runpy.run_path({__file__!r})['pretend']()\n"
        )
        paths = [d, *filter(None, [os.environ.get("PYTHONPATH")])]
        sys.exit(
            subprocess.run(
                [sys.executable, "-m", "pytest", *sys.argv[1:]],
                env=os.environ | {"PYTHONPATH": os.pathsep.join(paths)},
            ).returncode
        )
