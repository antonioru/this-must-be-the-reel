"""From the edit to a video.

Reads output/edit only: cut.json (which take of each scene plays, how fast, each shot's framing and
the words for the captions), shots.json (what you changed over that), color.json, sound.json and,
when there is one, overlays.json, with the pictures it names and the faces it is placed by
(faces.json), and sfx.json, with the sounds it names. What plays on which frame is worked out in
timeline.py.

reel.mp4
    The edit in the reference reels' format: 720x1280, 25 fps, H.264 + AAC 48 kHz, the voice on
    both channels. Like the references, it starts a few hundredths of a second before the first
    word and runs on about 0.2 s after the last. Every frame gets the skin smoothing and the colour
    correction of color.json (shared.skin_tables, shared.color_tables), and the file is tagged
    BT.709 like the source and the references. The voice gets the EQ, gate and compressor of
    sound.json (shared.sound_filters), then one gain that brings the whole reel to its loudness
    (measured first, so it is exact and the same from start to end), then a limiter that keeps the
    peaks under LIMIT_DB. The sound effects of sfx.json are mixed over that finished voice, which
    they never change (sfx.py). The overlays are drawn over the picture after the colour correction
    (overlays.py), and the captions over them (captions.py).
reel-4k.mp4 (--4k)
    The same edit at 2160x3840, to post on Instagram and TikTok: the picture scaled up from the
    source (smoothed and graded at the source's size first), the overlays and captions drawn at 4K.
    x264 holds every render's video to about 25 Mbit/s, Instagram's maximum.
reel-1080.mp4 (--1080)
    The same at 1080x1920.
reel.srt
    The same captions, to upload as the platform's own captions too.
reel.captions.md
    The captions checked against a fresh transcription of the finished reel (check_captions.py).

A static shot is cropped to whole pixels and scaled with an area filter; a digital zoom is warped
with sub-pixel precision so it moves smoothly instead of a pixel at a time. Sound is cut on the
timeline's frame grid, sped up without changing pitch (atempo) and faded over FADE_S at every cut
in time.
"""

from __future__ import annotations

import logging
import re
import subprocess
from collections.abc import Callable, Generator, Iterator
from contextlib import closing, contextmanager, suppress
from pathlib import Path

import cv2
import numpy as np

from engine import ffmpeg
from engine.analysis.framing import base_window
from engine.ffmpeg import RATE, STEREO
from shared import (
    SKIN_BLUR,
    Color,
    Crop,
    Sound,
    Source,
    color_tables,
    os_differences,
    put,
    skin_tables,
    sound_filters,
)

from . import captions, check_captions
from .timeline import Timeline, TimelineShot, clips, crop_at

log = logging.getLogger(__name__)

FADE_S = 0.005
LIMIT_DB = -1.5  # dBFS the limiter keeps the peaks under
MIX = "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"  # the voice on both channels


