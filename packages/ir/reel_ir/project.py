"""A reel made in the page: projects/<slug>/project.json."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from .base import SCHEMA_VERSION, Model, save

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
            return (
                "recording_moved",
                f"The recording is not where it was: {f}. Put it back there to go on.",
            )
        if f.stat().st_size != self.recording.size_bytes:
            return "recording_changed", (
                f"The recording at {f} is not the one this video was made from. Put the original "
                "back, or "
                "start again with this one."
            )
        return None
