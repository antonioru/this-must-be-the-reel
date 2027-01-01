"""ffmpeg and ffprobe, which read and write the videos.

The ones on this computer; when it has none that can do what the app asks, a build that is fetched
once into the data folder (REEL_DATA, from start.sh) and is then the first on PATH, here and in all
that the editor starts.
"""

from __future__ import annotations

import hashlib
import logging
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path, PurePosixPath
from typing import IO

from shared import os_differences, put

log = logging.getLogger(__name__)

TOOLS = ("ffmpeg", "ffprobe")
# GPL: see NOTICE.md
FROM = "https://github.com/jellyfin/jellyfin-ffmpeg/releases/download/v8.1.3-2/jellyfin-ffmpeg_8.1.3-2_portable_"
# of a system and its processor: the file, its size in MB, its sha256 as GitHub states it
BUILDS = {
    ("darwin", "arm64"): (
        "macarm64-gpl.tar.xz",
        33,
        "d898cc819e7c4e9219d6410ddbdaada0838f14bec6ff89e283639915394cb43f",
    ),
    ("darwin", "x86_64"): (
        "mac64-gpl.tar.xz",
        38,
        "d394180f1155f84857544a48a99869f5741ccc50c5a1f73d2797429a2b326448",
    ),
    ("win32", "amd64"): (
        "win64-clang-gpl.zip",
        69,
        "b65dd5011a80b5abec08bd559489cf188217238c8e38b5bf553504c974f5694d",
    ),
    ("win32", "arm64"): (
        "winarm64-clang-gpl.zip",
        56,
        "e1e0373cb989440590ce2d124f40988e3165ed338971ae14a97476cd61284785",
    ),
    ("linux", "x86_64"): (
        "linux64-gpl.tar.xz",
        61,
        "1df84d04c4322902dba81c290508cdf3d89524d210b9fe03154bea6c4e3bfbb6",
    ),
    ("linux", "aarch64"): (
        "linuxarm64-gpl.tar.xz",
        54,
        "6522585818059cc886363fb1dee86ac9b8579fec3b914337fb92974ef9eb9884",
    ),
}
# curl, not urllib: it knows the system's certificates. After a minute without a connection or a
# byte it gives up. Tests change it (no https)
CURL = [
    "curl",
    "-fsSL",
    "--proto",
    "=https",
    "--retry",
    "3",
    "--connect-timeout",
    "60",
    "--speed-time",
    "60",
]
# what the app asks of them, on almost nothing (0.1 s). A computer's own can be broken by an
# update, too old, or without x264, as Fedora's
ASK = (
    ("ffprobe", "-version"),
    (
        "ffmpeg",
        "-f",
        "lavfi",
        "-i",
        "color=s=64x64:d=0.1",
        "-f",
        "lavfi",
        "-i",
        "sine=d=0.1",
        "-af",
        "alimiter=latency=1,ebur128=framelog=quiet",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-f",
        "null",
        "-",
    ),
    ("ffmpeg", "-decoders"),
)  # the last: HEVC, as an iPhone records it, has to be in the list


def ready(data: Path) -> None:
    """Both tools are on PATH after this, and can do what the app asks.

    OSError, in words for the user, when they cannot be, or on a Windows "N".
    """
    # without it, the first video would end in an ImportError of OpenCV. Not ctypes' find_library:
    # it knows only the PATH, which can lack System32
    if (
        os_differences.WINDOWS
        and not Path(
            os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "mfplat.dll"
        ).exists()
    ):
        raise OSError(
            'this Windows is an edition "N": it comes without the media parts of Microsoft, and '
            'the editor needs them. In the Settings of Windows, search for "Optional features", '
            'then click "View features" and add the "Media Feature Pack". Restart the '
            "computer after that, also when Windows does not ask for it, then start the editor "
            "again"
        )
    if _fit():
        return
    # ponytail: a later pin is not fetched over this one: put its version into the folder's name
    # then
    home = data / "ffmpeg"
    if not _fit(home):
        _fetch(home)
    os.environ["PATH"] = f"{home}{os.pathsep}{os.environ.get('PATH', '')}"


def _fit(folder: Path | None = None) -> bool:
    """Whether the tools are there, in this folder or else on PATH.

    And can do what the app asks of them.
    """
    with suppress(OSError, subprocess.SubprocessError):
        for tool, *asked in ASK:
            if not (program := shutil.which(tool, path=folder)):
                return False
            # it can take minutes: a virus scanner reads a new program first, and the computer can
            # be busy
            said = subprocess.run(
                [program, *asked],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=True,
                timeout=300,
            )
        return b" hevc " in said.stdout
    return False


def _fetch(home: Path) -> None:
    """The pinned build into `home`, checked and tried before it goes there."""
    machine = sys.platform, platform.machine().lower()
    if machine not in BUILDS:
        raise OSError(
            f"there is no ffmpeg to fetch for this kind of computer ({' '.join(machine)}): "
            "install ffmpeg on it, then start the editor again"
        )
    file, size, checksum = BUILDS[machine]
    home.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(home.parent).free < 10**9:
        raise OSError(
            "there is too little room on the disk of this computer: the editor needs 1 GB. Make "
            "room, then start the editor again"
        )
    log.info(
        "fetching the tool that reads and writes videos (ffmpeg, %d MB). This happens once", size
    )
    with os_differences.making(home.parent) as d:
        archive, new = Path(d) / file, Path(d) / "ffmpeg"
        r = subprocess.run(
            [*CURL, *os_differences.curl_options(), "-o", str(archive), FROM + file],
            stdin=subprocess.DEVNULL,
            capture_output=True,
        )
        if r.returncode:
            log.debug("curl: %s", r.stderr.decode(errors="replace").strip())
            raise OSError(
                "the tool that reads videos (ffmpeg) could not be fetched. Is this computer "
                "online? Then start the editor again"
            )
        with archive.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != checksum:
                raise OSError(
                    "what arrived as ffmpeg is not the file it has to be, so it was deleted and "
                    "nothing of it ran. Start the editor again later"
                )
        new.mkdir()
        _unpack(archive, new)
        if not _fit(new):
            raise OSError(
                "the ffmpeg that was fetched does not start on this computer: install ffmpeg on "
                "it, then start the editor again"
            )
        # it is, when a second start of the editor, at the same time, was quicker: what that one
        # has put there is the same
        if not _fit(home):
            # file by file: what is left of an old folder can be there, and the other start can be
            # at this very point too
            home.mkdir(exist_ok=True)
            for program in sorted(new.iterdir()):
                put(program, home / program.name)


def _unpack(archive: Path, to: Path) -> None:
    """The two programs, wherever they are in the archive, and nothing else of it."""
    take: Callable[[str], IO[bytes] | None]
    with zipfile.ZipFile(archive) if archive.suffix == ".zip" else tarfile.open(archive) as a:
        if isinstance(a, zipfile.ZipFile):
            names, take, end = a.namelist(), a.open, ".exe"
        else:
            names, take, end = [m.name for m in a if m.isfile()], a.extractfile, ""
        inside = {PurePosixPath(n).name: n for n in names}
        for tool in TOOLS:
            program = take(inside[tool + end]) if tool + end in inside else None
            if not program:
                raise OSError(f"there is no {tool} in the file that was fetched")
            with program, (to / (tool + end)).open("wb") as f:
                shutil.copyfileobj(program, f)
            (to / (tool + end)).chmod(0o755)
