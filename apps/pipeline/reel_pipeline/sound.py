"""The sound of the voice: what the analysis proposes for sound.json.

The proposal makes the voice sound like the three reference reels' (TARGET and SPREAD below):

- the same tonal balance: the EQ (high-pass, low shelf, peaking band, high shelf) whose result is
  closest to their long-term spectrum, third octave by third octave from 100 Hz to 12.5 kHz;
- the same evenness from syllable to syllable: of the compressors tried on the recording's speech,
  through ffmpeg's own filters as the render runs them, the one whose spread of 50 ms levels comes
  closest to theirs (no compression, if that is closest);
- their level, -15.5 LUFS, which the render sets for the whole reel.

voice.wav (output/analysis)
    Up to 90 s of the recording's speech (48 kHz, mono), in one-second pieces spread over the whole
    recording: what the compressor is fitted on, and what the page measures the loudness of its
    preview on.
sound.json (output/edit)
    The proposal, unless it holds settings saved in the page (by: user): those stay.
"""

from __future__ import annotations

import logging
import subprocess
import wave
from pathlib import Path

import numpy as np
from reel_ir import Sound, Span, put, save, sound_filters

log = logging.getLogger(__name__)

SR = 48000
N = 4096  # spectrum frames: 85 ms, 11.7 Hz apart
BANDS = np.array(
    [
        100,
        125,
        160,
        200,
        250,
        315,
        400,
        500,
        630,
        800,
        1000,
        1250,
        1600,
        2000,
        2500,
        3150,
        4000,
        5000,
        6300,
        8000,
        10000,
        12500,
    ]
)  # third octaves, centre Hz
# The references' voice, dB per third octave against their 200-5000 Hz band: the mean of the three
# reels' talking-head speech (frames within 20 dB of their loudest), measured on 2026-12-21. Below
# 100 Hz their pauses are as loud as their speech (a hum, not the voice), so the fit starts at 100
# Hz.
TARGET = np.array(
    [
        -19.3,
        -10.9,
        -8.2,
        -9.6,
        -10.0,
        -9.0,
        -7.4,
        -7.5,
        -8.3,
        -10.7,
        -13.8,
        -14.1,
        -18.1,
        -20.1,
        -20.9,
        -27.9,
        -29.0,
        -24.1,
        -20.1,
        -21.3,
        -29.6,
        -39.8,
    ]
)
# How even that speech is: its 50 ms levels (within 20 dB of the loudest), dB from the median down
# to the 10th percentile (low), and up to the 90th (up) and the 99th (top).
SPREAD = {"low": 9.4, "up": 4.2, "top": 6.3}
GENTLE = 0.1  # what one dB² of EQ gain costs in the fit, against one dB² of distance from TARGET
SAMPLE_S = 90
EQ = (
    "highpass",
    "low_freq",
    "low_gain",
    "mid_freq",
    "mid_gain",
    "mid_q",
    "high_freq",
    "high_gain",
)
# The gate: its threshold this far under the median speech level after the EQ, and how far it turns
# the pauses down. On a real recording (2026-12-21): speech untouched, the first 20 ms of words
# within 0.2 dB, the pauses a median 13 dB quieter. Closer to the speech it starts to soften the
# words' starts and tails; deeper than -18 dB changes little, since the edit's pauses are too short
# for the gate to close further.
GATE_UNDER = 33
GATE_RANGE = -18.0

_F = np.fft.rfftfreq(N, 1 / SR)
_IN = [(_F >= c / 2 ** (1 / 6)) & (_F < c * 2 ** (1 / 6)) for c in BANDS]  # noqa: SIM300  _F is an array
_NORM = (_F >= 200) & (_F < 5000)


def ffmpeg(af: str, x: np.ndarray) -> np.ndarray:
    """A mono 48 kHz signal through the ffmpeg filters `af`."""
    r = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(SR),
            "-ac",
            "1",
            "-i",
            "-",
            "-af",
            af,
            "-f",
            "f32le",
            "-",
        ],
        input=x.astype(np.float32).tobytes(),
        capture_output=True,
        check=True,
    )
    return np.frombuffer(r.stdout, np.float32).astype(np.float64)


def decode(video: Path) -> np.ndarray:
    """The recording's sound as the render mixes it, (left + right) / 2, at 48 kHz."""
    # ponytail: not -ac 1, which ffmpeg 8 mixes 3 dB hotter, and the compressor's threshold is in
    # dBFS
    r = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(video),
            "-map",
            "0:a:0",
            "-af",
            "aformat=channel_layouts=stereo,pan=mono|c0=0.5*c0+0.5*c1",
            "-ar",
            str(SR),
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(r.stdout, np.float32).astype(np.float64)


