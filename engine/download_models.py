"""The models that the analysis and the cover need.

Where they come from, whether they are here and whole, and how they are fetched.
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import subprocess
from pathlib import Path

from shared import os_differences, put, speech_model

from .progress import counter

log = logging.getLogger(__name__)

# the speech model's files as they were when the app was tested with them: its maker replaces those
# of his releases, but a revision stays as it is
MODEL_URLS = {
    name: f"https://huggingface.co/csukuangfj/{name}/resolve/{revision}/"
    for name, revision in (
        (speech_model("en"), "84b478d541cdbf0c296a7ab5f1e20a6f8f998114"),
        (
            speech_model("it"),
            "1b9656b62082e659d631466eedad15e7fa75b2e0",
        ),  # and every other language's
    )
}
MODEL_FILES = {  # each file, and its checksum in each of the two
    "tokens.txt": (
        "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d",
        "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d",
    ),
    "joiner.int8.onnx": (
        "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428",
        "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98",
    ),
    "decoder.int8.onnx": (
        "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41",
        "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5",
    ),
    # 652 MB. The last one, as shared.understands knows by it that all are here
    "encoder.int8.onnx": (
        "92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b",
        "75746d7d8c3c386eb12e4a853f97bc821c577f2635aba078777ed3466c5dfd2f",
    ),
}
YUNET_FILE = "face_detection_yunet_2023mar.onnx"
YUNET_URL = f"https://github.com/opencv/opencv_zoo/raw/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet/{YUNET_FILE}"
YUNET_SUM = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
# who is in a photo, for the cover's cut-out. Not on macOS, which tells it itself (cover._person)
MODNET_FILE = "modnet.onnx"
MODNET_URL = "https://huggingface.co/Xenova/modnet/resolve/fa2fa546052fba4c08921230a26cc69a333fca12/onnx/model.onnx"
MODNET_SUM = "07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9"
# models of one file
SMALL = [("face", YUNET_FILE, YUNET_URL, YUNET_SUM)] + (
    [] if os_differences.MAC else [("person", MODNET_FILE, MODNET_URL, MODNET_SUM)]
)
# where the page reads it, it does that (jobs.ts)
NO_MODELS = "The speech and face models are not on this computer yet. Run: reel download-models"


def _download(url: str, dest: Path, checksum: str) -> None:
    # ponytail: curl, not urllib: python.org builds on macOS ship without CA certificates,
    # while curl uses the system trust store. Add certifi if curl is ever unavailable.
    if shutil.which("curl") is None:
        raise RuntimeError(
            "the program curl is missing on this computer. Install it, then try again"
        )
    tmp = dest.with_name(dest.name + ".part")
    log.info("downloading %s", url)
    # it gives up after a minute without a connection or a byte
    get = ["curl", *os_differences.curl_options(), "--connect-timeout", "60", "--speed-time", "60"]
    head = subprocess.run([*get, "-sIL", url], capture_output=True, text=True).stdout
    # the last one is the file's, after the redirects
    sizes = re.findall(r"(?im)^content-length: *(\d+)", head)
    total = round(int(sizes[-1]) / 1e6) if sizes else 0
    # a small one is there at once
    count = counter("downloaded", total, "MB") if total > 20 else lambda done: None
    curl = subprocess.Popen([*get, "-L", "--fail", "--retry", "3", "-sS", "-o", str(tmp), url])
    try:
        while curl.poll() is None:
            try:
                curl.wait(1)
            except subprocess.TimeoutExpired:
                count(min(tmp.stat().st_size / 1e6, total - 1) if tmp.exists() else 0)
        if curl.returncode:
            raise RuntimeError(
                "a tool for listening and seeing could not be fetched (curl's error "
                f"{curl.returncode}). "
                "Is this computer online, and is there 1 GB free on its disk? Then try again"
            )
        if not whole(tmp, checksum):
            raise RuntimeError(
                "what arrived as a tool for listening and seeing is not the file it has to be, "
                "so it was deleted. Try again later"
            )
        count(total)
        put(tmp, dest)
    finally:  # stopped halfway: neither curl nor its part of the file stays
        curl.kill()
        curl.wait()
        tmp.unlink(missing_ok=True)


def whole(file: Path, checksum: str) -> bool:
    """Whether a model is here, letter by letter.

    A power cut can leave a damaged one, and that is as good as none.
    """
    if not file.is_file():
        return False
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == checksum


def missing(model_dir: Path) -> list[str]:
    """The files of a speech model that are not here, or damaged.

    Of one that is not ours we know no checksums: its files only have to be here.
    """
    if model_dir.name not in MODEL_URLS:
        return [f for f in MODEL_FILES if not (model_dir / f).is_file()]
    return [f for f in MODEL_FILES if not whole(model_dir / f, _checksum(model_dir.name, f))]


def _checksum(asr_model: str, file: str) -> str:
    return MODEL_FILES[file][list(MODEL_URLS).index(asr_model)]


def models_present(models: Path) -> bool:
    """Whether the models that every video needs are here, whatever its language is.

    This is asked at each upload. The speech model, which is big, the analysis looks at
    (transcribe.py), and the page before (`shared.understands`).
    """
    return all(whole(models / file, checksum) for _, file, _, checksum in SMALL)


def download_models(models: Path, asr_model: str) -> None:
    """Fetch the models that are not here, or damaged (0.7 GB in all).

    They are the ASR model, the face detector and, but for macOS, the cover's model.
    """
    models.mkdir(parents=True, exist_ok=True)
    target = models / asr_model
    log.info("step speech 1/%d", 1 + len(SMALL))
    lost = missing(target)
    if not lost:
        log.info("ASR model present: %s", target)
    else:
        if asr_model not in MODEL_URLS:
            raise ValueError(
                f"Don't know where to download {asr_model}; put it in {target} manually"
            )
        # half a model must not pass for one: its files are moved once all are whole
        with os_differences.making(models) as d:
            for file in lost:
                _download(MODEL_URLS[asr_model] + file, Path(d) / file, _checksum(asr_model, file))
            # not a folder in place of a folder: another program that fetches them too may have put
            # it there now
            target.mkdir(exist_ok=True)
            for file in lost:
                put(Path(d) / file, target / file)
    for i, (name, file, url, checksum) in enumerate(SMALL, 2):
        log.info("step %s %d/%d", name, i, 1 + len(SMALL))
        if whole(models / file, checksum):
            log.info("%s model present: %s", name, models / file)
        else:
            # two programs that fetch it at the same time do not write to the same file
            with os_differences.making(models) as d:
                _download(url, Path(d) / file, checksum)
                put(Path(d) / file, models / file)