def draw(frame: np.ndarray, c: Crop, w: int, h: int, smooth: bool) -> np.ndarray:
    """What the framing shows of a frame, w x h px. `smooth`: for a shot that zooms."""
    sh, sw = frame.shape[:2]
    bw, bh = base_window(sw, sh)
    cw, ch = bw / c.zoom * sw, bh / c.zoom * sh
    x0, y0 = c.x * sw - cw / 2, c.y * sh - ch / 2
    if smooth:  # sub-pixel: a zoom glides instead of stepping
        k = w / cw
        m = np.array([[k, 0, -x0 * k], [0, k, -y0 * k]], np.float32)
        # enlarged, it is as sharp as a static shot
        return cv2.warpAffine(
            frame,
            m,
            (w, h),
            flags=cv2.INTER_CUBIC if k > 1 else cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
    x, y = int(round(x0)), int(round(y0))
    part = frame[max(0, y) : y + int(round(ch)), max(0, x) : x + int(round(cw))]
    return cv2.resize(
        part, (w, h), interpolation=cv2.INTER_AREA if part.shape[1] >= w else cv2.INTER_CUBIC
    )


def grader(c: Color) -> Callable[[np.ndarray], np.ndarray]:
    """The colour correction as a function on 8-bit BGR frames.

    First color_tables' curves, then its matrix.
    """
    curves, matrix = color_tables(c)
    # 1 x 256 x 3, blue first like the frames
    lut = np.round(np.array(curves[::-1]).T * 255).astype(np.uint8)[None]
    m = np.array(matrix)[::-1, ::-1]  # the same matrix on (B, G, R)
    return lambda img: cv2.transform(cv2.LUT(img, lut), m)


def skinner(c: Color) -> Callable[[np.ndarray, float], np.ndarray] | None:
    """The skin smoothing (skin_tables) as a function; None when it is off.

    It takes an 8-bit BGR frame and the blur's sigma in pixels.
    """
    if not c.smoothing:
        return None
    removal, (r, g, b, off) = skin_tables(c)
    lut = np.array(removal, np.float32) * 255  # levels taken away from a detail of 0-255 levels
    row = np.array([[b, g, r, off * 255]], np.float32)  # the mask on (B, G, R), as 0-255

    def smooth(img: np.ndarray, sigma: float) -> np.ndarray:
        low = cv2.GaussianBlur(img, (0, 0), sigma)
        mask = cv2.transform(low, row)  # 0-255, clamped
        if not mask.any():
            return img  # no skin on screen
        # detail over / under the blur
        take = cv2.LUT(cv2.subtract(img, low), lut) - cv2.LUT(cv2.subtract(low, img), lut)
        take *= (mask * np.float32(1 / 255))[..., None]
        return cv2.subtract(img, take, dtype=cv2.CV_8U)

    return smooth


def read_frames(path: str, start: float, count: int, w: int, h: int) -> Generator[np.ndarray]:
    """Read `count` frames of a video from second `start` on, each as w x h BGR."""
    proc = subprocess.Popen(
        [
            *("ffmpeg", "-v", "error", "-ss", f"{start:.4f}", "-i", path),
            *("-map", "0:v:0", "-frames:v", str(count), *ffmpeg.FRAMES, "-"),
        ],
        stdout=subprocess.PIPE,
    )
    assert proc.stdout is not None
    size = w * h * 3
    try:
        while buf := proc.stdout.read(size):
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        # it ended before its time: else the reel would hold its last picture until the next cut,
        # and nobody would know
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, proc.args)
    finally:
        proc.kill()
        proc.wait()


def _pictures(
    src: Source, clip: list[TimelineShot], fps: float
) -> Generator[tuple[TimelineShot, float, np.ndarray]]:
    """What each frame of a clip shows: its shot, the recording's second and its picture there.

    Where the recording ends, its last picture stays.
    """
    start, total = clip[0].start, sum(s.frames for s in clip)
    count = int(np.ceil(total * clip[0].speed * src.fps / fps)) + 2
    with closing(read_frames(src.path, start, count, src.width, src.height)) as recorded:
        picture: np.ndarray | None = None
        have = -1  # its number among the recorded ones
        for shot in clip:
            for frame in range(shot.frames):
                second = shot.start + frame * shot.speed / fps
                want = int(round((second - start) * src.fps))
                while have < want and (following := next(recorded, None)) is not None:
                    picture, have = following, have + 1
                if picture is None:
                    raise ValueError(f"there is no picture at {start:.2f} s of the recording")
                yield shot, second, picture


