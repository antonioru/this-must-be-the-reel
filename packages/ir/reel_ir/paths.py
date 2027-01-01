"""Where things are: the user's folders, the files of a reel, the models, and the desk.

The desk is the folder that Claude and the page share.
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULTS = Path(__file__).resolve().parents[2] / "defaults"  # packages/defaults: the house style
# ponytail: found next to this package in the repo (an editable install); ship it as package data
# if reel_ir is installed elsewhere
ROOT = Path(__file__).resolve().parents[3]  # the repository


def _place(name: str) -> Path:
    """One of the user's folders.

    It is where its own variable says (for tests), or in REEL_HOME (the plugin's: Movies/Reels), or
    in the repository.
    """
    return Path(
        os.environ.get(f"REEL_{name.upper()}_DIR")
        or Path(os.environ.get("REEL_HOME") or ROOT) / name
    ).absolute()


def projects_dir() -> Path:
    """The folder of the projects. It is made when something is first written there."""
    return _place("projects")


def library_dir() -> Path:
    """What the user collects: sfx/, memes/, logos/."""
    return _place("library")


def input_dir() -> Path:
    """Where the recordings go that the page is given."""
    return _place("input")


class Reel:
    """Where each file of a reel is. docs/contracts.md (C2) says what is in them.

    A project has them all in its own folder, `root`. Without a project that is None: the edit and
    the analysis are where the user says, and the rest is beside the edit.
    """

    def __init__(self, root: Path | None, edit: Path, analysis: Path) -> None:
        self.root = root
        self.home = root or edit.parent
        self.script = self.home / "script.md"

        self.edit = edit  # the render reads nothing else
        self.cut = edit / "cut.json"
        self.shots = edit / "shots.json"
        self.color = edit / "color.json"
        self.sound = edit / "sound.json"
        self.overlays = edit / "overlays.json"
        self.sfx = edit / "sfx.json"
        self.faces = edit / "faces.json"

        self.analysis = analysis
        self.result = analysis / "analysis.json"
        self.scenes = analysis / "scenes.json"
        self.transcript = analysis / "transcript.json"
        self.visual = analysis / "visual.json"
        self.voice = analysis / "voice.wav"
        self.made_script = analysis / "script.generated.md"
        self.copy = analysis / "recording.mp4"  # the ordinary one, of a phone's recording
        self.copy_of = analysis / "recording.json"  # and what it was made from
        self.sounds = (analysis if root else analysis.parent) / "sounds.json"

        self.creative = self.home / "creative"
        self.brief = self.creative / "brief.md"
        self.check = self.creative / "check.json"
        self.check_files = self.creative / "check"  # its pictures and sounds
        self.report = self.creative / "report.json"
        self.removed = self.creative / "removed.json"
        self.asks = self.creative / "asks.json"
        self.links = self.creative / "links.json"

        self.cover = self.home / "cover"
        self.cover_settings = self.cover / "cover.json"
        self.cover_picture = self.cover / "cover.jpg"

        self.exports = root / "exports" if root else edit.parent


def models_dir() -> Path:
    """Where downloaded models live (apps/pipeline/models).

    Override with REEL_MODELS_DIR to share them.
    """
    return Path(os.environ.get("REEL_MODELS_DIR", ROOT / "apps/pipeline/models"))


def speech_model(language: str) -> str:
    """The folder in models_dir() of the speech model that understands it.

    English has one of its own, which hears it a little better; the other languages have one
    together, so it is fetched once for them all.
    """
    return f"sherpa-onnx-nemo-parakeet-tdt-0.6b-{'v2' if language == 'en' else 'v3'}-int8"


def understands(language: str) -> bool:
    """Whether that model is here.

    By its largest file, which is put there after the others (reel_pipeline/models.py).
    """
    return (models_dir() / speech_model(language) / "encoder.int8.onnx").is_file()


def desk_dir() -> Path:
    """Where the Claude of the conversation that opened the editor reads and writes.

    It has Claude's requests, the pictures it looks at, and its work on a reel's ideas. The rules
    in SKILL.md name this folder, so that nobody is asked about it: it is the same on every
    computer.
    """
    return Path(os.environ.get("REEL_DESK") or Path.home() / ".this-must-be-the-reel").absolute()


# A work folder of the desk, where a helper of Claude makes the ideas of a reel. `reel creative
# run` lays it out, holds it (system.making) and answers; the server writes there what the helper
# asks and hands in.
WORK = "work-"  # its name begins so
BEGIN = "begin.md"  # what to do: it is there once the folder is laid out
SIGN = "sign"  # what the last request was about
SIGNS = (SIGN, "output/edit/overlays.json", "output/edit/sfx.json")  # what changes as it works
HANDED_IN = "in-{}.json"  # what it hands in for the n-th time, from 0 on
ANSWER = "back-{}.json"  # what the check said of that
