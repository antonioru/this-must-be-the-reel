"""Checks of shared.os_differences: a program ends with all that it started, one program at a time
holds the lock, and what a program that was ended has left goes. Run it as if on Windows too:
as_windows.py.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from shared import os_differences

KID = """import time
for _ in range(1200):  # a minute, unless it is ended
    open({!r}, "a").write(".")
    time.sleep(0.05)"""
CHILD = """import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", sys.argv[1]], **({"start_new_session": True} if sys.argv[2] else {}))
time.sleep(60)"""  # noqa: E501


def until(true, seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.02)


def test_end() -> None:
    """The end reaches a program's own programs, and `stop` also those that have a group of their
    own.
    """
    with tempfile.TemporaryDirectory() as d:
        for i, (how, apart) in enumerate(
            (
                (lambda p: os_differences.end(p.pid, hard=False), ""),
                (lambda p: os_differences.end(p.pid, hard=True), ""),
                (os_differences.stop, ""),
                (os_differences.stop, "" if os_differences.WINDOWS else "a group of its own"),
            )
        ):
            f = Path(d) / str(i)
            p = os_differences.start(
                [sys.executable, "-c", CHILD, KID.format(str(f)), apart], stdin=subprocess.DEVNULL
            )
            until(f.exists)
            how(p)
            assert os_differences.wait(p) != 0
            time.sleep(0.3)
            was = f.stat().st_size
            time.sleep(0.3)
            assert f.stat().st_size == was, f"way {i}: its own program lives on"
            os_differences.end(p.pid, hard=True)  # gone already: no error


def test_lock() -> None:
    """The lock is held as long as somebody has it: we, or a program that got it from us.

    One that we may not write is an error, not held.
    """
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / ".lock"
        assert not os_differences.held(f), "no file is no lock"
        ours = os_differences.take(f)
        assert ours is not None and os_differences.take(f) is None and os_differences.held(f)
        p = os_differences.start(
            [sys.executable, "-c", "input()"], lock=ours, stdin=subprocess.PIPE
        )
        os.close(ours)
        assert os_differences.held(f) and os_differences.take(f) is None, "the program has it"
        p.communicate(b"\n")
        assert not os_differences.held(f)
        os.close(os_differences.take(f))
        f.chmod(0o400)
        try:
            got = os_differences.take(f)
        except PermissionError:
            got = "an error"
        finally:
            f.chmod(0o600)  # Windows deletes no file that we may not write
        assert got == "an error", (
            f"{got}: who asks until the lock is free would ask without an end"
        )


def test_making() -> None:
    """The folder goes by itself.

    One where another is at work stays, for hours too. So does an empty new one: somebody begins in
    this moment.
    """
    with tempfile.TemporaryDirectory() as d:
        for name, made in ((".making-new", time.time()), (".making-old", 0), ("a-reel", 0)):
            (Path(d) / name).mkdir()
            os.utime(Path(d) / name, (made, made))
        with os_differences.making(Path(d)) as at:
            (Path(at) / "part").touch()
            assert Path(at).parent == Path(d) and Path(at).name.startswith(".making-")
            os.utime(at, (0, 0))
            with os_differences.making(Path(d)):
                assert (Path(at) / "part").exists()
        assert {f.name for f in Path(d).iterdir()} == {"a-reel", ".making-new"}
        with os_differences.making(Path(d), "a-") as at:  # by another name
            assert (
                Path(at).name.startswith("a-")
                and os_differences.held(Path(at) / "in-use")
                and not (Path(d) / "a-reel").exists()
            )


def test_plain() -> None:
    """A file opens by its plain path.

    On Windows, that has no accent when it is the folder we are in, or one above it, that has one.
    """
    with tempfile.TemporaryDirectory() as d:
        # Windows names it in short (RUNNER~1), and macOS by a link
        d, was = Path(d).resolve(), Path.cwd()
        for name in ("font.ttf", "José.ttf", "José/font.ttf"):
            f = d / name
            f.parent.mkdir(exist_ok=True)
            f.write_text("x")
            assert Path(os_differences.plain(f)).read_text() == "x"
        (d / "José/app").mkdir()
        try:
            for here, way in (("José", "font.ttf"), ("José/app", "../font.ttf")):
                os.chdir(d / here)
                assert Path(os_differences.plain(f)) == (
                    Path(way) if os_differences.WINDOWS else f
                ), os_differences.plain(f)
        finally:
            os.chdir(was)  # Windows deletes no folder that a program is in


def test_curl_options() -> None:
    """On Windows, curl goes on when nobody answers whether a certificate was called back.

    An old one does not know that option, and does not get it.
    """
    assert os_differences.curl_options() == (
        ["--ssl-revoke-best-effort"] if os_differences.WINDOWS else []
    )
    if sys.platform == "win32":  # where no script can take the place of curl
        return
    was = os.environ["PATH"]
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "curl").write_text("#!/bin/sh\nexit 2\n")
        (Path(d) / "curl").chmod(0o755)
        try:
            os.environ["PATH"] = d
            os_differences.curl_options.cache_clear()
            assert os_differences.curl_options() == []
        finally:
            os.environ["PATH"] = was
            os_differences.curl_options.cache_clear()


UPLOAD = """import sys, time
from pathlib import Path
from shared import os_differences
with os_differences.making(Path(sys.argv[1])) as at:
    (Path(at) / "video").touch()
    time.sleep(60)"""


def test_left() -> None:
    """The folder of another program stays while that is at work.

    When it was ended hard, the next one that begins takes it away, at once.
    """
    with tempfile.TemporaryDirectory() as d:
        p = os_differences.start([sys.executable, "-c", UPLOAD, d], stdin=subprocess.DEVNULL)
        until(lambda: list(Path(d).glob(".making-*/video")))
        (left,) = Path(d).iterdir()

        def goes() -> bool:
            with os_differences.making(Path(d)):
                return not (left / "video").exists()

        assert not goes(), "it was at work"
        os_differences.end(p.pid, hard=True)
        os_differences.wait(p)
        assert (left / "video").exists()
        # on Windows the program's own programs, or a virus scanner, can have it for a moment more
        until(goes)