@contextmanager
def _encoder(video: Path, tl: Timeline, preset: str) -> Iterator[subprocess.Popen[bytes]]:
    """An ffmpeg that makes `video` of the frames written to its stdin.

    It ends with the block, whatever ends that.
    """
    enc = subprocess.Popen(
        [
            *("ffmpeg", "-v", "error", "-y"),
            *(*ffmpeg.FRAMES, "-s", f"{tl.width}x{tl.height}", "-r", str(tl.fps), "-i", "-"),
            *("-vf", f"scale=out_color_matrix=bt709:out_range=tv,{ffmpeg.USUAL}"),
            *("-c:v", "libx264", "-preset", preset, "-crf", "17"),
            # Instagram's maximum (its API's reel specs)
            *("-maxrate", "25M", "-bufsize", "50M", str(video)),
        ],
        stdin=subprocess.PIPE,
    )
    assert enc.stdin  # it is a pipe
    try:
        yield enc
    finally:
        enc.kill()  # nothing, when it has ended
        with suppress(OSError):  # frames that it did not take
            enc.stdin.close()
        enc.wait()


def _sound(path: str, clip: list[TimelineShot], fps: float) -> np.ndarray:
    """What is heard in a clip: as long as its pictures, and faded at both ends."""
    start, speed, frames = clip[0].start, clip[0].speed, sum(s.frames for s in clip)
    seconds, samples = frames * speed / fps, int(round(frames * (RATE / fps)))
    data = ffmpeg.run(
        *("ffmpeg", "-v", "error", "-ss", f"{start:.4f}", "-i", path),
        *("-t", f"{seconds + 0.2:.4f}", "-map", "0:a:0", "-af", f"atempo={speed}", *STEREO, "-"),
    ).stdout
    x = np.frombuffer(data, np.float32).reshape(-1, 2)[:samples]
    x = np.pad(x, ((0, samples - len(x)), (0, 0)))
    n = min(int(FADE_S * RATE), samples // 2)
    ramp = np.linspace(0, 1, n, dtype=np.float32)[:, None]
    x[:n] *= ramp
    x[samples - n :] *= ramp[::-1]
    return x


def loudness(raw: Path, af: str) -> float:
    """The integrated loudness (LUFS, EBU R128) of a sound through the filters `af`.

    `raw` is a file of 48 kHz stereo floats.
    """
    r = ffmpeg.run(
        *("ffmpeg", "-nostats", *STEREO, "-i", str(raw)),
        *("-af", f"{af},ebur128=framelog=quiet", "-f", "null", "-"),
    )
    found = re.findall(rb"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if not found:
        raise RuntimeError("ffmpeg measured no loudness")
    return float(found[-1])


def _finish_sound(
    sound: Path, settings: Sound, effects: Callable[[np.ndarray], np.ndarray] | None
) -> str:
    """The filters that make the reel's sound of its voice, at its loudness.

    Effects go over the finished voice, which stays what it is without them. `sound` has both then,
    and nothing is left to filter.
    """
    filters = f"{MIX},{sound_filters(settings)}"
    level = loudness(sound, filters)
    gain = settings.loudness - level
    log.info(
        "sound: %.1f LUFS after the EQ, gate and compressor, %+.1f dB to %.1f LUFS",
        level,
        gain,
        settings.loudness,
    )
    filters += f",volume={gain:.2f}dB,alimiter=limit={10 ** (LIMIT_DB / 20):.4f}:level=0:latency=1"
    if not effects:
        return filters
    voice = ffmpeg.run(
        *("ffmpeg", "-v", "error", *STEREO, "-i", str(sound)),
        *("-af", filters, "-f", "f32le", "-"),
    ).stdout
    sound.write_bytes(effects(np.frombuffer(voice, np.float32).reshape(-1, 2)).tobytes())
    return "anull"


def render(
    tl: Timeline,
    out: Path,
    overlays: Callable[[np.ndarray, float], float] | None = None,
    effects: Callable[[np.ndarray], np.ndarray] | None = None,
) -> None:
    """Draw every frame of the reel, make its sound, and write the video.

    `overlays` draws on a frame the overlays on screen at its reel time, and gives how much higher
    than usual its caption goes (overlays.Drawer). `effects` gives the reel's finished voice with
    the sound effects over it (sfx.Mixer).
    """
    src = tl.source
    out.parent.mkdir(parents=True, exist_ok=True)
    bw = base_window(src.width, src.height)[0]
    # ponytail: a picture larger than the source's (4K from a 1080p recording) is smoothed and
    # graded at the source's size, then scaled up: 5x faster than at 4K and within 2 levels of it
    # (a mean of 0.1)
    up = tl.width > bw * src.width
    # ponytail: x264's medium preset encodes ~5 frames/s at 4K on an M2, the render's bottleneck;
    # faster, twice that, at the same quality takes a few % more bits
    preset = "faster" if up else "medium"
    log.info("step draw 1/3")
    with (
        os_differences.making(out.parent) as d,
        _encoder(video := Path(d) / "video.mp4", tl, preset) as enc,
    ):
        assert enc.stdin  # it is a pipe
        sound = Path(d) / "sound.f32"
        grade, skin = grader(tl.color), skinner(tl.color)
        count = sum(s.frames for s in tl.shots)
        # n: frames written
        paint, pages, n = captions.Painter(tl.width, tl.height), iter(tl.pages), 0
        page = next(pages, None)
        with sound.open("wb") as snd:
            for clip in clips(tl):
                last: np.ndarray | None = None  # the recording's picture on the frame before
                # the ffmpeg that reads them ends with this block, also when the render is stopped
                with closing(_pictures(src, clip, tl.fps)) as pictures:
                    for shot, second, picture in pictures:
                        if up and picture is not last:  # once, however many frames show it
                            last = picture
                            graded = grade(skin(last, SKIN_BLUR * src.width) if skin else last)
                        crop, zooms = crop_at(shot, second), shot.crop_end is not None
                        img = draw(graded if up else picture, crop, tl.width, tl.height, zooms)
                        if not up:
                            # its blur is a share of the source's width, zoomed with the picture
                            blur = SKIN_BLUR * tl.width * crop.zoom / bw
                            img = grade(skin(img, blur) if skin else img)
                        # the caption, by a meme up there
                        higher = overlays(img, n / tl.fps) if overlays else 0
                        # the page on screen mid-frame
                        while page and page.end <= (n + 0.5) / tl.fps:
                            page = next(pages, None)
                        if page and page.start <= (n + 0.5) / tl.fps:
                            # fading in at first
                            paint(img, page.text, (n + 0.5) / tl.fps - page.start, higher)
                        try:
                            enc.stdin.write(img.tobytes())
                        except OSError:
                            # "Broken pipe", on Windows "Invalid argument": how ffmpeg ended says
                            # more
                            raise subprocess.CalledProcessError(enc.wait(), enc.args) from None
                        n += 1
                        # every 5% (the page's export shows it)
                        if n % max(1, count // 20) == 0 or n == count:
                            log.info("drawn %d of %d frames", n, count)
                snd.write(_sound(src.path, clip, tl.fps).tobytes())
        enc.stdin.close()
        if enc.wait():
            raise subprocess.CalledProcessError(enc.returncode, enc.args)
        log.info("step sound 2/3")
        filters = _finish_sound(sound, tl.sound, effects)
        tmp = Path(d) / "whole.mp4"
        ffmpeg.run(
            *("ffmpeg", "-v", "error", "-y", "-i", str(video), *STEREO, "-i", str(sound)),
            *("-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", filters),
            *("-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(tmp)),
        )
        put(tmp, out)
    out.with_suffix(".srt").write_text(captions.srt(tl.pages))
    log.info(
        "rendered %d shots, %.1f s, with %d caption pages, to %s (captions also in %s)",
        len(tl.shots),
        sum(s.frames for s in tl.shots) / tl.fps,
        len(tl.pages),
        out,
        out.with_suffix(".srt"),
    )
    log.info("step captions 3/3")
    # the video is made and good: whatever is wrong with this check, its export does not fail for
    # that
    try:
        check_captions.check(out, tl.pages, tl.words)
    except Exception as e:
        # no speech model, no memory for it, an ffmpeg that ended, or no word was heard
        log.warning("captions not checked: %r", e)
