"""Checks of the fetch of ffmpeg and ffprobe: the ones on PATH are used when they can do what the
app asks, a good archive is unpacked and tried, and of a bad one, a cut one or one that was stopped
nothing stays (stand-in programs, from a small server on this computer: nothing comes from the
internet).
"""

import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from server import install_ffmpeg
from shared import os_differences

HERE = sys.platform, platform.machine().lower()
FILES: dict[str, bytes] = {}  # what the server gives
BOTH = "ffmpeg", "ffprobe"
# a stand-in that can do all that the app asks
FIT = "echo ' V....D hevc                 HEVC (High Efficiency Video Coding)'; exit 0"


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a) -> None:
        pass

    def do_GET(self) -> None:
        body = FILES.get(self.path[1:])
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(
            (body or b"")[: 1000 if "cut" in self.path or "slow" in self.path else None]
        )
        if "slow" in self.path:
            self.wfile.flush()
            time.sleep(20)


def archive(*tools: str, says: str = FIT) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:xz") as t:
        for name in ("readme.txt", *tools):
            data = f"#!/bin/sh\n{says}\n{os.urandom(2000).hex()}\n".encode()
            info = tarfile.TarInfo(f"some-folder/{name}")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return out.getvalue()


def offer(name: str, body: bytes, checksum: str | None = None) -> None:
    FILES[name] = body
    install_ffmpeg.BUILDS[HERE] = name, 1, checksum or hashlib.sha256(body).hexdigest()


def refused(data: Path, *words: str) -> None:
    """The fetch ends with an error that has these words, and leaves nothing."""
    with pytest.raises(OSError) as e:
        install_ffmpeg.ready(data)
    assert all(w in str(e.value) for w in words), e.value
    assert not data.exists() or not list(data.iterdir()), f"it left {list(data.iterdir())}"


def program(at: Path, says: str = FIT) -> None:
    at.write_text(f"#!/bin/sh\n{says}\n")
    at.chmod(0o755)


@pytest.fixture
def folders(monkeypatch) -> Iterator[tuple[Path, Path, Path]]:
    """Where ours goes, where the computer has its own, and where it has its other programs.

    Its own are an ffmpeg that can do all, and no ffprobe: one of them is not enough.
    """
    if os_differences.WINDOWS:
        pytest.skip("its stand-ins are for macOS and Linux")
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Site) as site,
        tempfile.TemporaryDirectory() as d,
    ):
        threading.Thread(target=site.serve_forever, daemon=True).start()
        d = Path(d).resolve()
        (had := d / "had").mkdir()
        program(had / "ffmpeg")
        (system_path := d / "system").mkdir()  # not /usr/bin: on Linux it can have an ffmpeg
        for tool in ("curl", "cp", "mkdir"):
            (system_path / tool).symlink_to(shutil.which(tool))
        # what a test and ready() make of it is put back afterwards
        monkeypatch.setenv("PATH", f"{had}:{system_path}")
        monkeypatch.setattr(install_ffmpeg, "BUILDS", dict(install_ffmpeg.BUILDS))
        assert "=https" in install_ffmpeg.CURL
        monkeypatch.setattr(
            install_ffmpeg,
            "CURL",
            [{"=https": "=http", "3": "0"}.get(a, a) for a in install_ffmpeg.CURL],
        )
        monkeypatch.setattr(install_ffmpeg, "FROM", f"http://127.0.0.1:{site.server_port}/")
        yield d / "da ta é", had, system_path
        site.shutdown()


def test_own(folders) -> None:
    """The computer's own are used when both can do what the app asks. Else ours are fetched."""
    data, had, system_path = folders
    program(had / "ffprobe")
    install_ffmpeg.ready(data)
    assert not data.exists() and os.environ["PATH"].startswith(f"{had}:"), (
        "both are there: used as they are"
    )
    lacks = (
        f"case $* in *{what}*) exit 8 ;; esac; {FIT}"
        for what in ("libx264", "aac", "latency=1", "framelog=quiet")
    )
    # it is broken, without HEVC, or without one of these
    for says in ("exit 134", "exit 0", *lacks):
        program(had / "ffmpeg", says)
        # ours is fetched, and the next time it is used without the network
        for body in (archive(*BOTH), b""):
            offer("ours.tar.xz", body)
            os.environ["PATH"] = f"{had}:{system_path}"
            install_ffmpeg.ready(data)
            assert shutil.which("ffmpeg") == str(data / "ffmpeg/ffmpeg"), says
        shutil.rmtree(data)


def test_refused(folders, monkeypatch) -> None:
    """The user reads why there is no ffmpeg, and nothing stays of what was fetched."""
    data, *_ = folders
    offer("good.tar.xz", archive(*BOTH), "0" * 64)
    refused(data, "not the file it has to be", "nothing of it ran")
    offer("one.tar.xz", archive("ffmpeg"))
    refused(data, "no ffprobe")
    offer("broken.tar.xz", archive(*BOTH, says="exit 3"))
    refused(data, "ffmpeg", "does not start")
    offer("cut.tar.xz", archive(*BOTH))
    refused(data, "could not be fetched", "online")
    install_ffmpeg.BUILDS[HERE] = "not-there.tar.xz", 1, "0" * 64
    refused(data, "could not be fetched")
    had_builds = dict(install_ffmpeg.BUILDS)
    install_ffmpeg.BUILDS.clear()
    refused(data, "no ffmpeg to fetch", HERE[1])
    install_ffmpeg.BUILDS |= had_builds
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=9 * 10**8))
    refused(data, "too little room", "1 GB")


