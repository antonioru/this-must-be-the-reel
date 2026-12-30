"""Speech recognition with word timestamps, run locally.

Model: NVIDIA Parakeet TDT 0.6B (int8) through sherpa-onnx, v2 for English and v3 for the 24 other
languages (reel_ir.speech_model). Chosen over Whisper because it transcribes verbatim
(repetitions, false starts and fillers are kept, which is exactly the signal take detection
needs, whereas Whisper tends to tidy them away), its token-and-duration decoder gives precise
word timings, and it runs on CPU faster than real time. In a reel in English, asides in another
language come out as words that sound like English, with low confidence, and alignment then
leaves them off-script.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

import numpy as np

from reel_ir import Span, Transcript, Word, put, speech_model, system

from .audio import HOP_S

log = logging.getLogger(__name__)

# the speech model's files as they were when the app was tested with them: its maker replaces those of his releases, but a revision stays as it is
MODEL_URLS = {name: f"https://huggingface.co/csukuangfj/{name}/resolve/{revision}/" for name, revision in (
    (speech_model("en"), "84b478d541cdbf0c296a7ab5f1e20a6f8f998114"),
    (speech_model("it"), "1b9656b62082e659d631466eedad15e7fa75b2e0"),  # and every other language's
)}
MODEL_FILES = {  # each file, and its checksum in each of the two
    "tokens.txt": ("ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d", "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
    "joiner.int8.onnx": ("77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428", "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98"),
    "decoder.int8.onnx": ("4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41", "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5"),
    # 652 MB. The last one, as reel_ir.understands knows by it that all are here
    "encoder.int8.onnx": ("92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b", "75746d7d8c3c386eb12e4a853f97bc821c577f2635aba078777ed3466c5dfd2f"),
}
YUNET_FILE = "face_detection_yunet_2023mar.onnx"
YUNET_URL = f"https://github.com/opencv/opencv_zoo/raw/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet/{YUNET_FILE}"
YUNET_SUM = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
# who is in a photo, for the cover's cut-out. Not on macOS, which tells it itself (cover._person)
MODNET_FILE = "modnet.onnx"
MODNET_URL = "https://huggingface.co/Xenova/modnet/resolve/fa2fa546052fba4c08921230a26cc69a333fca12/onnx/model.onnx"
MODNET_SUM = "07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9"
SMALL = [("face", YUNET_FILE, YUNET_URL, YUNET_SUM)] + ([] if system.MAC else [("person", MODNET_FILE, MODNET_URL, MODNET_SUM)])  # models of one file
NO_MODELS = "The speech and face models are not on this computer yet. Run: reel download-models"  # where the page reads it, it does that (jobs.ts)


def counter(did: str, total: float, unit: str) -> Callable[[float], None]:
    """Logs how much of a long piece of work is done ("heard 40 of 512 seconds"), once a second at most, and its end. The
    page shows these lines as progress (roadmap/dev/00-contracts.md, C5), so their wording is fixed."""
    last, ended = time.monotonic(), False

    def count(done: float) -> None:
        nonlocal last, ended
        now = time.monotonic()
        if not ended and (now - last >= 1 or done >= total):
            last, ended = now, done >= total
            log.info("%s %d of %d %s", did, min(done, total), total, unit)
    return count


def _download(url: str, dest: Path, checksum: str) -> None:
    # ponytail: curl, not urllib: python.org builds on macOS ship without CA certificates,
    # while curl uses the system trust store. Add certifi if curl is ever unavailable.
    if shutil.which("curl") is None:
        raise RuntimeError("the program curl is missing on this computer. Install it, then try again")
    tmp = dest.with_name(dest.name + ".part")
    log.info("downloading %s", url)
    get = ["curl", *system.curl_options(), "--connect-timeout", "60", "--speed-time", "60"]  # it gives up after a minute without a connection or a byte
    head = subprocess.run([*get, "-sIL", url], capture_output=True, text=True).stdout
    sizes = re.findall(r"(?im)^content-length: *(\d+)", head)  # the last one is the file's, after the redirects
    total = round(int(sizes[-1]) / 1e6) if sizes else 0
    count = counter("downloaded", total, "MB") if total > 20 else lambda done: None  # a small one is there at once
    curl = subprocess.Popen([*get, "-L", "--fail", "--retry", "3", "-sS", "-o", str(tmp), url])
    try:
        while curl.poll() is None:
            try:
                curl.wait(1)
            except subprocess.TimeoutExpired:
                count(min(tmp.stat().st_size / 1e6, total - 1) if tmp.exists() else 0)
        if curl.returncode:
            raise RuntimeError(f"a tool for listening and seeing could not be fetched (curl's error {curl.returncode}). "
                               "Is this computer online, and is there 1 GB free on its disk? Then try again")
        if not whole(tmp, checksum):
            raise RuntimeError("what arrived as a tool for listening and seeing is not the file it has to be, so it was deleted. Try again later")
        count(total)
        put(tmp, dest)
    finally:  # stopped halfway: neither curl nor its part of the file stays
        curl.kill()
        curl.wait()
        tmp.unlink(missing_ok=True)


def whole(file: Path, checksum: str) -> bool:
    """Whether a model is here, letter by letter: a power cut can leave a damaged one, and that is as good as none."""
    if not file.is_file():
        return False
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == checksum


def missing(model_dir: Path) -> list[str]:
    """The files of a speech model that are not here, or damaged. Of one that is not ours we know no checksums: its files only have to be here."""
    if model_dir.name not in MODEL_URLS:
        return [f for f in MODEL_FILES if not (model_dir / f).is_file()]
    return [f for f in MODEL_FILES if not whole(model_dir / f, _checksum(model_dir.name, f))]


def _checksum(asr_model: str, file: str) -> str:
    return MODEL_FILES[file][list(MODEL_URLS).index(asr_model)]


def models_present(models: Path) -> bool:
    """Whether the models that every video needs are here, whatever its language is, at each upload. The speech model, which is big, the
    analysis looks at (`_recognizer`), and the page before (`reel_ir.understands`)."""
    return all(whole(models / file, checksum) for _, file, _, checksum in SMALL)


def download_models(models: Path, asr_model: str) -> None:
    """Fetch the ASR model, the face detector and, but for macOS, the cover's model once (0.7 GB), and again what is damaged of them."""
    models.mkdir(parents=True, exist_ok=True)
    target = models / asr_model
    log.info("step speech 1/%d", 1 + len(SMALL))
    lost = missing(target)
    if not lost:
        log.info("ASR model present: %s", target)
    else:
        if asr_model not in MODEL_URLS:
            raise ValueError(f"Don't know where to download {asr_model}; put it in {target} manually")
        with system.making(models) as d:  # half a model must not pass for one: its files are moved once all are whole
            for file in lost:
                _download(MODEL_URLS[asr_model] + file, Path(d) / file, _checksum(asr_model, file))
            target.mkdir(exist_ok=True)  # not a folder in place of a folder: another program that fetches them too may have put it there now
            for file in lost:
                put(Path(d) / file, target / file)
    for i, (name, file, url, checksum) in enumerate(SMALL, 2):
        log.info("step %s %d/%d", name, i, 1 + len(SMALL))
        if whole(models / file, checksum):
            log.info("%s model present: %s", name, models / file)
        else:
            with system.making(models) as d:  # two programs that fetch it at the same time do not write to the same file
                _download(url, Path(d) / file, checksum)
                put(Path(d) / file, models / file)


