"""FFmpeg / FFprobe access: metadata, audio extraction and frame reading.

Inputs are only ever read; outputs are written to a temporary name and renamed, so an interrupted
run never leaves a half-written file.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
import wave
from collections.abc import Generator
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
from reel_ir import Source, put

log = logging.getLogger(__name__)


def require_ffmpeg() -> None:
    """Raise a RuntimeError when ffmpeg or ffprobe is not there."""
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        raise RuntimeError(
            f"{' and '.join(missing)} not found: open the editor again, which fetches what is "
            "missing"
        )


def _run(cmd: list[str]) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"{cmd[0]} failed ({proc.returncode}): {proc.stderr.decode(errors='replace')[-2000:]}"
        )
    return proc


def streams(video: Path) -> dict:
    """What ffprobe says of a file: its `format`, and its first `video` and `audio` streams.

    None for a stream that it does not have.
    """
    out = _run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(video)]
    )
    info = json.loads(out.stdout)
    first = {
        kind: next((s for s in info.get("streams", []) if s.get("codec_type") == kind), None)
        for kind in ("video", "audio")
    }
    return {"format": info.get("format", {}), **first}


def turned(v: dict) -> int:
    """How far ffmpeg turns a video stream's pictures when it reads them, in degrees.

    A phone writes an upright video on its side.
    """
    return (
        round(next((s["rotation"] for s in v.get("side_data_list", []) if "rotation" in s), 0))
        % 360
    )


def probe(video: Path) -> Source:
    """What a recording is.

    Its width and height are those of the pictures that ffmpeg gives, upright.
    """
    info = streams(video)
    v, a = info["video"], info["audio"]
    if v is None:
        raise ValueError(f"No video stream in {video}")
    if a is None:
        raise ValueError(f"No audio stream in {video}: speech analysis needs one")
    fps = float(
        Fraction(
            v["avg_frame_rate"] if v.get("avg_frame_rate", "0/0") != "0/0" else v["r_frame_rate"]
        )
    )
    if v.get("r_frame_rate") != v.get("avg_frame_rate"):
        log.warning(
            "variable frame rate (r=%s avg=%s): frame numbers are approximate",
            v.get("r_frame_rate"),
            v.get("avg_frame_rate"),
        )
    duration = float(info["format"]["duration"])
    width, height = int(v["width"]), int(v["height"])
    if turned(v) % 180:
        width, height = height, width
    stat = video.stat()
    tags = info["format"].get("tags", {})
    return Source(
        path=str(video),
        size_bytes=stat.st_size,
        mtime=stat.st_mtime,
        duration_s=duration,
        fps=fps,
        frame_count=int(v.get("nb_frames") or round(duration * fps)),
        width=width,
        height=height,
        video_codec=v["codec_name"],
        pix_fmt=v.get("pix_fmt"),
        audio_codec=a.get("codec_name"),
        audio_sample_rate=int(a["sample_rate"]) if a.get("sample_rate") else None,
        audio_channels=a.get("channels"),
        encoder=tags.get("encoder"),
        creation_time=tags.get("creation_time"),
    )


def extract_audio(video: Path, wav: Path, sample_rate: int = 16000) -> None:
    """Mono 16-bit PCM for analysis (channels are averaged)."""
    tmp = wav.with_suffix(".tmp.wav")
    try:
        _run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                str(video),
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-c:a",
                "pcm_s16le",
                str(tmp),
            ]
        )
        put(tmp, wav)
    finally:
        tmp.unlink(missing_ok=True)  # stopped halfway


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """The samples (-1 to 1) of a mono 16-bit WAV file, and their rate."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ValueError(f"{path}: expected mono 16-bit PCM")
        data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        return data.astype(np.float32) / 32768.0, w.getframerate()


def analysis_size(src: Source, width: int) -> tuple[int, int]:
    """The size of the small frames that the analysis looks at: `width`, and an even height."""
    height = int(round(src.height * width / src.width / 2)) * 2
    return width, height


def iter_frames(video: Path, size: tuple[int, int]) -> Generator[np.ndarray]:
    """Every source frame, downscaled to `size`, as BGR uint8 arrays (frame i is at i / fps)."""
    w, h = size
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(video),
        "-map",
        "0:v:0",
        "-vf",
        f"scale={w}:{h}:flags=area",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-",
    ]
    frame_bytes = w * h * 3
    finished = False
    # A file for the messages: a damaged recording has many, and ffmpeg waits for ever where they
    # fill a pipe that nobody reads.
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors)
        assert proc.stdout is not None
        try:
            while True:
                buf = proc.stdout.read(frame_bytes)
                if len(buf) < frame_bytes:
                    finished = True
                    break
                yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        finally:
            if not finished:  # the caller stopped early
                proc.kill()
            proc.stdout.close()
            code = proc.wait()
        if code != 0:
            errors.seek(0)
            err = errors.read().decode(errors="replace")
            raise RuntimeError(f"ffmpeg frame decode failed: {err[-2000:]}")


def grab_frame(video: Path, t: float, width: int) -> np.ndarray:
    """One frame at time t (accurate seek), scaled to `width`."""
    proc = _run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{max(0.0, t):.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-vf",
            f"scale={width}:-2",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-",
        ]
    )
    try:
        return decoded(proc.stdout, cv2.IMREAD_COLOR)
    except ValueError:
        raise RuntimeError(f"could not decode frame at {t:.3f}s") from None


def decoded(data: bytes, how: int = cv2.IMREAD_UNCHANGED) -> np.ndarray:
    """A PNG or a JPEG as OpenCV has it. A ValueError when it is none."""
    img = cv2.imdecode(np.frombuffer(data, np.uint8), how) if data else None
    if img is None:
        raise ValueError("it is not a picture that can be read")
    return img
