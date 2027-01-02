"""The takes that the page offers for each scene, with their planned shots.

They are in analysis/scenes.json, which engine/analysis/scenes.py writes.
"""

from __future__ import annotations

from typing import Literal, Self

from pydantic import Field, model_validator

from .analysis import Source
from .base import SCHEMA_VERSION, Model
from .sound import Sound

Level = Literal["medium", "close", "tight", "ecu"]  # framing by the face's width on screen
CutKind = Literal["start", "pause", "split", "beat"]


class Crop(Model):
    """What the screen shows of the source frame.

    It is the largest window of the output's aspect ratio, shrunk by `zoom` (>= 1) and centred at
    (x, y), in fractions of the source width and height.
    """

    zoom: float = Field(ge=1)
    x: float
    y: float


class Stretch(Model):
    """A stretch of the recording that is not empty: its end is after its start."""

    start: float  # source seconds
    end: float

    @model_validator(mode="after")
    def _lasts(self) -> Self:
        if self.end <= self.start:
            raise ValueError(
                f"end ({self.end}) must be after start ({self.start}): seconds of the recording"
            )
        return self


class PlannedShot(Stretch):
    """One picture between two cuts: a stretch of a take under one framing.

    The framing comes from engine/analysis/framing.py, or is your own (see Shots).
    """

    # the cut that opens it: the take's start, a shortened pause, a split of a long shot, an
    # emphasis beat
    cut: CutKind
    level: Level
    crop: Crop  # static for the whole shot ...
    # ... unless this is set: a digital zoom from `crop` to it, see zoom_at
    crop_end: Crop | None = None
    zoom_from: float | None = None  # source time the zoom starts; it ends with the shot
    note: str = ""


def runs(shots: list[PlannedShot]) -> list[tuple[float, float]]:
    """A take's clips: the spans its shots cover without a gap.

    There is a gap where a long pause was shortened.
    """
    out: list[list[float]] = []
    for p in shots:
        if out and out[-1][1] == p.start:
            out[-1][1] = p.end
        else:
            out.append([p.start, p.end])
    return [(a, b) for a, b in out]


def zoom_at(crop: Crop, end: Crop, u: float) -> Crop:
    """The crop a share u (0..1) of the way through a digital zoom.

    The window's size and centre move together on an ease-in curve (u squared): the zoom creeps in
    and speeds up into the cut, and the point it closes in on (the eyes) stays where it is on
    screen.
    """
    e = min(1.0, max(0.0, u)) ** 2
    return Crop(
        zoom=1 / (1 / crop.zoom + (1 / end.zoom - 1 / crop.zoom) * e),
        x=crop.x + (end.x - crop.x) * e,
        y=crop.y + (end.y - crop.y) * e,
    )


class CaptionWord(Model):
    """One word of the captions (engine/analysis/caption_words.py), timed on the voice.

    It is spelled as the script writes it (as heard, when it was said off-script).
    """

    text: str
    start: float  # source seconds: where its sound starts and ends on the waveform
    end: float
    # what the transcription heard, when it heard another word: worth a listen
    heard: str | None = None


class SceneTake(Model):
    """One take's attempt at one scene: the part of the take that plays for the scene."""

    take: str
    start: float  # source seconds
    end: float
    text: str  # as recognised
    coverage: float  # share of the scene's script that was said
    fidelity: float  # wording match with the script
    score: float  # preliminary ranking (engine/analysis/rank_takes.py)
    rank: int
    criteria: dict[str, float] = {}
    # syllables per second of the clips (the take with its long pauses shortened), at 1x
    pace: float
    # automatic playback speed, bringing the pace to Scenes.pace_target (1..Scenes.max_speed)
    speed: float
    # source spans that play, in order: long pauses shortened at word boundaries
    clips: list[tuple[float, float]]
    # how the clips are cut and framed; together they cover the clips exactly
    shots: list[PlannedShot]
    words: list[CaptionWord] = []  # what it says, for the captions, in order
    flags: list[str] = []
    reason: str | None = None  # why it was left out of the scene's takes


class Scene(Model):
    """A passage of the script (a take group in analysis.json) and the attempts at it."""

    id: str
    paragraphs: list[str]
    sentences: list[str]
    script_text: str
    auto: str  # the automatic pick: the top-ranked of the usable takes that leave out the least
    takes: list[SceneTake]  # usable attempts, in recording order
    excluded: list[SceneTake]  # false starts and incomplete attempts, kept for reference
    flags: list[str] = []


class Scenes(Model):
    """Every scene of the reel with its takes: analysis/scenes.json."""

    schema_version: str = SCHEMA_VERSION
    generated_at: str
    analysis: str  # every take, word and boundary, with the evidence behind them
    source: Source
    output: tuple[int, int]  # width, height of the edit; the crops keep this aspect ratio
    # where a shot's framing puts the midpoint between the eyes (shares of the output)
    eye_target: tuple[float, float]
    # syllables per second every scene is brought towards, as far as max_speed allows
    pace_target: float
    max_speed: float  # fastest playback allowed, inclusive
    scenes: list[Scene]  # in script order
    # the analysis's proposal: a new edit's sound.json starts as this
    sound: Sound = Field(default_factory=Sound)
