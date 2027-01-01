"""The frames that ffmpeg reads from a recording (reel_pipeline/media.py), with a stand-in for it
that has messages, as the real one has for a damaged recording.
"""

import subprocess
import sys
from pathlib import Path
from threading import Thread

import pytest
from reel_pipeline import media


def stand_in(monkeypatch, messages: int, code: int) -> None:
    """ffmpeg writes so many characters of messages and three frames, and ends with this code."""
    does = (
        f"import sys; sys.stderr.write('x' * {messages} + 'the end'); "
        f"sys.stdout.buffer.write(bytes(3 * 8 * 8 * 3)); sys.exit({code})"
    )
    start = subprocess.Popen
    monkeypatch.setattr(
        subprocess, "Popen", lambda cmd, **kw: start([sys.executable, "-c", does], **kw)
    )


def test_frames_with_many_messages(monkeypatch) -> None:
    """All frames come, also where ffmpeg has more messages than a pipe holds. The analysis of a
    damaged recording waited for ever.
    """
    stand_in(monkeypatch, 200_000, 0)
    frames = []
    reading = Thread(
        target=lambda: frames.extend(media.iter_frames(Path("x.mov"), (8, 8))), daemon=True
    )
    reading.start()
    reading.join(20)
    assert [f.shape for f in frames] == [(8, 8, 3)] * 3


def test_frames_that_fail(monkeypatch) -> None:
    """Where ffmpeg fails, the error has what it said last."""
    stand_in(monkeypatch, 3000, 1)
    with pytest.raises(RuntimeError, match="^ffmpeg frame decode failed: x{1993}the end$"):
        list(media.iter_frames(Path("x.mov"), (8, 8)))
