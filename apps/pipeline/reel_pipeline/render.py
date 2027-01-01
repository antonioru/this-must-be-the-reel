"""From the edit to a video.

Reads output/edit only: cut.json (which take of each scene plays, how fast, each shot's framing and
the words for the captions), color.json, sound.json and, when there is one, overlays.json, with the
pictures it names and the faces it is placed by (faces.json), and sfx.json, with the sounds it
names. The timeline (what to draw, frame by frame) is worked out from them on the way and not kept:
the edit is the one description of the reel.

reel.mp4
    The edit in the reference reels' format: 720x1280, 25 fps, H.264 + AAC 48 kHz, the voice on
    both channels. Like the references, it starts a few hundredths of a second before the first
    word and runs on about 0.2 s after the last. Every frame gets the skin smoothing and the colour
    correction of color.json (reel_ir.skin_tables, reel_ir.color_tables), and the file is tagged
    BT.709 like the source and the references. The voice gets the EQ, gate and compressor of
    sound.json (reel_ir.sound_filters), then one gain that brings the whole reel to its loudness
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
    The captions checked against a fresh transcription of the finished reel.

Every shot is cut on the output's frame grid, so picture and sound stay in sync across any number
of cuts. A static shot is cropped to whole pixels and scaled with an area filter; a digital zoom is
warped with sub-pixel precision so it moves smoothly instead of a pixel at a time. Sound is cut on
the same grid, sped up without changing pitch (atempo) and faded over FADE_S at every cut in time.
"""

from __future__ import annotations

import logging
import re
import subprocess
from collections.abc import Callable, Generator, Iterator
from contextlib import ExitStack, contextmanager, suppress
from itertools import groupby
from pathlib import Path

import cv2
import numpy as np
from pydantic import Field
from reel_ir import (
    SKIN_BLUR,
    Color,
    Crop,
    Cut,
    CutKind,
    Level,
    Model,
    Sound,
    Source,
    color_tables,
    put,
    runs,
    skin_tables,
    sound_filters,
    system,
    zoom_at,
)

from . import captions
from .framing import base_window
from .script import normalize

log = logging.getLogger(__name__)

FPS = 25.0  # the references' frame rate
RATE = 48000
FADE_S = 0.005
LIMIT_DB = -1.5  # dBFS the limiter keeps the peaks under
MIX = "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"  # the voice on both channels


class TimelineShot(Model):
    """A shot of the cut on the output's frame grid."""

    scene: str
    take: str
    start: float  # source seconds, on the source's frame grid
    end: float  # start + frames * speed / fps
    speed: float
    frames: int  # output frames
    cut: CutKind
    level: Level
    crop: Crop
    crop_end: Crop | None = None
    zoom_from: float | None = None


class Timeline(Model):
    """What the renderer draws, shot after shot, worked out from the edit (never saved).

    A shot whose start is the previous one's end continues it (one clip, sound unbroken); any other
    start is a cut in time.
    """

    source: Source
    width: int
    height: int
    fps: float
    color: Color = Field(default_factory=Color)  # applied to every frame
    sound: Sound = Field(default_factory=Sound)  # applied to the whole reel's sound
    shots: list[TimelineShot]
    # each caption word, when it starts and ends in the reel (s), its scene
    words: list[captions.Placed] = []
    pages: list[captions.Page] = []  # the captions on screen, in order


def timeline(cut: Cut, color: Color | None = None, sound: Sound | None = None) -> Timeline:
    """The edit on the output's frame grid.

    Every shot of cut.json at its scene's speed, in output frames.
    """
    sfps = cut.source.fps
    out: list[TimelineShot] = []
    for s in cut.scenes:
        for a, b in runs(s.shots):
            # on the source's frame grid (every clip starts >= 0.05 s before its sound)
            a = round(a * sfps) / sfps
            frames = max(1, round((b - a) * FPS / s.speed))
            inner = [p for p in s.shots if p.end > a + 1e-3 and p.start < b - 1e-3]
            f0 = 0
            for j, p in enumerate(inner):
                f1 = (
                    frames
                    if j == len(inner) - 1
                    else min(frames, max(f0 + 1, round((p.end - a) * FPS / s.speed)))
                )
                out.append(
                    TimelineShot(
                        scene=s.scene,
                        take=s.take,
                        start=round(a + f0 * s.speed / FPS, 4),
                        end=round(a + f1 * s.speed / FPS, 4),
                        speed=s.speed,
                        frames=f1 - f0,
                        cut=p.cut,
                        level=p.level,
                        crop=p.crop,
                        crop_end=p.crop_end,
                        zoom_from=p.zoom_from,
                    )
                )
                f0 = f1
    tl = Timeline(
        source=cut.source,
        width=cut.output[0],
        height=cut.output[1],
        fps=FPS,
        color=color or Color(),
        sound=sound or Sound(),
        shots=out,
    )
    tl.words = placed(cut, tl)
    tl.pages = captions.pages(tl.words)
    return tl


