"""What is in the video that `reel render` makes: the zoom of a shot, and a sound effect. The
recording is made with ffmpeg.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from made_up import film, put, scene, shot, write_edit
from test_project import new, reel, scratch
from test_sfx import heard, tone, wav

from engine import ffmpeg
from engine.video import render, sfx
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
    sound = np.frombuffer(decoded(video, *render.STEREO), np.float32).reshape(-1, 2)
    voice, effect = pytest.approx((0, 1), abs=0.03), pytest.approx((1.5, 1.8), abs=0.03)
    assert heard(sound[:, 0]) == [voice, effect]
    after = sound[round(1.25 * render.RATE) :]
    assert sfx._loudest(after) == pytest.approx(Sound().loudness - 10, abs=0.5)
