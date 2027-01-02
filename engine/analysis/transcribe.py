"""Speech recognition with word timestamps, run locally.

Model: NVIDIA Parakeet TDT 0.6B (int8) through sherpa-onnx, v2 for English and v3 for the 24 other
languages (shared.speech_model). Chosen over Whisper because it transcribes verbatim (repetitions,
false starts and fillers are kept, which is exactly the signal take detection needs, whereas
Whisper tends to tidy them away), its token-and-duration decoder gives precise word timings, and it
runs on CPU faster than real time. In a reel in English, asides in another language come out as
words that sound like English, with low confidence, and alignment then leaves them off-script.
"""

from __future__ import annotations

import logging
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from engine.download_models import NO_MODELS, missing
from shared import Span, Transcript, Word

from .loudness import HOP_S

if TYPE_CHECKING:
    import sherpa_onnx

log = logging.getLogger(__name__)


def plan_chunks(
    env: np.ndarray, threshold: float, max_s: float, min_s: float = 3.0
) -> list[tuple[float, float]]:
    """Split the whole recording into chunks at the middle of silences.

    Every sample is inside exactly one chunk (nothing is left untranscribed even if the energy
    detector misses soft speech). Parakeet degrades on very long inputs, so chunks are capped at
    max_s; a chunk with no silence long enough is cut at its quietest frame.
    """
    quiet = env <= threshold
    cuts: list[int] = []  # candidate cut frames: middle of silences >= 0.3 s
    k, n = 0, len(env)
    while k < n:
        if quiet[k]:
            j = k
            while j < n and quiet[j]:
                j += 1
            if (j - k) * HOP_S >= 0.3 and k > 0 and j < n:
                cuts.append((k + j) // 2)
            k = j
        else:
            k += 1
    chunks: list[tuple[int, int]] = []
    start, max_f, min_f = 0, int(max_s / HOP_S), int(min_s / HOP_S)
    for c in cuts + [n]:
        while c - start > max_f:  # no usable silence: cut at the quietest point
            lo, hi = start + min_f, start + max_f
            q = lo + int(np.argmin(env[lo:hi]))
            chunks.append((start, q))
            start = q
        if c - start >= min_f or c == n:
            chunks.append((start, c))
            start = c
    return [(a * HOP_S, b * HOP_S) for a, b in chunks if b > a]


def load_recognizer(model_dir: Path) -> sherpa_onnx.OfflineRecognizer:
    """Load the speech model, which takes over a second."""
    import sherpa_onnx  # heavy import, only when transcribing

    if missing(model_dir):
        raise FileNotFoundError(f"{NO_MODELS} (looked in {model_dir})")
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(model_dir / "encoder.int8.onnx"),
        decoder=str(model_dir / "decoder.int8.onnx"),
        joiner=str(model_dir / "joiner.int8.onnx"),
        tokens=str(model_dir / "tokens.txt"),
        num_threads=min(8, os.cpu_count() or 4),
        sample_rate=16000,
        feature_dim=80,
        decoding_method="greedy_search",
        model_type="nemo_transducer",
    )


@dataclass
class _Heard:
    """A word in the making."""

    text: str
    start: float
    end: float
    p: list[float]  # how sure the model is of each of its tokens


def _tokens_to_words(
    tokens: list[str],
    starts: list[float],
    durations: list[float],
    log_probs: list[float],
    offset: float,
    out: list[Word],
) -> None:
    """Merge SentencePiece tokens ("▁" or leading space = new word) into timed words."""
    cur: _Heard | None = None

    def flush() -> None:
        if cur is None:
            return
        text = cur.text.strip()
        if any(ch.isalnum() for ch in text):
            out.append(
                Word(
                    i=len(out),
                    text=text,
                    start=round(cur.start, 3),
                    end=round(cur.end, 3),
                    conf=round(float(np.mean(cur.p)), 3),
                )
            )
        elif out and text:  # stray punctuation belongs to the previous word
            out[-1].text += text

    for k, tok in enumerate(tokens):
        start = offset + starts[k]
        end = start + max(durations[k] if k < len(durations) else 0.08, 0.04)
        p = math.exp(log_probs[k]) if k < len(log_probs) else 1.0
        if cur is None or tok.startswith((" ", "▁")):
            flush()
            cur = _Heard(tok.replace("▁", " "), start, end, [p])
            continue
        cur.text += tok
        if any(ch.isalnum() for ch in tok):  # else it is punctuation glued to the word
            cur.end = end
            cur.p.append(p)
    flush()


def transcribe(
    samples: np.ndarray,
    sample_rate: int,
    chunks: list[tuple[float, float]],
    model_dir: Path,
    count: Callable[[float], None] = lambda seconds: None,
    loaded: sherpa_onnx.OfflineRecognizer | None = None,
) -> Transcript:
    """count: told after each chunk how many seconds have been heard.

    loaded: the model of `model_dir`, when something listens more than once (load_recognizer).
    """
    if sample_rate != 16000:
        raise ValueError("ASR expects 16 kHz audio")
    recognizer = load_recognizer(model_dir) if loaded is None else loaded
    peak = float(np.max(np.abs(samples))) or 1.0
    norm = (samples * (0.9 / peak)).astype(np.float32)  # the model's frontend dislikes quiet input
    words: list[Word] = []
    t0 = time.monotonic()
    for a, b in chunks:
        stream = recognizer.create_stream()
        stream.accept_waveform(sample_rate, norm[int(a * sample_rate) : int(b * sample_rate)])
        recognizer.decode_stream(stream)
        r = stream.result
        _tokens_to_words(
            list(r.tokens),
            list(r.timestamps),
            list(getattr(r, "durations", []) or []),
            list(getattr(r, "ys_log_probs", []) or []),
            a,
            words,
        )
        count(b)
    log.info(
        "transcribed %.0fs of audio in %d chunks: %d words in %.0fs",
        len(samples) / sample_rate,
        len(chunks),
        len(words),
        time.monotonic() - t0,
    )
    return Transcript(
        model=model_dir.name,
        chunks=[Span(start=round(a, 3), end=round(b, 3)) for a, b in chunks],
        words=words,
    )
