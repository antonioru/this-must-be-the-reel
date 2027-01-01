"""A reel made in the page: projects/<slug>/project.json."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from .base import SCHEMA_VERSION, Model, save

VIDEO_ENDINGS = (".mov", ".mp4", ".m4v", ".mkv")
SCRIPT_ENDINGS = (".md", ".markdown", ".txt", ".srt", ".vtt")
# What can be wrong with a recording or a script, by code: the sentences of docs/ux.md ("Errors")
PROBLEMS = {
    "no_file": "There is no file at {path}.",
    "not_video": "{name} is not a video that can be opened here. A MOV or MP4 file works best.",
    "no_picture": "{name} has no picture, only sound.",
    "no_sound": "{name} has no sound. The takes are found by what you say, so it needs one.",
    "no_ffmpeg": (
        "The tool that reads videos is missing. Ask Claude to open the editor again: that "
        "fetches it."
    ),
    "no_room": "Not enough room on the disk: {free} free, about {needed} needed.",
    "not_readable": (
        "This computer did not let the app open {name}. Ask Claude to help you allow it."
    ),
    "bad_script": "There are no spoken words in {name}.",
    "script_type": "{name} is not a .md, .txt, .srt or .vtt file.",
    "recording_moved": "The recording is not where it was: {path}. Put it back there to go on.",
    "recording_changed": (
        "The recording at {path} is not the one this video was made from. Put the original back, "
        "or start again with this one."
    ),
}

# a project's folder name, of at most 60 characters: any other folder is not a reel
SLUG = "[a-z0-9]+(-[a-z0-9]+)*"
# The languages that a video can be in, as ISO 639-1 has them: those of the second speech model
# (speech_model)
Language = Literal[
    "en",
    "bg",
    "cs",
    "da",
    "de",
    "el",
    "es",
    "et",
    "fi",
    "fr",
    "hr",
    "hu",
    "it",
    "lt",
    "lv",
    "mt",
    "nl",
    "pl",
    "pt",
    "ro",
    "ru",
    "sk",
    "sl",
    "sv",
    "uk",
]


class Recording(Model):
    """The recording a project was made from. It is read where it is, never copied or changed."""

    path: str  # absolute, resolved
    size_bytes: int
    mtime: float
    duration_s: float
    width: int
    height: int
    fps: float


class Project(Model):
    """A reel made in the page (projects/<slug>/project.json).

    `reel new` writes it; after that only the server does.
    """

    schema_version: str = SCHEMA_VERSION
    slug: str = Field(pattern=f"^{SLUG}$", max_length=60)
    name: str = Field(min_length=1, max_length=80)  # what the page shows
    made_at: str  # ISO, UTC
    recording: Recording
    # None: the analysis writes analysis/script.generated.md and uses it, and nobody has confirmed
    # it yet
    script: Literal["script.md"] | None = None
    language: Language = "en"  # what is spoken in it
    # the user has said so, when asked: the analysis doubts it no more (reel_pipeline/language.py,
    # `doubt`)
    language_sure: bool = False
    # the last time the page saved the cut: opens Creative and Export
    scenes_saved_at: str | None = None

    @classmethod
    def load(cls, folder: Path) -> Project:
        """Read the reel's project.json.

        Raises ValueError, with the name of the folder, when there is none or it cannot be read.
        """
        f = folder / "project.json"
        try:
            return cls.model_validate_json(f.read_text())
        except (FileNotFoundError, NotADirectoryError):
            raise ValueError(f"{folder} is not a reel: it has no project.json") from None
        except ValueError as e:
            raise ValueError(f"{f}: {e}") from None

    def save(self, folder: Path) -> None:
        """Write it into the reel's folder."""
        save(folder / "project.json", self)

    def problem(self) -> tuple[str, str] | None:
        """What is wrong with the recording, as (code, text), both as docs/ux.md has them.

        Another mtime alone is nothing wrong: a copy that was put back has one.
        """
        f = Path(self.recording.path)
        if not f.is_file():
            code = "recording_moved"
        elif f.stat().st_size != self.recording.size_bytes:
            code = "recording_changed"
        else:
            return None
        return code, PROBLEMS[code].format(path=f)
