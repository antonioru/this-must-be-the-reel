"""Signal-level audio analysis: loudness envelope, voiced regions, silences, level metrics.

Thresholds adapt to the recording (noise floor and speech level are measured, not assumed), so the
same code works whatever the microphone gain.
"""

from __future__ import annotations

import numpy as np

from shared import AudioAnalysis, Span

HOP_S = 0.01  # 10 ms analysis frames
# how far from its sound the transcript can time a word: up to 0.8 s, measured on takes' last words
LATE_S = 1.0


def envelope_db(samples: np.ndarray, sample_rate: int) -> np.ndarray:
    """RMS level per 10 ms frame, in dBFS."""
    hop = int(round(sample_rate * HOP_S))
    n = len(samples) // hop
    frames = samples[: n * hop].reshape(n, hop).astype(np.float64)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    return (20 * np.log10(np.maximum(rms, 1e-6))).astype(np.float32)


def stretches(mask: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) index pairs of the True runs in a boolean array."""
    padded = np.concatenate([[False], mask, [False]])
    edges = np.flatnonzero(padded[1:] != padded[:-1])
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def analyse(
    samples: np.ndarray, sample_rate: int, env: np.ndarray, min_pause_s: float
) -> AudioAnalysis:
    """How loud the recording is, where somebody speaks in it, and where nobody does."""
    floor = float(np.percentile(env, 10))
    speech = float(np.percentile(env, 95))
    # Speech is anything clearly above the room noise; 40 % of the way from floor to speech
    # level keeps soft word endings while ignoring breaths and chair noise.
    threshold = floor + max(6.0, 0.4 * (speech - floor))
    voiced: list[list[int]] = []
    min_gap = int(round(min_pause_s / HOP_S))
    for a, b in stretches(env > threshold):
        if b - a < 3:  # < 30 ms: clicks, not speech
            continue
        if voiced and a - voiced[-1][1] < min_gap:
            voiced[-1][1] = b
        else:
            voiced.append([a, b])
    spans = [Span(start=round(a * HOP_S, 3), end=round(b * HOP_S, 3)) for a, b in voiced]
    silences = [Span(start=x.end, end=y.start) for x, y in zip(spans, spans[1:])]
    peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
    return AudioAnalysis(
        sample_rate=sample_rate,
        hop_s=HOP_S,
        noise_floor_db=round(floor, 1),
        speech_level_db=round(speech, 1),
        speech_threshold_db=round(threshold, 1),
        peak_db=round(20 * np.log10(max(peak, 1e-6)), 1),
        clipped_samples=int(np.sum(np.abs(samples) >= 0.999)),
        voiced=spans,
        silences=silences,
    )


def window(env: np.ndarray, start: float, end: float) -> np.ndarray:
    """The levels of `env` from start to end (s): one of them at least."""
    a = max(0, int(start / HOP_S))
    b = min(len(env), max(a + 1, int(np.ceil(end / HOP_S))))
    return env[a:b]


def longest_silence(env: np.ndarray, start: float, end: float, threshold: float) -> float:
    """Longest stretch below the speech threshold inside [start, end], in seconds."""
    seg = window(env, start, end)
    runs = stretches(seg <= threshold)
    return max((b - a for a, b in runs), default=0) * HOP_S


def refine_edges(
    env: np.ndarray,
    start: float,
    end: float,
    threshold: float,
    lead: float = 0.3,
    tail: float = 0.5,
) -> tuple[float, float]:
    """Move ASR word edges to where the sound really starts / decays.

    Searches up to `lead` s before the first word and `tail` s after the last one, and stops at the
    first silent frame so it never reaches into a neighbouring utterance.
    """
    a = int(start / HOP_S)
    lo = max(0, a - int(lead / HOP_S))
    while a > lo and env[a - 1] > threshold:
        a -= 1
    b = min(len(env) - 1, int(np.ceil(end / HOP_S)))
    hi = min(len(env) - 1, b + int(tail / HOP_S))
    while b < hi and env[b + 1] > threshold:
        b += 1
    return round(a * HOP_S, 3), round((b + 1) * HOP_S, 3)


def on_voice(env: np.ndarray, thr: float, start: float, end: float) -> tuple[float, float]:
    """A word's times moved onto its sound: from where the voice starts to where it stops.

    A word heard wholly in silence moves to the voice that follows it (within 0.5 s); with none,
    onto the end of the voice before it, where cuts.snap ends the take; with neither, it stays.
    """
    a, b = int(start / HOP_S), min(len(env), int(np.ceil(end / HOP_S)))
    lim = min(len(env), b + int(0.5 / HOP_S))
    while a < lim and env[a] <= thr:
        a += 1
    if a >= lim:
        i = int(start / HOP_S)
        k = np.flatnonzero(env[max(0, i - int(LATE_S / HOP_S)) : i][::-1] > thr)
        return (
            (round((i - k[0]) * HOP_S - 0.05, 2), round((i - k[0]) * HOP_S, 2))
            if len(k)
            else (start, end)
        )
    if a >= b:
        return round(a * HOP_S, 2), round(a * HOP_S + 0.05, 2)
    while b > a + 1 and env[b - 1] <= thr:
        b -= 1
    return round(a * HOP_S, 2), round(b * HOP_S, 2)


def level_metrics(
    env: np.ndarray, start: float, end: float, threshold: float, floor: float
) -> tuple[float | None, float | None]:
    """How loud the speech in [start, end] is, and how far it is over the noise floor.

    The median level (dBFS) of the voiced frames there.
    """
    seg = window(env, start, end)
    voiced = seg[seg > threshold]
    if len(voiced) == 0:
        return None, None
    level = float(np.median(voiced))
    return round(level, 1), round(level - floor, 1)