def test_stopped(folders) -> None:
    """A fetch that ends halfway leaves nothing."""
    data, *_ = folders
    # nothing comes any more, and the connection stays: it gives up (here soon, and not after a
    # minute)
    offer("slow.tar.xz", archive(*BOTH))
    patient = install_ffmpeg.CURL
    install_ffmpeg.CURL = [
        *("1" if a == "60" else a for a in install_ffmpeg.CURL),
        "--speed-limit",
        "999999",
    ]
    began = time.monotonic()
    refused(data, "could not be fetched")
    assert time.monotonic() - began < 20, "it waited until the server ended it"
    install_ffmpeg.CURL = patient
    # a stop halfway, as Claude ends a background command: of the editor itself, which has to
    # hear it before its page is open. A second one, which comes while it cleans up, does not
    # cut that short
    code = (
        "import os, shutil, signal, sys; from server import __main__, install_ffmpeg; clean = "
        "shutil.rmtree; shutil.rmtree = lambda *a, **how: (os.kill(os.getpid(), "
        "signal.SIGTERM), clean(*a, **how)); "
        f"install_ffmpeg.CURL, install_ffmpeg.FROM, install_ffmpeg.BUILDS[{HERE!r}] = "
        f"{install_ffmpeg.CURL!r}, {install_ffmpeg.FROM!r}, {install_ffmpeg.BUILDS[HERE]!r}; "
        "sys.exit(__main__.main(['--port', '0', '--no-browser']))"
    )
    env = os.environ | {"REEL_DATA": str(data), "REEL_HOME": str(data.with_name("home"))}
    p = subprocess.Popen([sys.executable, "-c", code], env=env, stderr=subprocess.DEVNULL)
    until = time.monotonic() + 20
    while (
        not (parts := list(data.glob(".making-*/slow*")) if data.exists() else [])
        and time.monotonic() < until
    ):
        time.sleep(0.05)
    p.terminate()
    assert parts, "it never began"
    assert p.wait(20) == 143 and not list(data.iterdir()), (p.returncode, list(data.iterdir()))


def test_fetched(folders) -> None:
    """Both are there in the end, also when another start was quicker, or one of them got lost."""
    data, had, system_path = folders
    # a second start of the editor, at the same time, was quicker: what it put there stays
    # one text for both, which differ in the archive
    other = "; ".join(f"cp \"$0\" '{data}/ffmpeg/{name}'" for name in BOTH)
    offer("late.tar.xz", archive(*BOTH, says=f"mkdir -p '{data}/ffmpeg'; {other}; {FIT}"))
    install_ffmpeg.ready(data)
    assert (
        sorted(f.name for f in data.rglob("*")) == ["ffmpeg", *BOTH]
        and len({(data / "ffmpeg" / tool).read_text() for tool in BOTH}) == 1
    )
    shutil.rmtree(data / "ffmpeg")
    os.environ["PATH"] = f"{had}:{system_path}"

    offer("good.tar.xz", archive(*BOTH))
    install_ffmpeg.ready(data)
    assert sorted(f.name for f in (data / "ffmpeg").iterdir()) == [*BOTH] and [
        f.name for f in data.iterdir()
    ] == ["ffmpeg"], "those two only"
    assert (
        os.environ["PATH"].startswith(f"{data / 'ffmpeg'}{os.pathsep}")
        and subprocess.run(["ffprobe"], capture_output=True).returncode == 0
    )
    # a virus scanner took it, or a loss of power left it empty. The folder is there
    for spoil in (Path.unlink, lambda f: f.write_text("")):
        spoil(data / "ffmpeg/ffprobe")
        install_ffmpeg.ready(data)
        assert all((data / "ffmpeg" / tool).stat().st_size for tool in BOTH) and [
            f.name for f in data.iterdir()
        ] == ["ffmpeg"], "both again"
    os.environ["PATH"], FILES["good.tar.xz"] = str(system_path), b""
    install_ffmpeg.ready(data)
    assert subprocess.run(["ffmpeg"], capture_output=True).returncode == 0, "fetched once"


def test_edition_n() -> None:
    """Windows without the media parts: the user reads how to add them, and nothing is fetched.

    With them it goes on, also when the PATH lacks their folder.
    """
    with (
        tempfile.TemporaryDirectory() as d,
        mock.patch.dict(os.environ, SYSTEMROOT=d),
        mock.patch.object(os_differences, "WINDOWS", True),
        mock.patch.object(install_ffmpeg, "_fit", lambda *_: True),
    ):
        refused(
            Path(d) / "data",
            'edition "N"',
            '"Optional features"',
            '"View features"',
            '"Media Feature Pack"',
            "Restart",
        )
        (Path(d) / "System32").mkdir()
        (Path(d) / "System32/mfplat.dll").touch()
        install_ffmpeg.ready(Path(d) / "data")


def test_zip() -> None:
    """Windows' archives."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        with zipfile.ZipFile(d / "a.zip", "w") as z:
            for name in ("ffmpeg.exe", "some-folder/ffprobe.exe", "some-folder/readme.txt"):
                z.writestr(name, name)
        (d / "to").mkdir()
        install_ffmpeg._unpack(d / "a.zip", d / "to")
        assert {f.name: f.read_text() for f in (d / "to").iterdir()} == {
            "ffmpeg.exe": "ffmpeg.exe",
            "ffprobe.exe": "some-folder/ffprobe.exe",
        }
