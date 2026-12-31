"""An ordinary copy of a recording that is not ordinary.

A phone's is not: turned on its side, HDR, HEVC, an uneven frame rate.

The rest of the pipeline counts frames and takes colours as they are in the file, and the page
plays the file. So the first step of an analysis makes a copy that is upright, 8 bit BT.709, of a
steady frame rate and in H.264, and all that follows works on the copy (pipeline.StageRunner.look).
Most recordings of a camera or a screen are ordinary: they are used as they are.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np
from reel_ir import put

from . import media
from .progress import counter

log = logging.getLogger(__name__)

RATES = [
    Fraction(24000, 1001),
    Fraction(24),
    Fraction(25),
    Fraction(30000, 1001),
    Fraction(30),
    Fraction(50),
    Fraction(60000, 1001),
    Fraction(60),
]
HDR = ("arib-std-b67", "smpte2084")  # HLG (iPhone, Pixel, most cameras) and PQ (HDR10, Samsung)
# bytes a pixel and second of the copy: measured 0.36 to 0.97 for clips like a phone's, 1080p and
# 4K, 30 and 60 frames
ROOM = 1.0


def _rate(text: str | None) -> Fraction | None:
    return None if not text or text.endswith("/0") else Fraction(text)


def needs_copy(v: dict) -> list[str]:
    """What is not ordinary about a video stream, as media.streams has it. Most often nothing."""
    told, real = _rate(v.get("r_frame_rate")), _rate(v.get("avg_frame_rate"))
    return [
        what
        for what, so in (
            ("turned", media.turned(v)),
            ("hdr", v.get("color_transfer") in HDR),
            (
                "format",
                v["codec_name"] != "h264" or v.get("pix_fmt") not in ("yuv420p", "yuvj420p"),
            ),
            ("rate", told and real and abs(told / real - 1) > 0.001),
        )
        if so
    ]


def table(transfer: str, n: int = 33) -> str:
    """HDR (HLG or PQ, BT.2020) to an ordinary picture (BT.709), as a table for ffmpeg's lut3d.

    Every ffmpeg has that filter (zscale not). HDR's white paper is 203 nits (BT.2408): it comes
    out at 86 %. Everything below 127 nits keeps its light, what is brighter is squeezed into the
    rest.
    """
    b, g, r = np.meshgrid(*[np.linspace(0, 1, n)] * 3, indexing="ij")
    e = np.stack([r, g, b], -1).reshape(-1, 3)
    if transfer == "smpte2084":
        p = e ** (1 / 78.84375)
        nits = 10000 * (np.maximum(p - 0.8359375, 0) / (18.8515625 - 18.6875 * p)) ** (
            1 / 0.1593017578125
        )
    else:
        light = np.where(
            e <= 0.5, e * e / 3, (np.exp((e - 0.55991073) / 0.17883277) + 0.28466892) / 12
        )
        nits = 1000 * light * (light @ [0.2627, 0.6780, 0.0593])[:, None] ** 0.2
    x = (
        nits.clip(0, 1000)
        * 0.8
        / 203
        @ np.array(
            [[1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187]]
        ).T
    )
    x = np.clip(x, 0, None)
    # Moebius: straight up to j, then bent so that `top` comes out as 1
    j, top = 0.5, 0.8 * 1000 / 203
    a, c = -j * j * (top - 1) / (j * j - 2 * j + top), (j * j - 2 * j * top + top) / (top - 1)
    y = np.where(x <= j, x, (c * c + 2 * c * j + j * j) / (c - a) * (x + a) / (x + c)).clip(
        0, 1
    ) ** (1 / 2.4)
    return f"LUT_3D_SIZE {n}\n" + "\n".join(" ".join(f"{c:.5f}" for c in v) for v in y)


def make(video: Path, to: Path) -> None:
    """The copy, whole or not there. Logs how far it is."""
    found = media.streams(video)["video"]
    own = media.probe(video)
    part = to.with_name(f".{to.name}")
    try:
        # it stays when a run is ended hard (Windows' Stop, a power cut), and would count as room
        # that is taken
        part.unlink(missing_ok=True)
    except PermissionError as e:
        # 32, on Windows only: a program has it open, the ffmpeg of a run that crashed. It ends by
        # itself
        if getattr(e, "winerror", None) != 32:
            raise
        raise RuntimeError(
            "an earlier try still prepares this video. Wait a few minutes, then start again"
        ) from None
    needed = own.duration_s * own.width * own.height * ROOM
    free = shutil.disk_usage(to.parent).free
    if needed > free:
        raise ValueError(
            f"there is not enough room on the disk to prepare this video: {free / 1e9:.1f} GB "
            f"free, about {needed / 1e9:.1f} GB needed"
        )
    told, real = _rate(found.get("r_frame_rate")), _rate(found.get("avg_frame_rate"))
    # a phone's file may claim 120 or 600: then what it really has
    near = told if told and told <= 61 else real or told
    assert near  # media.probe found one of the two
    rate, hdr = min(RATES, key=lambda r: abs(r - near)), found.get("color_transfer") in HDR
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryFile() as errors:
        if hdr:
            (Path(d) / "ordinary.cube").write_text(table(found["color_transfer"]))
        # bt2020, not bt2020nc: ffmpeg 7.0 refuses that name
        colours = (
            [
                "scale=in_color_matrix=bt2020:out_range=pc",
                "format=gbrp16le",
                "lut3d=ordinary.cube:interp=tetrahedral",
            ]
            if hdr
            else []
        )
        chain = [
            f"fps={rate}",
            *colours,
            "scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv",
            "format=yuv420p",
            "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
        ]
        count = counter("prepared", own.duration_s, "seconds")
        # it runs in the folder of the table: a Windows path inside a filter needs three kinds of
        # escapes
        p = subprocess.Popen(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostats",
                "-progress",
                "-",
                "-y",
                "-i",
                str(video.absolute()),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
                "-vf",
                ",".join(chain),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "16",
                # a full picture each 2 s: the page jumps to a scene at once (4K: in
                # 0.15 s, not 0.8 s)
                "-g",
                str(round(2 * rate)),
                "-af",
                "aresample=async=1:first_pts=0",
                "-c:a",
                "aac",
                "-b:a",
                "256k",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(part.absolute()),
            ],
            cwd=d,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
        )
        assert p.stdout  # it is a pipe
        try:
            for line in p.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit():
                    count(int(value) / 1e6)
            if p.wait():
                errors.seek(0)
                said = (
                    errors.read().decode(errors="replace").strip()
                    or f"ffmpeg ended with {p.returncode}"
                )
                # the page shows the first line only, and ffmpeg's last one has the cause
                raise RuntimeError(
                    "this video could not be prepared: "
                    f"{said.splitlines()[-1].rpartition('] ')[2]}\n"
                    f"{said[-2000:]}"
                )
            count(own.duration_s)
            put(part, to)
        finally:  # stopped halfway: neither ffmpeg nor its part of the file stays
            p.kill()
            p.wait()
            p.stdout.close()
            part.unlink(missing_ok=True)