def placed(cut: Cut, tl: Timeline) -> list[captions.Placed]:
    """Each caption word of the cut at the time it plays in the reel.

    Through the clip of its scene that plays its start, at that clip's speed. A start up to 0.4 s
    before a clip, in a pause the cut shortened, shows when the clip starts (the previous
    pipeline's rule); an end past the clip's, when the clip ends.
    """
    # scene: [(source start, end, reel start, speed)]
    spans: dict[str, list[tuple[float, float, float, float]]] = {}
    t = 0.0
    for clip in clips(tl):
        # a take that plays on from one scene into the next is one clip of both
        for scene, part in groupby(clip, key=lambda s: s.scene):
            shots = list(part)
            n, v, a = sum(s.frames for s in shots), shots[0].speed, shots[0].start
            spans.setdefault(scene, []).append((a, a + n * v / tl.fps, t, v))
            t += n / tl.fps
    out: list[captions.Placed] = []
    for s in cut.scenes:
        if s.shots and not s.words:
            log.warning(
                "scene %s has no words for the captions (a cut.json made before them): run `reel "
                "analyze`",
                s.scene,
            )
        sp = spans.get(s.scene, [])
        for w in s.words:
            c = next((c for c in sp if c[0] - 0.02 <= w.start < c[1]), None) or next(
                (c for c in sp if 0 < c[0] - w.start <= 0.4), None
            )
            if c is None:
                log.warning(
                    "caption %r (%.2f s of the recording) is outside the cut of scene %s: left "
                    "out",
                    w.text,
                    w.start,
                    s.scene,
                )
                continue
            a, b, o, v = c
            st, en = (o + (min(max(x, a), b) - a) / v for x in (w.start, w.end))
            out.append((w, round(st, 3), round(max(en, st + 0.05), 3), s.scene))
    return out


def reel_time(tl: Timeline, at: float) -> float | None:
    """When the reel plays the recording's second `at`; None when the cut leaves it out.

    Like a caption (placed), a moment up to 0.4 s before a shot, in a pause the cut shortened,
    plays as the shot starts.
    """
    n, soon = 0, None
    for s in tl.shots:
        if s.start - 0.02 <= at < s.end:
            return n / tl.fps + max(0, at - s.start) / s.speed
        if soon is None and 0 < s.start - at <= 0.4:
            soon = n / tl.fps
        n += s.frames
    return soon


def spoken(tl: Timeline, words: str) -> list[tuple[float, float]]:
    """Every time the reel says these words one after the other (reel seconds).

    From when the first one starts to when the last one ends. Capitals and punctuation do not
    count.
    """
    want = normalize(words)
    said = [(tok, start, end) for w, start, end, _ in tl.words for tok in normalize(w.text)]
    return [
        (said[i][1], said[i + len(want) - 1][2])
        for i in range(len(said) - len(want) + 1)
        if want and [tok for tok, _, _ in said[i : i + len(want)]] == want
    ]


def clips(tl: Timeline) -> list[list[TimelineShot]]:
    """The shots grouped into clips, which play without a cut in time.

    A clip is a run of shots whose source spans touch.
    """
    runs: list[list[TimelineShot]] = []
    for s in tl.shots:
        if runs and abs(runs[-1][-1].end - s.start) < 1e-3 and runs[-1][-1].speed == s.speed:
            runs[-1].append(s)
        else:
            runs.append([s])
    return runs


def crop_at(s: TimelineShot, t: float) -> Crop:
    """The framing of a shot at a second of the recording: on its way, where the shot zooms."""
    if s.crop_end is None:
        return s.crop
    z0 = s.zoom_from if s.zoom_from is not None else s.start
    return zoom_at(s.crop, s.crop_end, (t - z0) / max(1e-6, s.end - z0))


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
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{start:.4f}",
            "-i",
            path,
            "-map",
            "0:v:0",
            "-frames:v",
            str(count),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-",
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


@contextmanager
def _encoder(video: Path, tl: Timeline, preset: str) -> Iterator[subprocess.Popen[bytes]]:
    """An ffmpeg that makes `video` of the frames written to its stdin.

    It ends with the block, whatever ends that.
    """
    enc = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{tl.width}x{tl.height}",
            "-r",
            str(tl.fps),
            "-i",
            "-",
            # ponytail: ffmpeg 8 tags the file from the frames and ignores
            # -color_trc and the like, so setparams tags the frames (without it:
            # transfer and primaries "unknown")
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams="
            "color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            "17",
            # Instagram's maximum (its API's reel specs)
            "-maxrate",
            "25M",
            "-bufsize",
            "50M",
            str(video),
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