def spectrum(x: np.ndarray) -> np.ndarray:
    """The mean power spectrum of the frames within 20 dB of the loudest.

    Pauses and breaths are left out that way.
    """
    starts = np.arange(0, len(x) - N, N // 2)
    lv = 10 * np.log10(np.array([np.mean(x[s : s + N] ** 2) for s in starts]) + 1e-20)
    starts = starts[lv > np.percentile(lv, 95) - 20]
    p, w = np.zeros(len(_F)), np.hanning(N)
    for i in range(0, len(starts), 500):
        p += (
            np.abs(np.fft.rfft(np.stack([x[s : s + N] for s in starts[i : i + 500]]) * w, axis=1))
            ** 2
        ).sum(0)
    return p / len(starts)


def bands(p: np.ndarray) -> np.ndarray:
    """The third octaves of a power spectrum, in dB against its 200-5000 Hz band."""
    return np.array([10 * np.log10(p[m].sum() + 1e-30) for m in _IN]) - 10 * np.log10(
        p[_NORM].sum() + 1e-30
    )


def biquad(
    kind: str, f: float, gain: float = 0.0, q: float = 0.7071
) -> tuple[np.ndarray, np.ndarray]:
    """The coefficients (b, a) of one of the EQ's filters.

    As ffmpeg (libavfilter/af_biquads.c) and browsers compute them.
    """
    a_, w0 = 10 ** (gain / 40), 2 * np.pi * f / SR
    cw, sw = np.cos(w0), np.sin(w0)
    if kind == "highpass":
        al = sw / (2 * q)
        b, a = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2], [1 + al, -2 * cw, 1 - al]
    elif kind == "peak":
        al = sw / (2 * q)
        b, a = [1 + al * a_, -2 * cw, 1 - al * a_], [1 + al / a_, -2 * cw, 1 - al / a_]
    else:  # a low or high shelf, slope 1
        al, be, s = sw / 2 * np.sqrt(2), 2 * np.sqrt(a_), 1 if kind == "low" else -1
        b = [
            a_ * ((a_ + 1) - s * (a_ - 1) * cw + be * al),
            s * 2 * a_ * ((a_ - 1) - s * (a_ + 1) * cw),
            a_ * ((a_ + 1) - s * (a_ - 1) * cw - be * al),
        ]
        a = [
            (a_ + 1) + s * (a_ - 1) * cw + be * al,
            -s * 2 * ((a_ - 1) + s * (a_ + 1) * cw),
            (a_ + 1) + s * (a_ - 1) * cw - be * al,
        ]
    return np.array(b) / a[0], np.array(a) / a[0]


def eq_power(e: dict[str, float], f: np.ndarray = _F) -> np.ndarray:
    """|H|^2 of the EQ settings `e` (the EQ fields of Sound) at the frequencies f."""
    z = np.exp(-2j * np.pi * f / SR)
    out = np.ones(len(f))
    for b, a in (
        biquad("highpass", e["highpass"]),
        biquad("low", e["low_freq"], e["low_gain"]),
        biquad("peak", e["mid_freq"], e["mid_gain"], e["mid_q"]),
        biquad("high", e["high_freq"], e["high_gain"]),
    ):
        out *= np.abs((b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)) ** 2
    return out


def fit_eq(p: np.ndarray) -> tuple[dict[str, float], float]:
    """The EQ whose result is closest to TARGET, and its RMS distance (dB).

    A pattern search: each setting in turn moves an octave or 3 dB either way (within its range)
    while that helps, then half as far, down to 1/64; every dB of gain costs GENTLE, so the EQ
    stays as gentle as the fit allows.
    """
    props = Sound.model_json_schema()["properties"]
    e = {k: float(props[k]["default"]) for k in EQ} | {"highpass": 40.0}

    def cost(e: dict[str, float]) -> float:
        d = bands(p * eq_power(e)) - TARGET
        return float(d @ d) + GENTLE * sum(e[k] ** 2 for k in EQ if k.endswith("_gain"))

    best, step = cost(e), 1.0
    while step > 1 / 64:
        better = False
        for k in EQ:
            lo, hi = props[k]["minimum"], props[k]["maximum"]
            for d in (step, -step):
                t = e | {
                    k: float(np.clip(e[k] * 2**d if props[k]["log"] else e[k] + 3 * d, lo, hi))
                }
                if (c := cost(t)) < best - 1e-9:
                    e, best, better = t, c, True
        if not better:
            step /= 2
    return e, float(np.sqrt(np.mean((bands(p * eq_power(e)) - TARGET) ** 2)))


