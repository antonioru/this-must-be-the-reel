"""Input discovery and analysis settings (validated with Pydantic, overridable from TOML)."""

from __future__ import annotations

import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from shared import VIDEO_ENDINGS

SCRIPTS = (".md", ".markdown")  # those that are looked for in input/


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScoringWeights(_Strict):
    """Relative weight of each take-quality criterion (rank_takes.py). Normalised at use."""

    completeness: float = 0.30
    fidelity: float = 0.25
    asr_confidence: float = 0.10
    fluency: float = 0.15
    audio: float = 0.05
    face: float = 0.10
    sharpness: float = 0.05


class FramingSettings(_Strict):
    """Framing of every shot (engine/analysis/framing.py): a static crop at a framing level."""

    # where the midpoint between the eyes lands, as a share of the width
    eye_x: float = Field(0.52, gt=0, lt=1)
    # ... and of the height (the references: 52-65% and 43-45%)
    eye_y: float = Field(0.44, gt=0, lt=1)
    max_zoom: float = Field(2.4, ge=1)  # more zoom means more upscaling, so a softer picture


class Settings(_Strict):
    """Analysis knobs. Defaults suit a single presenter recorded in a quiet room."""

    # script
    non_spoken_headings: list[str] = ["sources", "references", "links", "notes"]
    # speech
    min_pause_s: float = 0.3  # shorter gaps are not reported as pauses
    # silence that starts a new take at a sentence boundary; None = learn it
    take_gap_s: float | None = None
    # used when the recording has too few restarts to learn from, and by write_script.py
    take_gap_fallback_s: float = 1.5
    # review
    review_below: float = 0.6  # boundaries / associations below this confidence are flagged
    # asr
    # None: the one for the recording's language (shared.speech_model)
    asr_model: str | None = None
    asr_max_chunk_s: float = 25.0
    # visual
    analysis_width: int = 270  # frames are analysed at this width (aspect ratio kept)
    face_fps: float = 5.0  # face detection sampling rate
    # take ranking
    scoring: ScoringWeights = Field(default_factory=ScoringWeights)
    # framing of the picked takes
    framing: FramingSettings = Field(default_factory=FramingSettings)


def load_settings(path: Path | None) -> Settings:
    """The settings in a TOML file. Without one, the defaults."""
    if path is None:
        return Settings()
    with path.open("rb") as f:
        return Settings.model_validate(tomllib.load(f))


class Inputs(_Strict):
    """What an analysis starts from."""

    video: Path
    script: Path | None  # None: the analysis makes it from the recording


def _only(paths: list[Path], what: str, where: Path) -> Path:
    if len(paths) == 1:
        return paths[0]
    found = ", ".join(p.name for p in paths) or "none"
    raise ValueError(
        f"Expected exactly one {what} in {where} (found: {found}). Pass it explicitly."
    )


def find_inputs(
    input_dir: Path, video: Path | None = None, script: Path | None = None, no_script: bool = False
) -> Inputs:
    """The raw recording and its Markdown script; explicit paths win over discovery.

    no_script: there is none to find.
    """
    if (video is None or (script is None and not no_script)) and not input_dir.is_dir():
        raise ValueError(f"Input directory not found: {input_dir}")
    files = sorted(p for p in input_dir.iterdir() if p.is_file()) if input_dir.is_dir() else []
    video = video or _only(
        [p for p in files if p.suffix.lower() in VIDEO_ENDINGS], "video", input_dir
    )
    if not no_script:
        script = script or _only(
            [p for p in files if p.suffix.lower() in SCRIPTS], "Markdown script", input_dir
        )
    for p in filter(None, (video, script)):
        if not p.is_file():
            raise ValueError(f"Input file not found: {p}")
    if script and script.stat().st_size == 0:
        raise ValueError(f"Script is empty: {script}")
    return Inputs(video=video.resolve(), script=script and script.resolve())