def _sound(path: str, start: float, dur: float, speed: float, samples: int) -> np.ndarray:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{start:.4f}",
            "-i",
            path,
            "-t",
            f"{dur + 0.2:.4f}",
            "-map",
            "0:a:0",
            "-af",
            f"atempo={speed}",
            "-ac",
            "2",
            "-ar",
            str(RATE),
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    x = np.frombuffer(proc.stdout, np.float32).reshape(-1, 2)[:samples]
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
    r = subprocess.run(
        [
            "ffmpeg",
            "-nostats",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "-i",
            str(raw),
            "-af",
            f"{af},ebur128=framelog=quiet",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if not found:
        raise RuntimeError("ffmpeg measured no loudness")
    return float(found[-1])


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
        system.making(out.parent) as d,
        _encoder(video := Path(d) / "video.mp4", tl, preset) as enc,
        ExitStack() as stopped,
    ):
        assert enc.stdin  # it is a pipe
        sound = Path(d) / "sound.f32"
        per_frame = RATE / tl.fps
        grade, skin = grader(tl.color), skinner(tl.color)
        count = sum(s.frames for s in tl.shots)
        # n: frames written
        paint, pages, n = captions.Painter(tl.width, tl.height), iter(tl.pages), 0
        page = next(pages, None)
        with sound.open("wb") as snd:
            for clip in clips(tl):
                a, speed = clip[0].start, clip[0].speed
                total = sum(s.frames for s in clip)
                frames = read_frames(
                    src.path,
                    a,
                    int(np.ceil(total * speed * src.fps / tl.fps)) + 2,
                    src.width,
                    src.height,
                )
                stopped.callback(frames.close)  # its ffmpeg too, when the render is stopped midway
                have, shown = -1, -1
                cur: np.ndarray | None = None  # the source's frame `have`
                pic: np.ndarray | None = None  # what is drawn of frame `shown`
                for s in clip:
                    smooth = s.crop_end is not None
                    for k in range(s.frames):
                        t = s.start + k * s.speed / tl.fps
                        want = int(round((t - a) * src.fps))
                        while have < want:
                            nxt = next(frames, None)
                            if nxt is None:
                                break  # past the end of the source: hold the last frame
                            cur, have = nxt, have + 1
                        if cur is None:
                            raise ValueError(f"there is no picture at {a:.2f} s of the recording")
                        if pic is None or shown != have:
                            pic, shown = cur, have
                            if up:  # this source frame smoothed and graded, once
                                pic = grade(skin(cur, SKIN_BLUR * src.width) if skin else cur)
                        c = crop_at(s, t)
                        img = draw(pic, c, tl.width, tl.height, smooth)
                        if not up:
                            # its blur is a share of the source's width, zoomed with the picture
                            if skin:
                                img = skin(img, SKIN_BLUR * tl.width * c.zoom / bw)
                            img = grade(img)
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
                frames.close()
                snd.write(
                    _sound(
                        src.path, a, total * speed / tl.fps, speed, int(round(total * per_frame))
                    ).tobytes()
                )
        enc.stdin.close()
        if enc.wait():
            raise subprocess.CalledProcessError(enc.returncode, enc.args)
        log.info("step sound 2/3")
        af = f"{MIX},{sound_filters(tl.sound)}"
        level = loudness(sound, af)
        log.info(
            "sound: %.1f LUFS after the EQ, gate and compressor, %+.1f dB to %.1f LUFS",
            level,
            tl.sound.loudness - level,
            tl.sound.loudness,
        )
        af += (
            f",volume={tl.sound.loudness - level:.2f}dB,"
            f"alimiter=limit={10 ** (LIMIT_DB / 20):.4f}:level=0:latency=1"
        )
        if effects:  # over the finished voice, which stays what it is without them
            voice = subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "f32le",
                    "-ar",
                    str(RATE),
                    "-ac",
                    "2",
                    "-i",
                    str(sound),
                    "-af",
                    af,
                    "-f",
                    "f32le",
                    "-",
                ],
                capture_output=True,
                check=True,
            ).stdout
            sound.write_bytes(effects(np.frombuffer(voice, np.float32).reshape(-1, 2)).tobytes())
            af = "anull"
        tmp = Path(d) / "whole.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                str(video),
                "-f",
                "f32le",
                "-ar",
                str(RATE),
                "-ac",
                "2",
                "-i",
                str(sound),
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-c:v",
                "copy",
                "-af",
                af,
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(tmp),
            ],
            check=True,
            capture_output=True,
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
        captions.check(out, tl.pages, tl.words)
    except Exception as e:
        # no speech model, no memory for it, an ffmpeg that ended, or no word was heard
        log.warning("captions not checked: %r", e)