def spread(y: np.ndarray) -> dict[str, float]:
    """How loud speech is: the median (dBFS) and the spread (dB) of its 50 ms levels.

    Of those within 20 dB of the loudest, as SPREAD.
    """
    w = SR // 20
    lv = 10 * np.log10(np.mean(y[: len(y) // w * w].reshape(-1, w) ** 2, axis=1) + 1e-20)
    lv = lv[lv > np.percentile(lv, 95) - 20]
    p10, p50, p90, p99 = np.percentile(lv, [10, 50, 90, 99])
    return {
        "p50": float(p50),
        "low": float(p50 - p10),
        "up": float(p90 - p50),
        "top": float(p99 - p50),
    }


def fit_compressor(
    y: np.ndarray, eq: dict[str, float]
) -> tuple[Sound, dict[str, float], dict[str, float]]:
    """The compressor, or none, that brings the spread of `y` after the EQ closest to SPREAD.

    Tried are thresholds from 9 dB under the median speech level to 6 dB over it and ratios 1.25-4
    (attack 20 ms and release 250 ms, ffmpeg's defaults). Returned with the spread before and after
    it.
    """
    # ponytail: a 6 x 5 grid, ~5 s on 90 s of speech; a finer search if the proposals land between
    # its steps
    before = spread(ffmpeg(sound_filters(Sound(**eq)), y))

    def dist(s: dict[str, float]) -> float:
        return sum((s[k] - v) ** 2 for k, v in SPREAD.items())

    best, after = Sound(**eq), before
    for dt in (-9, -6, -3, 0, 3, 6):
        for ratio in (1.25, 1.5, 2, 3, 4):
            s = Sound(
                **eq, threshold=round(min(0.0, max(-60.0, before["p50"] + dt)), 1), ratio=ratio
            )
            got = spread(ffmpeg(sound_filters(s), y))
            if dist(got) < dist(after):
                best, after = s, got
    return best, before, after


def sample(sp: np.ndarray) -> np.ndarray:
    """Up to SAMPLE_S seconds of the speech, in one-second pieces spread over all of it."""
    n = len(sp) // SR
    k = max(1, -(-n // SAMPLE_S))
    return np.concatenate([sp[i * SR : (i + 1) * SR] for i in range(0, n, k)]) if n else sp


def propose(video: Path, voiced: list[Span], wav: Path) -> Sound:
    """The proposal for a recording, from its voiced regions.

    Writes the speech that it is fitted on to `wav`.
    """
    if not voiced:
        log.warning("sound: no speech found, so nothing to fit: the voice as recorded")
        return Sound()
    x = decode(video)
    sp = np.concatenate([x[int(v.start * SR) : int(v.end * SR)] for v in voiced])
    y = sample(sp)
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).round().astype("<i2").tobytes())
    p = spectrum(sp)
    eq, err = fit_eq(p)
    eq = {k: round(v, 1) if k.endswith("_gain") else float(f"{v:.3g}") for k, v in eq.items()}
    s, before, after = fit_compressor(y, eq)
    s = s.model_copy(
        update={
            "gate_threshold": round(max(-90.0, before["p50"] - GATE_UNDER), 1),
            "gate_range": GATE_RANGE,
        }
    )
    log.info(
        "sound: the EQ brings the voice within %.2f dB of the references' (RMS over 100 Hz-12.5 "
        "kHz; %.2f dB before): high-pass %g Hz, low shelf %+.1f dB at %g Hz, %+.1f dB at %g Hz "
        "(Q %g), high shelf %+.1f dB at %g Hz",
        err,
        float(np.sqrt(np.mean((bands(p) - TARGET) ** 2))),
        eq["highpass"],
        eq["low_gain"],
        eq["low_freq"],
        eq["mid_gain"],
        eq["mid_freq"],
        eq["mid_q"],
        eq["high_gain"],
        eq["high_freq"],
    )

    def fmt(d: dict[str, float]) -> str:
        return "/".join(f"{d[k]:.1f}" for k in SPREAD)

    log.info(
        "sound: %s: the spread of 50 ms speech levels (low/up/top, dB) goes from %s to %s; the "
        "references': %s",
        f"compressor {s.ratio:g}:1 over {s.threshold:g} dBFS" if s.ratio > 1 else "no compression",
        fmt(before),
        fmt(after),
        fmt(SPREAD),
    )
    log.info(
        "sound: a gate at %g dBFS, %d dB under the median speech level, turns what is quieter "
        "down by up to %g dB",
        s.gate_threshold,
        GATE_UNDER,
        -s.gate_range,
    )
    return s


def write(proposal: Sound, edit: Path) -> None:
    """Write the proposal into the edit's sound.json.

    A file with settings saved in the page (by: user) stays as it is.
    """
    path = edit / "sound.json"
    if path.exists():
        try:
            mine = Sound.model_validate_json(path.read_text())
        except ValueError:
            backup = path.with_name("sound.unreadable.json")
            put(path, backup)
            log.warning("%s could not be read: moved to %s", path, backup)
        else:
            if mine.by == "user":
                if mine != proposal.model_copy(update={"by": "user"}):
                    log.info(
                        "kept your sound settings in %s (the analysis proposes %s: delete the "
                        "file and analyse again to have it)",
                        path,
                        proposal.model_dump(exclude={"by"}),
                    )
                return
    save(path, proposal)
    log.info("sound proposal written to %s", path)