def plan_chunks(env: np.ndarray, threshold: float, max_s: float, min_s: float = 3.0) -> list[tuple[float, float]]:
    """Split the whole recording into chunks at the middle of silences.

    Every sample is inside exactly one chunk (nothing is left untranscribed even if the
    energy detector misses soft speech). Parakeet degrades on very long inputs, so chunks
    are capped at max_s; a chunk with no silence long enough is cut at its quietest frame.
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


def _recognizer(model_dir: Path):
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


def _tokens_to_words(tokens: list[str], starts: list[float], durations: list[float],
                     log_probs: list[float], offset: float, out: list[Word]) -> None:
    """Merge SentencePiece tokens ("▁" or leading space = new word) into timed words."""
    cur: dict | None = None

    def flush() -> None:
        if cur is None:
            return
        text = cur["text"].strip()
        if any(ch.isalnum() for ch in text):
            conf = float(np.mean(cur["p"])) if cur["p"] else 1.0
            out.append(Word(i=len(out), text=text, start=round(cur["start"], 3), end=round(cur["end"], 3),
                            conf=round(conf, 3)))
        elif out and text:  # stray punctuation belongs to the previous word
            out[-1].text += text

    for k, tok in enumerate(tokens):
        start = offset + starts[k]
        end = start + max(durations[k] if k < len(durations) else 0.08, 0.04)
        p = math.exp(log_probs[k]) if k < len(log_probs) else 1.0
        new_word = tok.startswith((" ", "▁")) or cur is None
        if not new_word and not any(ch.isalnum() for ch in tok):
            cur["text"] += tok  # punctuation glued to the current word
            continue
        if new_word:
            flush()
            cur = {"text": tok.replace("▁", " "), "start": start, "end": end, "p": [p]}
        else:
            cur["text"] += tok
            cur["end"] = end
            cur["p"].append(p)
    flush()


def transcribe(samples: np.ndarray, sample_rate: int, chunks: list[tuple[float, float]], model_dir: Path,
               count: Callable[[float], None] = lambda seconds: None) -> Transcript:
    """count: told after each chunk how many seconds have been heard."""
    if sample_rate != 16000:
        raise ValueError("ASR expects 16 kHz audio")
    recognizer = _recognizer(model_dir)
    peak = float(np.max(np.abs(samples))) or 1.0
    norm = (samples * (0.9 / peak)).astype(np.float32)  # the model's frontend dislikes quiet input
    words: list[Word] = []
    t0 = time.monotonic()
    for a, b in chunks:
        stream = recognizer.create_stream()
        stream.accept_waveform(sample_rate, norm[int(a * sample_rate): int(b * sample_rate)])
        recognizer.decode_stream(stream)
        r = stream.result
        _tokens_to_words(list(r.tokens), list(r.timestamps), list(getattr(r, "durations", []) or []),
                         list(getattr(r, "ys_log_probs", []) or []), a, words)
        count(b)
    log.info("transcribed %.0fs of audio in %d chunks: %d words in %.0fs",
             len(samples) / sample_rate, len(chunks), len(words), time.monotonic() - t0)
    return Transcript(model=model_dir.name, chunks=[Span(start=round(a, 3), end=round(b, 3)) for a, b in chunks],
                      words=words)
