"""What is in the video that `reel render` makes: the zoom of a shot, a sound effect, and the
pictures of a recording that is smaller and shorter than the reel. And what is left of an export
that fails. The recording is made with ffmpeg.
"""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import pytest
from made_up import film, put, scene, shot, write_edit
from test_project import new, reel, scratch
from test_sfx import heard, tone, wav

from engine import ffmpeg
from engine.video import sfx
from engine.video.render import render
from engine.video.timeline import timeline
from shared import Sound, SoundEffect


@pytest.fixture(scope="module")
def video() -> Iterator[Path]:
    """A reel of 2 s with one shot, which zooms from 1 to 1.5. It shows a white square, at first a
    third as wide as the picture. The voice is a tone of 1 s, and an effect of 0.3 s starts at
    1.5 s.
    """
    # its captions are not checked: there is no speech model
    with scratch() as folder, patch.dict(os.environ, REEL_MODELS_DIR=str(folder / "none")):
        clip = folder / "clip.mov"
        ffmpeg.run(
            *("ffmpeg", "-v", "error"),
            *("-f", "lavfi", "-i", "color=black:s=270x480:r=25,drawbox=90:195:90:90:white:fill"),
            *("-f", "lavfi", "-i", "sine=220:r=48000:d=1,apad"),
            *("-t", "2", "-pix_fmt", "yuv420p", str(clip)),
        )
        project = Path(new("--video", clip)["folder"])
        write_edit(project, film(scene("G1", [shot(0, 2, to=1.5)]), source=ffmpeg.probe(clip)))
        (project / "edit/sfx").mkdir()
        wav(project / "edit/sfx/beep.wav", tone(1000, 0.3))
        put(project, SoundEffect(asset="sfx/beep.wav", at=1.5, volume=-10))
        made = reel("render", "--project", project)
        assert made.returncode == 0, made.stderr
        yield project / "exports/reel.mp4"


def decoded(video: Path, *how: str) -> bytes:
    return ffmpeg.run("ffmpeg", "-v", "error", "-i", str(video), *how, "-").stdout


def test_zoom(video: Path) -> None:
    """The shot zooms in from its first frame to its last, slowly at first. It does not jump, and
    the square does not tremble.
    """
    frames = np.frombuffer(decoded(video, "-f", "rawvideo", "-pix_fmt", "gray"), np.uint8)
    square = frames.reshape(50, 1280, 720)[:, 640] > 128  # in the middle row of each frame
    width = square.sum(1)
    assert width[[0, 25, 49]] == pytest.approx([240, 262, 353], abs=2)
    assert all(0 <= step < 9 for step in np.diff(width))
    middle = (square * np.arange(720)).sum(1) / width
    assert np.ptp(middle) < 2


def test_sound_effect(video: Path) -> None:
    """The effect is heard after the voice, at its time, and its volume counts from the voice's."""
    sound = np.frombuffer(decoded(video, *ffmpeg.STEREO), np.float32).reshape(-1, 2)
    voice, effect = pytest.approx((0, 1), abs=0.03), pytest.approx((1.5, 1.8), abs=0.03)
    assert heard(sound[:, 0]) == [voice, effect]
    after = sound[round(1.25 * ffmpeg.RATE) :]
    assert sfx._loudest(after) == pytest.approx(Sound().loudness - 10, abs=0.5)


def test_larger_than_recorded(
    video: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drawn larger than it was recorded, each picture of the recording is graded once, however
    many frames show it. Where the recording ends, its last picture stays.
    """
    cut = film(scene("G1", [shot(0, 3)]), source=ffmpeg.probe(video))  # 1 s longer than it is
    cut.output = (1080, 1920)
    graded, drawn = 0, []  # drawn: how bright each frame is

    def grade(picture: np.ndarray) -> np.ndarray:
        nonlocal graded
        graded += 1
        return 255 - picture  # the white square that grows is black now

    def overlay(picture: np.ndarray, second: float) -> float:
        drawn.append(picture.mean())
        return 0

    monkeypatch.setattr("engine.video.render.grader", lambda color: grade)
    monkeypatch.setenv("REEL_MODELS_DIR", str(tmp_path))  # its captions are not checked
    render(timeline(cut), tmp_path / "reel.mp4", overlay)
    assert graded == 50 and len(drawn) == 75
    assert drawn[10] > drawn[25] > drawn[49] == drawn[74]


def test_fails_midway(video: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An export that fails midway leaves no ffmpeg at work, neither the one that reads the
    recording nor the one that writes the video.
    """
    cut = film(scene("G1", [shot(0, 2)]), source=ffmpeg.probe(video))
    start, started = subprocess.Popen, []

    def popen(*args: Any, **how: Any) -> subprocess.Popen:
        started.append(start(*args, **how))
        return started[-1]

    def overlay(picture: np.ndarray, second: float) -> float:
        if second < 1:
            return 0
        raise ValueError("an overlay that fails")

    monkeypatch.setattr(subprocess, "Popen", popen)
    with pytest.raises(ValueError, match="an overlay that fails") as failed:
        render(timeline(cut), tmp_path / "reel.mp4", overlay)
    # `failed` keeps all that render() had: only render() itself can have ended them
    at_work = [process.args for process in started if process.poll() is None]
    assert failed.tb and len(started) == 2 and not at_work
