"""Where things are: the user's folders, the models, and the desk.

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
