"""The formats of the files the apps exchange, as Pydantic models, shared by apps/pipeline and apps/ui:

output/analysis/  what the analysis found and offers: analysis.json (Analysis), scenes.json (Scenes)
output/edit/      the edit, the only thing the render reads: cut.json (Cut), your own cuts and shots over it in
                  shots.json (Shots, with_own_shots), color.json (Color), sound.json (Sound),
                  overlays.json (Overlays) and, to place those by the head, faces.json (Faces), and sfx.json
                  (SoundEffects)
projects/<slug>/  a reel made in the page: its project.json (Project), the two folders above (analysis/, edit/) and
                  creative/, what the creative analysis did: check.json (Check), report.json (Report),
                  removed.json (Removed), asks.json (a list of Ask), links.json (Links), and cover/, the still for its post: cover.json (Cover)

with where these are (ROOT, projects_dir, library_dir, desk_dir), the name of an entry of overlays.json or sfx.json in every
file and route (entry_key), the memes that other reels already use (memes_used), the rules of a valid cut (select, save), the house look new edits start from (house_look:
packages/defaults/color.json), the colour correction's curves (color_tables), the skin smoothing's tables
(skin_tables) and the sound's ffmpeg filters (sound_filters).

Times are seconds from the start of the source; frames are source frame indices; index
ranges are inclusive (first, last). Nothing is discarded: every spoken word, every take
(false starts included) and every boundary is kept with the evidence behind it, so later
stages can revisit any decision.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import math
import os
import re
import time
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

log = logging.getLogger(__name__)

SCHEMA_VERSION = "3.0"
DEFAULTS = Path(__file__).resolve().parents[2] / "defaults"  # packages/defaults: the house style
# ponytail: found next to this package in the repo (an editable install); ship it as package data if reel_ir is installed elsewhere
ROOT = Path(__file__).resolve().parents[3]  # the repository
SLUG = "[a-z0-9]+(-[a-z0-9]+)*"  # a project's folder name, of at most 60 characters: any other folder is not a reel

Range = tuple[int, int]
# The languages that a video can be in, as ISO 639-1 has them: those of the second speech model (speech_model)
Language = Literal["en", "bg", "cs", "da", "de", "el", "es", "et", "fi", "fr", "hr", "hu", "it", "lt", "lv", "mt", "nl", "pl", "pt",
                   "ro", "ru", "sk", "sl", "sv", "uk"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- where things are ----------


def _place(name: str) -> Path:
    """One of the user's folders: where its own variable says (for tests), or in REEL_HOME (the plugin's: Movies/Reels), or in the repository."""
    return Path(os.environ.get(f"REEL_{name.upper()}_DIR") or Path(os.environ.get("REEL_HOME") or ROOT) / name).absolute()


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
    """Where downloaded models live (apps/pipeline/models). Override with REEL_MODELS_DIR to share them."""
    return Path(os.environ.get("REEL_MODELS_DIR", ROOT / "apps/pipeline/models"))


def speech_model(language: str) -> str:
    """The folder in models_dir() of the speech model that understands it. English has one of its own, which hears it a little better;
    the other languages have one together, so it is fetched once for them all."""
    return f"sherpa-onnx-nemo-parakeet-tdt-0.6b-{'v2' if language == 'en' else 'v3'}-int8"


def understands(language: str) -> bool:
    """Whether that model is here. By its largest file, which is put there after the others (reel_pipeline/asr.py)."""
    return (models_dir() / speech_model(language) / "encoder.int8.onnx").is_file()


def desk_dir() -> Path:
    """Where the Claude of the conversation that opened the editor reads and writes: its requests, the pictures it looks at, and its work on a
    reel's ideas. The rules in SKILL.md name this folder, so that nobody is asked about it: it is the same on every computer."""
    return Path(os.environ.get("REEL_DESK") or Path.home() / ".this-must-be-the-reel").absolute()


# ---------- a project ----------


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
    """A reel made in the page (projects/<slug>/project.json). `reel new` writes it; after that only the server does."""

    schema_version: str = SCHEMA_VERSION
    slug: str = Field(pattern=f"^{SLUG}$", max_length=60)
    name: str = Field(min_length=1, max_length=80)  # what the page shows
    made_at: str  # ISO, UTC
    recording: Recording
    # None: the analysis writes analysis/script.generated.md and uses it, and nobody has confirmed it yet
    script: Literal["script.md"] | None = None
    language: Language = "en"  # what is spoken in it
    language_sure: bool = False  # the user has said so, when asked: the analysis doubts it no more (reel_pipeline/language.py, `doubt`)
    scenes_saved_at: str | None = None  # the last time the page saved the cut: opens Creative and Export

    @classmethod
    def load(cls, folder: Path) -> Project:
        f = folder / "project.json"
        try:
            return cls.model_validate_json(f.read_text())
        except (FileNotFoundError, NotADirectoryError):
            raise ValueError(f"{folder} is not a reel: it has no project.json") from None
        except ValueError as e:
            raise ValueError(f"{f}: {e}") from None

    def save(self, folder: Path) -> None:
        save(folder / "project.json", self)

    def problem(self) -> tuple[str, str] | None:
        """What is wrong with the recording, as (code, text), both as roadmap/ux.md has them. Another mtime alone is
        nothing wrong: a copy that was put back has one."""
        f = Path(self.recording.path)
        if not f.is_file():
            return "recording_moved", f"The recording is not where it was: {f}. Put it back there to go on."
        if f.stat().st_size != self.recording.size_bytes:
            return "recording_changed", (f"The recording at {f} is not the one this video was made from. Put the original back, or "
                                         "start again with this one.")
        return None


# ---------- source & signals ----------


class Source(Model):
    path: str
    size_bytes: int
    mtime: float
    duration_s: float
    fps: float
    frame_count: int
    width: int
    height: int
    video_codec: str
    pix_fmt: str | None = None
    audio_codec: str | None = None
    audio_sample_rate: int | None = None
    audio_channels: int | None = None
    encoder: str | None = None
    creation_time: str | None = None

    def frame_at(self, t: float) -> int:
        return max(0, min(self.frame_count - 1, int(round(t * self.fps))))


class Span(Model):
    start: float
    end: float


class AudioAnalysis(Model):
    sample_rate: int
    hop_s: float
    noise_floor_db: float
    speech_level_db: float
    speech_threshold_db: float
    peak_db: float
    clipped_samples: int
    voiced: list[Span]  # energy above the speech threshold, gaps < min_pause merged
    silences: list[Span]  # gaps >= min_pause between voiced regions


class Word(Model):
    i: int
    text: str  # as recognised (with punctuation)
    start: float
    end: float
    conf: float  # 0..1, mean token probability


class Transcript(Model):
    model: str
    chunks: list[Span]
    words: list[Word]


class FaceSample(Model):
    t: float
    found: bool
    score: float = 0.0
    cx: float = 0.0  # face box centre / size, normalised to the frame
    cy: float = 0.0
    w: float = 0.0
    h: float = 0.0
    ex: float = 0.0  # midpoint between the eyes, normalised to the frame
    ey: float = 0.0
    yaw: float = 0.0  # -1..1 from eye/nose landmark asymmetry (0 = facing camera)
    sharpness: float = 0.0  # variance of the Laplacian inside the face box


class Shot(Model):
    id: str
    start: float
    end: float
    start_frame: int
    end_frame: int  # exclusive


class VisualAnalysis(Model):
    analysis_size: tuple[int, int]
    shot_detector: str
    shots: list[Shot]
    faces: list[FaceSample]
    motion: list[float]  # per source frame: mean |luma diff| to the previous frame (0..255)
    brightness: list[float]  # per source frame: mean luma (0..255)


# ---------- script ----------


class ScriptSentence(Model):
    id: str  # "P2.S1"
    paragraph: str
    text: str
    tokens: Range  # into Script.tokens


class ScriptParagraph(Model):
    id: str  # "P2"
    section: str | None
    text: str
    sentences: list[str]
    tokens: Range


class Script(Model):
    path: str
    tokens: list[str]  # normalised words of everything meant to be spoken
    raw: list[str]  # per token: the Markdown word it starts ("" for the rest of a split word)
    breaks: list[int]  # per token: break before it (0 none, 1 phrase, 2 sentence, 3 paragraph)
    paragraphs: list[ScriptParagraph]
    sentences: list[ScriptSentence]


# ---------- detection ----------


Op = Literal["match", "near", "sub", "ins", "off"]


class AlignedToken(Model):
    token: str  # normalised spoken token
    word: int  # Transcript.words index it came from
    word_to: int | None = None  # set when the token spans two words ("Chat GPT" -> chatgpt)
    op: Op
    script_token: int | None  # aligned script token (for "ins": the one it follows)
    run: int | None  # contiguous forward pass through the script it belongs to
    take: str | None = None  # take containing it (off-script words inside a take included)


class SpeechSegment(Model):
    id: str
    start: float
    end: float
    words: Range
    text: str


class TakeMetrics(Model):
    duration_s: float
    words: int
    words_per_s: float
    coverage: float  # share of the touched sentences' script tokens that were said
    fidelity: float  # aligned tokens that match the script (ASR slips count half)
    matched: int
    near: int
    substituted: int
    inserted: int
    deleted: int
    fillers: int
    asr_conf_mean: float
    asr_conf_min: float
    longest_pause_s: float
    interruptions: int  # off-script speech inside the take
    repairs: int  # in-take restarts of a word or phrase ("I this... this time")
    level_db: float | None = None
    snr_db: float | None = None
    face_found: float | None = None  # share of sampled frames with a face
    face_cx: float | None = None
    face_cy: float | None = None
    face_size: float | None = None
    face_shift: float | None = None  # std of the face centre (normalised)
    face_yaw: float | None = None  # mean |yaw|
    sharpness: float | None = None
    motion: float | None = None


TakeKind = Literal["complete", "partial", "false_start"]


class TakeSegment(Model):
    """Where one script sentence is realised inside a take."""

    sentence: str
    start: float
    end: float
    words: Range
    coverage: float


class Take(Model):
    id: str
    kind: TakeKind
    start: float  # refined on the waveform
    end: float
    asr_start: float  # first/last word times as recognised
    asr_end: float
    start_frame: int
    end_frame: int
    words: Range
    script_tokens: Range
    groups: list[str]
    paragraphs: list[str]
    segments: list[TakeSegment]
    text: str
    metrics: TakeMetrics
    flags: list[str] = []


class Candidate(Model):
    """One take's realisation of one script sentence: what take selection chooses between."""

    take: str
    start: float
    end: float
    words: Range
    text: str
    coverage: float
    fidelity: float
    criteria: dict[str, float] = {}  # 0..1 per scoring criterion (reel/scoring.py)
    score: float = 0.0
    rank: int = 0
    flags: list[str] = []


class TakeGroup(Model):
    """All attempts at one passage of the script: a repeated-take group.

    Passages come from the recording, not from the Markdown: they are the script ranges the
    presenter actually attempted again and again (a paragraph, half a sentence, ...).
    """

    id: str
    script_tokens: Range
    paragraphs: list[str]
    sentences: list[str]
    script_text: str
    candidates: list[Candidate]  # chronological
    best: str | None  # take id of the preliminary top candidate
    margin: float | None  # score gap to the runner-up
    flags: list[str] = []


BoundaryKind = Literal["shot", "take", "speech", "script"]


class Boundary(Model):
    kind: BoundaryKind
    subtype: str
    start: float  # the gap between the two sides (start == end for an instantaneous cut)
    end: float
    frame: int  # suggested cut frame
    confidence: float
    before: str | None = None
    after: str | None = None
    evidence: dict[str, float | int | str | bool | None] = {}
    needs_review: bool = False


class OffScript(Model):
    start: float
    end: float
    words: Range
    text: str
    conf: float
    inside: str | None = None  # take id when it interrupts a take


class ReviewItem(Model):
    ref: str
    time: float
    reason: str


class Analysis(Model):
    schema_version: str = SCHEMA_VERSION
    generated_at: str
    tool_version: str
    source: Source
    settings: dict
    script: Script
    audio: AudioAnalysis
    transcript: Transcript
    shots: list[Shot]
    speech_segments: list[SpeechSegment]
    alignment: list[AlignedToken]
    take_gap_s: float
    take_gap_source: str
    takes: list[Take]
    groups: list[TakeGroup]
    boundaries: list[Boundary]
    off_script: list[OffScript]
    review: list[ReviewItem]



# ---------- scenes (reel_pipeline/scenes.py): the takes the page offers, and the cut ----------


Level = Literal["medium", "close", "tight", "ecu"]  # framing by the face's width on screen
CutKind = Literal["start", "pause", "split", "beat"]


class Crop(Model):
    """What the screen shows of the source frame: the largest window of the output's aspect ratio,
    shrunk by `zoom` (>= 1) and centred at (x, y), in fractions of the source width and height."""

    zoom: float = Field(ge=1)
    x: float
    y: float


class _Stretch(Model):
    start: float  # source seconds
    end: float

    @model_validator(mode="after")
    def _lasts(self):
        if self.end <= self.start:
            raise ValueError(f"end ({self.end}) must be after start ({self.start}): seconds of the recording")
        return self


class PlannedShot(_Stretch):
    """One picture between two cuts: a stretch of a take under one framing (reel_pipeline/framing.py, or your own, see
    Shots)."""

    cut: CutKind  # the cut that opens it: the take's start, a shortened pause, a split of a long shot, an emphasis beat
    level: Level
    crop: Crop  # static for the whole shot ...
    crop_end: Crop | None = None  # ... unless this is set: a digital zoom from `crop` to it, see zoom_at
    zoom_from: float | None = None  # source time the zoom starts; it ends with the shot
    note: str = ""


def runs(shots: list[PlannedShot]) -> list[tuple[float, float]]:
    """A take's clips: the spans its shots cover without a gap (a long pause was shortened between two)."""
    out: list[list[float]] = []
    for p in shots:
        if out and out[-1][1] == p.start:
            out[-1][1] = p.end
        else:
            out.append([p.start, p.end])
    return [(a, b) for a, b in out]


def zoom_at(crop: Crop, end: Crop, u: float) -> Crop:
    """The crop a share u (0..1) of the way through a digital zoom. The window's size and centre move
    together on an ease-in curve (u squared): the zoom creeps in and speeds up into the cut, and the
    point it closes in on (the eyes) stays where it is on screen."""
    e = min(1.0, max(0.0, u)) ** 2
    return Crop(zoom=1 / (1 / crop.zoom + (1 / end.zoom - 1 / crop.zoom) * e),
                x=crop.x + (end.x - crop.x) * e, y=crop.y + (end.y - crop.y) * e)


class CaptionWord(Model):
    """One word of the captions (reel_pipeline/captions.py): spelled as the script writes it (as heard, when it was
    said off-script), timed on the voice."""

    text: str
    start: float  # source seconds: where its sound starts and ends on the waveform
    end: float
    heard: str | None = None  # what the transcription heard, when it heard another word: worth a listen


class SceneTake(Model):
    """One take's attempt at one scene: the part of the take that plays for the scene."""

    take: str
    start: float  # source seconds
    end: float
    text: str  # as recognised
    coverage: float  # share of the scene's script that was said
    fidelity: float  # wording match with the script
    score: float  # preliminary ranking (reel/scoring.py)
    rank: int
    criteria: dict[str, float] = {}
    pace: float  # syllables per second of the clips (the take with its long pauses shortened), at 1x
    speed: float  # automatic playback speed, bringing the pace to Scenes.pace_target (1..Scenes.max_speed)
    clips: list[tuple[float, float]]  # source spans that play, in order: long pauses shortened at word boundaries
    shots: list[PlannedShot]  # how the clips are cut and framed; together they cover the clips exactly
    words: list[CaptionWord] = []  # what it says, for the captions, in order
    flags: list[str] = []
    reason: str | None = None  # why it was left out of the scene's takes


class Scene(Model):
    """A passage of the script (a take group in analysis.json) and the attempts at it."""

    id: str
    paragraphs: list[str]
    sentences: list[str]
    script_text: str
    auto: str  # the automatic pick: the top-ranked usable take
    takes: list[SceneTake]  # usable attempts, in recording order
    excluded: list[SceneTake]  # false starts and incomplete attempts, kept for reference
    flags: list[str] = []


class Scenes(Model):
    schema_version: str = SCHEMA_VERSION
    generated_at: str
    analysis: str  # every take, word and boundary, with the evidence behind them
    source: Source
    output: tuple[int, int]  # width, height of the edit; the crops keep this aspect ratio
    eye_target: tuple[float, float]  # where a shot's framing puts the midpoint between the eyes (shares of the output)
    pace_target: float  # syllables per second every scene is brought towards, as far as max_speed allows
    max_speed: float  # fastest playback allowed, inclusive
    scenes: list[Scene]  # in script order
    sound: Sound = Field(default_factory=lambda: Sound())  # the analysis's proposal: a new edit's sound.json starts as this


class CutScene(Model):
    """One scene of the reel: the take that plays, how fast, its shots and its captions."""

    scene: str
    take: str
    start: float  # the take as the analysis found it (scenes.json): how a new analysis recognises it
    end: float
    by: Literal["auto", "user"]  # auto: the analysis's pick, which a new analysis may change
    speed: float  # playback speed of the scene, 1..Scenes.max_speed
    speed_by: Literal["auto", "user"] = "auto"
    shots: list[PlannedShot]  # what plays, in order: source spans, cuts and framing (zooms too), as planned for the take
    words: list[CaptionWord] = []  # the take's words, for the captions (the render keeps those its shots play)
    # shots and words are automatic: a new analysis or a save from the page copies them from the take again, over a hand
    # edit here. A cut or a shot of your own goes in shots.json (Shots); a wrong caption is corrected in the script, or, where
    # the script has no word for it, respelled there too (Shots.spelled; see apps/pipeline/README.md)


class Cut(Model):
    """The cut of the reel (output/edit/cut.json): which take of each scene plays, how fast, how each
    of its shots is cut and framed, and its words for the captions. Shots that touch play as one clip; between
    clips, time is cut (a long pause shortened). With color.json and sound.json, everything the render reads."""

    schema_version: str = SCHEMA_VERSION
    source: Source  # the recording the shots come from
    output: tuple[int, int]  # width, height of the reel; the crops keep this aspect ratio
    analysed_at: str  # when the analysis the takes were picked from was made (its scenes.json)
    saved_at: str
    scenes: list[CutScene]  # in script order


class LeftOut(_Stretch):
    """A stretch of the recording that the reel does not play."""

    note: str = ""


class Played(_Stretch):
    """A stretch of the recording that plays, whatever is planned."""

    words: list[CaptionWord] = []  # what is said in it, for the captions; only an edge's count, outside its take's planned time


class Smoothness(Model):
    """How calm the picture and the rhythm are, against what is planned: 1, 1 and 0 are as planned."""

    closeups: float = Field(1, ge=0, le=1.5)  # how much closer the closer shots come; 0: all of a take as wide as its widest
    zooms: float = Field(1, ge=0, le=2)  # how far the slow zooms go; 0: none
    pauses: float = Field(0, ge=-0.1, le=0.5)  # seconds more (or less) that each shortened pause keeps


class Spelled(Model):
    """A caption that reads another way than the analysis worked it out."""

    wrong: str  # as the captions write it: a word, or a few in a row
    right: str  # as they are to read


class Shots(Model):
    """What you cut out and framed yourself (output/edit/shots.json), over what is planned (with_own_shots). It is yours
    or an agent's to write (apps/pipeline/README.md shows how), or the page's. The analysis and the choice of the takes never
    change this file, so it outlasts both, and another take in between."""

    schema_version: str = SCHEMA_VERSION
    cuts: list[LeftOut] = []  # left out of the reel, on top of the pauses the plan shortens
    shots: list[PlannedShot] = []  # each shows in place of what is planned there; where two overlap, the later one
    # from where to where a take plays: a scene made longer or shorter at its ends. An edge is the take's whose planned time it is
    # about (_whose), so it holds when another take was picked in between
    edges: list[Played] = []
    keeps: list[Played] = []  # what plays of the pauses that the plan shortens inside a take
    smoothness: Smoothness = Field(default_factory=Smoothness)  # of what is planned: your own shots stay as they are
    # captions of your own (respelled): for words that the transcription heard wrong and the analysis did not pair with the
    # script's, so that they are captioned as heard. A word that the script itself writes wrong is corrected in the script
    spelled: list[Spelled] = []


# ---------- the rules of a cut: the pipeline writes the automatic choices, the ui the user's ----------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def select(sc: Scenes, picks: dict[str, str], speeds: dict[str, float] | None = None) -> Cut:
    """The cut for {scene id: take id} (and the user's {scene id: speed}): each picked take with its shots as
    the analysis planned them. Every scene needs exactly one take of its own, and speeds stay within
    1..sc.max_speed."""
    speeds = speeds or {}
    ids = [s.id for s in sc.scenes]
    if set(picks) != set(ids) or not set(speeds) <= set(ids):
        raise ValueError(f"need one pick per scene; missing {sorted(set(ids) - set(picks))}, "
                         f"unknown {sorted((set(picks) | set(speeds)) - set(ids))}")
    rows = []
    for s in sc.scenes:
        t = next((t for t in s.takes + s.excluded if t.take == picks[s.id]), None)
        if t is None:
            raise ValueError(f"scene {s.id} has no take {picks[s.id]}")
        v = speeds.get(s.id, t.speed)
        if not 1.0 <= v <= sc.max_speed:  # checked before rounding: 1.201 is over 1.2, not 1.2
            raise ValueError(f"scene {s.id}: speed {v} is outside 1-{sc.max_speed}")
        v = round(v, 2)
        rows.append(CutScene(scene=s.id, take=t.take, start=t.start, end=t.end,
                             by="auto" if t.take == s.auto else "user",
                             speed=v, speed_by="auto" if abs(v - t.speed) < 0.005 else "user", shots=t.shots,
                             words=t.words))
    return Cut(source=sc.source, output=sc.output, analysed_at=sc.generated_at, saved_at=_now(), scenes=rows)


# ---------- your own cuts and shots, over the planned ones ----------

SNAP_S = 0.1  # a shot shorter than this is a sliver: none is left between a planned cut and an edge of yours near it


def _part(s: PlannedShot, start: float, end: float, cut: CutKind) -> PlannedShot:
    """A shot from start to end only, as it looks then: a zoom is cut short, or joined midway, not hurried."""
    z = s.start if s.zoom_from is None else s.zoom_from
    to = zoom_at(s.crop, s.crop_end, (end - z) / max(1e-6, s.end - z)) if s.crop_end and end > z else None
    return s.model_copy(update=dict(start=start, end=end, cut=cut, crop_end=to, zoom_from=z if to else None))


def _over(shots: list[PlannedShot], own: PlannedShot) -> list[PlannedShot]:
    """A take's shots, with `own` in place of what they show during it. Time that was cut out stays out: over a
    shortened pause, `own` plays on both sides."""
    edges = [t for s in shots for t in (s.start, s.end)]
    a, b = (min((e for e in edges if abs(e - t) < SNAP_S), key=lambda e: abs(e - t), default=t)
            for t in (own.start, own.end))
    if a == b:  # too short to move: as written
        a, b = own.start, own.end
    out: list[PlannedShot] = []
    spans: list[list[float]] = []  # what `own` covers: one span in each clip
    for s in shots:
        x, y = max(a, s.start), min(b, s.end)
        if x >= y:
            out.append(s)
            continue
        if s.start < x:
            out.append(_part(s, s.start, x, s.cut))
        if y < s.end:
            out.append(_part(s, y, s.end, "split"))
        if spans and spans[-1][1] == x:
            spans[-1][1] = y
        else:
            spans.append([x, y])
    out += [_part(own, x, y, "pause" if k else own.cut) for k, (x, y) in enumerate(spans)]
    return sorted(out, key=lambda s: s.start)


def _without(shots: list[PlannedShot], a: float, b: float) -> list[PlannedShot]:
    """A take's shots without the time from a to b. A sliver of a shot that this leaves goes to the shot next to it, or
    is left out too where there is none."""
    before = [s if s.end <= a else _part(s, s.start, a, s.cut) for s in shots if s.start < a]
    after = [s if s.start >= b else _part(s, b, s.end, "pause") for s in shots if s.end > b]
    if before and before[-1].end == a and a - before[-1].start < SNAP_S:
        left = before.pop()
        if before and before[-1].end == left.start:
            before[-1] = before[-1].model_copy(update={"end": a})
    if after and after[0].start == b and after[0].end - b < SNAP_S:
        left = after.pop(0)
        if after and after[0].start == left.end:
            after[0] = after[0].model_copy(update={"start": b, "cut": "pause"})
    return before + after


EYES = (0.52, 0.44)  # where the framing puts the eyes (shares of the output), when the plan does not say: the pipeline's default


def _calm(shots: list[PlannedShot], words: list[CaptionWord], how: Smoothness, eyes: tuple[float, float],
          window: tuple[float, float]) -> list[PlannedShot]:
    """A take's planned shots as smooth as `how` says. A framing holds the eyes at one place of the screen, so the centre of a
    crop goes with 1 / zoom: a closer or wider one is worked out from the planned one, without looking at the faces again."""
    widest, out = min(s.crop.zoom for s in shots), []
    for s in shots:
        c, end = s.crop, s.crop_end
        kx, ky = [(getattr(end, a) - getattr(c, a)) / (1 / c.zoom - 1 / end.zoom) if end and end.zoom > c.zoom else (e - 0.5) * b
                  for a, e, b in zip("xy", eyes, window)]

        def at(zoom: float) -> Crop:
            d = 1 / c.zoom - 1 / zoom
            return Crop(zoom=max(1.0, zoom), x=c.x + kx * d, y=c.y + ky * d)
        zoom = widest * (c.zoom / widest) ** how.closeups
        far = zoom * (end.zoom / c.zoom) ** how.zooms if end else zoom
        crop, last = at(zoom), out[-1] if out else None
        if last and last.end == s.start and not last.crop_end and abs(crop.zoom / last.crop.zoom - 1) < 0.02:
            crop = last.crop  # no time goes and it comes no closer: no cut to see
        moves = far > zoom * 1.02
        out.append(s.model_copy(update=dict(crop=crop, crop_end=at(far) if moves else None, zoom_from=s.zoom_from if moves else None)))
    for a, b in zip(out, out[1:]):
        gap = b.start - a.end
        if gap <= 1e-3 or not how.pauses:
            continue
        more = min(how.pauses, gap) / 2
        said = max((w.end for w in words if w.start < a.end), default=a.start), min((w.start for w in words if w.end > b.start), default=b.end)
        if more < 0:  # never into a word
            a.end, b.start = max(a.end + more, min(a.end, said[0] + 0.02)), min(b.start - more, max(b.start, said[1] - 0.02))
        else:
            a.end, b.start = round(a.end + more, 3), round(b.start - more, 3)
            if b.start - a.end < 2e-3:  # all of it is back: one clip
                b.start = a.end
    return out


def _whose(takes: list, e: Played):
    """The take that an edge is about: the one it covers most of, and no less than half of either."""
    def shared(t) -> float:
        return min(t.shots[-1].end, e.end) - max(t.shots[0].start, e.start)
    t = max((t for t in takes if t.shots), key=shared, default=None)
    return t if t and shared(t) >= min(e.end - e.start, t.shots[-1].end - t.shots[0].start) / 2 else None


def _within(shots: list[PlannedShot], a: float, b: float) -> list[PlannedShot]:
    """A take's shots from a to b: its first and last ones longer, or what is outside gone."""
    shots = _without(_without(shots, -math.inf, a), b, math.inf)
    if not shots:
        return shots
    shots[0] = shots[0].model_copy(update={"start": min(a, shots[0].start), "cut": "start"})
    shots[-1] = shots[-1].model_copy(update={"end": max(b, shots[-1].end)})
    return shots


def _keep(shots: list[PlannedShot], k: Played) -> None:
    """Gives a take back what `k` has of its pauses: to the shot before the pause, or, from its other end, to the one after it."""
    for x, y in zip(shots, shots[1:]):
        a, b = max(k.start, x.end), min(k.end, y.start)
        if b - a < 1e-3:
            continue
        if a > x.end and b == y.start:
            y.start = a
        else:
            x.end = b


def _plain(word: str) -> str:
    """A caption word as it is compared: without capitals, and without punctuation but an apostrophe."""
    return re.sub(r"[^\w']|_", "", word.casefold().replace("\u2019", "'"))


def respelled(words: list[CaptionWord], how: list[Spelled]) -> list[CaptionWord]:
    """Captions with the spellings of your own (Shots.spelled), each in turn: where words in a row read `wrong`, they read
    `right`, with the punctuation that was around them. As many words as before keep their times; more or fewer share the time
    of all, by their length. `heard` says what stood there, as it does where a caption follows the script."""
    for s in how:
        wrong, right, out, k = [_plain(w) for w in s.wrong.split()], s.right.split(), [], 0
        n = len(wrong) if right and all(wrong) else 0
        full = [_plain(w) for w in right]
        grows = full != wrong and any(full[i:i + n] == wrong for i in range(len(full) - n + 1))  # "700" to "700 dollars"
        while n and k < len(words):
            if grows and [_plain(w.text) for w in words[k:k + len(full)]] == full:  # it reads right already: no more dollars
                out += words[k:k + len(full)]
                k += len(full)
                continue
            old = words[k:k + n]
            if [_plain(w.text) for w in old] != wrong:
                out.append(words[k])
                k += 1
                continue
            new, same, a, b = right.copy(), len(right) == n, old[0].start, old[-1].end
            if new[0][0].isalnum():
                new[0] = re.match(r"\W*", old[0].text).group() + new[0]
            if new[-1][-1].isalnum():
                new[-1] += re.search(r"\W*$", old[-1].text).group()
            ends = list(itertools.accumulate(len(x) for x in new))
            for i, text in enumerate(new):
                was = old[i].heard or old[i].text if same else " ".join(w.heard or w.text for w in old)
                out.append(CaptionWord(text=text, start=old[i].start if same else round(a + (b - a) * (ends[i] - len(text)) / ends[-1], 2),
                                       end=old[i].end if same else round(a + (b - a) * ends[i] / ends[-1], 2),
                                       heard=was if _plain(was.replace(" ", "")) != _plain(text) else None))
            k += n
        words = out if n else words
    return words


def with_own_shots(plan: Cut | Scenes, edit: Path) -> Cut | Scenes:
    """The cut (or every take of the analysis) as it plays, by the edit's shots.json, if it has one: as smooth as it says, each
    take from where to where it says and with the pauses that it keeps, without the stretches that it cuts out, and what is said
    in them, then with its shots in place of what is planned for their stretch of the recording, and its captions spelled as
    it says (respelled). A crop is kept inside the recording's frame."""
    f, (w, h), src = edit / "shots.json", plan.output, plan.source
    yours = Shots.model_validate_json(f.read_text()) if f.exists() else Shots()
    takes = plan.scenes if isinstance(plan, Cut) else [t for s in plan.scenes for t in s.takes + s.excluded]
    bw = min(1, src.height * w / h / src.width)  # the window at zoom 1 (see Crop), as shares of the frame
    bh = bw * src.width / src.height * h / w

    def inside(c: Crop) -> None:
        mx, my = bw / c.zoom / 2, bh / c.zoom / 2
        c.x, c.y = min(max(c.x, mx), 1 - mx), min(max(c.y, my), 1 - my)
    if yours.smoothness != Smoothness():
        for t in takes:
            if t.shots:
                t.shots = _calm(t.shots, t.words, yours.smoothness, getattr(plan, "eye_target", EYES), (bw, bh))
                for c in (c for s in t.shots for c in (s.crop, s.crop_end) if c):
                    inside(c)
    more = [(e, _whose(takes, e), True) for e in yours.edges]  # found before any is moved; None: its scene plays another take
    more += [(k, t, False) for k in yours.keeps for t in takes if any(x.end < k.end and k.start < y.start for x, y in zip(t.shots, t.shots[1:]))]
    for p, t, edge in more:
        if t and edge:
            def said(w: CaptionWord, start: float, end: float) -> bool:
                return start <= (w.start + w.end) / 2 < end
            t.shots = _within(t.shots, p.start, p.end)
            new = [w for w in p.words if said(w, p.start, p.end) and not said(w, t.start, t.end)]  # it has the others, timed a little otherwise
            t.words = sorted([*(w for w in t.words if said(w, p.start, p.end)), *new], key=lambda w: w.start)
        elif t:
            _keep(t.shots, p)  # what is heard in a pause is the word beside it, which the take has
    if yours.smoothness != Smoothness() or more:
        for t in takes:
            if isinstance(t, SceneTake):
                t.clips = runs(t.shots)
    for i, c in enumerate(yours.cuts):
        hit = [t for t in takes if any(s.start < c.end and c.start < s.end for s in t.shots)]
        if not hit:
            log.warning("shots.json, cuts.%d: nothing plays %.2f-%.2f s of the recording (its scene plays another take?): "
                        "nothing to cut out", i, c.start, c.end)
        for t in hit:
            t.shots = _without(t.shots, c.start, c.end)
            t.words = [w for w in t.words if not c.start <= (w.start + w.end) / 2 < c.end]
            if isinstance(t, SceneTake):
                t.clips = runs(t.shots)
    if yours.cuts and not any(t.shots for t in takes):
        raise ValueError("shots.json: its cuts leave nothing to play")
    for i, own in enumerate(yours.shots):
        for c in filter(None, (own.crop, own.crop_end)):
            inside(c)
        for t in takes:
            t.shots = _over(t.shots, own)
        if not any(s.crop is own.crop for t in takes for s in t.shots):  # no part of it is on screen
            log.warning("shots.json, shots.%d: nothing plays %.2f-%.2f s of the recording (its scene plays another take?): "
                        "left out", i, own.start, own.end)
    for t in takes if yours.spelled else []:
        t.words = respelled(t.words, yours.spelled)
    return plan


# ---------- colour ----------

LUMA = (0.2126, 0.7152, 0.0722)  # Rec. 709: what red, green and blue each add to brightness


class Color(Model):
    """The look of the reel (output/edit/color.json): the colour correction and the skin smoothing. The defaults
    leave the picture as it is; a new edit starts from the house look instead (house_look). Applied to every frame
    in this order: skin smoothing (skin_tables), then white balance and exposure (in linear light), then contrast,
    highlights and shadows (a curve), then saturation (color_tables)."""

    exposure: float = Field(0.0, ge=-2, le=2, description="Stops: +1 doubles the light")
    contrast: float = Field(0.0, ge=-1, le=1, description="An S-curve around middle grey; below 0 flattens")
    highlights: float = Field(0.0, ge=-1, le=1, description="Brightens (darkens) the upper tones; white stays white")
    shadows: float = Field(0.0, ge=-1, le=1, description="Brightens (darkens) the lower tones; black stays black")
    temperature: float = Field(0.0, ge=-1, le=1, description="Cooler (blue) to warmer (amber); 0: as recorded")
    tint: float = Field(0.0, ge=-1, le=1, description="Greener to more magenta; 0: as recorded")
    saturation: float = Field(1.0, ge=0, le=2, description="0: black and white; 1: as recorded")
    smoothing: float = Field(0.0, ge=0, le=1, description="Smooths the skin: pores, fine lines and small blemishes "
                             "fade, the eyes, brows, lips and stubble stay sharp; 0: off")


def house_look() -> Color:
    """The colour every new edit starts from: packages/defaults/color.json, set in the take picker of then, on 2026-12-21."""
    return Color.model_validate_json((DEFAULTS / "color.json").read_text())


def color_tables(c: Color) -> tuple[list[list[float]], list[list[float]]]:
    """The correction as (curves, matrix): for each of R, G, B the value (0-1) that each 8-bit level i/255
    becomes, then a 3x3 matrix on (R, G, B). The renderer applies exactly these to every frame, and the
    page previews them as an SVG filter (feComponentTransfer, then feColorMatrix)."""
    # ponytail: +-1 temperature / tint is +-1/4 stop on red and blue / on green; a camera-profile white balance if this falls short
    gains = (2 ** (c.temperature / 4), 2 ** (-c.tint / 4), 2 ** (-c.temperature / 4))
    k = 2 ** c.exposure / sum(w * g for w, g in zip(LUMA, gains))  # white balance alone keeps grey as bright
    curves = []
    for g in gains:
        curve = []
        for i in range(256):
            x = i / 255  # sRGB to linear light, the gains, and back
            lin = min(1.0, (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) * g * k)
            y = lin * 12.92 if lin <= 0.0031308 else 1.055 * lin ** (1 / 2.4) - 0.055
            y -= c.contrast * math.sin(2 * math.pi * y) / (2 * math.pi)  # slope 1 + contrast at the middle
            # bumps that peak at 1/4 (shadows) and 3/4 (highlights): +-0.1 at full strength, 0 at black and white
            y += 0.1 * 256 / 27 * (c.shadows * y * (1 - y) ** 3 + c.highlights * y ** 3 * (1 - y))
            curve.append(round(min(1.0, max(0.0, y)), 4))
        curves.append(list(itertools.accumulate(curve, max)))  # a brighter input never comes out darker
    s = c.saturation
    matrix = [[round((1 - s) * w + (s if i == j else 0), 6) for j, w in enumerate(LUMA)] for i in range(3)]
    return curves, matrix


SKIN_BLUR = 0.006  # the smoothing's blur (a Gaussian's sigma) as a share of the source's width: 6.5 px of 1080
SKIN_DETAIL = 0.05  # faint detail (pores, fine lines: a few levels of 255) goes; strong (eyes, brows, stubble) stays
SKIN_REDNESS = (0.01, 0.04)  # the blurred frame's redness (R minus luma) over which the mask goes from 0 to 1


def skin_tables(c: Color) -> tuple[list[float], list[float]]:
    """The skin smoothing as (removal, mask). The frame is blurred (a Gaussian of SKIN_BLUR) and its detail, the
    frame minus the blur, is taken away where there is skin: removal[k] (0-1) from a detail of +k/255 in a channel,
    -removal[k] from -k/255. At full smoothing a faint detail goes whole and a strong one stays. The skin is the
    mask, a row (r, g, b, offset) on the blurred frame clamped to 0-1: its redness. Applied before the colour
    correction. The renderer applies exactly these, and the page previews them in its SVG filter."""
    # ponytail: redness alone finds the skin. The walls, clothes, chair and hair of input/recording.mov have none in
    # its blue-purple light (40 frames measured), but a skin-toned wall or brown hair would be smoothed too: mask with
    # the face detector (visual.py's YuNet) if that shows
    removal = [round(c.smoothing * k / 255 * math.exp(-(k / 255 / SKIN_DETAIL) ** 2), 6) for k in range(256)]
    lo, hi = SKIN_REDNESS
    mask = [round(v / (hi - lo), 4) for v in (1 - LUMA[0], -LUMA[1], -LUMA[2], -lo)]
    return removal, mask


# ---------- sound ----------


def _knob(default: float, lo: float, hi: float, unit: str, title: str, description: str, log: bool = False):
    """A setting of the page: its range, unit and label, and whether its slider is logarithmic."""
    return Field(default, ge=lo, le=hi, title=title, description=description,
                 json_schema_extra={"unit": unit, "log": log})


class Sound(Model):
    """The sound of the voice (output/edit/sound.json): equalisation, a gate, compression, then the level of the reel.

    The analysis proposes it for each recording, to make the voice sound like the reference reels'
    (reel_pipeline.sound); the page changes it. Applied to the whole reel in this order: a
    high-pass, a low shelf, a peaking band and a high shelf (ffmpeg's highpass, lowshelf, equalizer and
    highshelf: the RBJ cookbook filters, which browsers' BiquadFilterNode computes the same way), a gate
    that turns down what is quieter than `gate_threshold` by up to `gate_range` (ffmpeg's agate, GATE),
    ffmpeg's compressor (acompressor: RMS detection, a 9 dB soft knee), one gain that brings the reel to
    `loudness`, and a limiter that keeps the peaks under -1.5 dBFS. The defaults leave the voice as
    recorded, but for its level."""

    by: Literal["auto", "user"] = Field("auto", description="auto: the analysis's proposal; user: saved in the page")
    highpass: float = _knob(20, 20, 300, "Hz", "high-pass", "Cuts what is below (20 Hz: nothing you can hear)", log=True)
    low_freq: float = _knob(200, 50, 1000, "Hz", "low shelf", "Boosts or cuts what is below", log=True)
    low_gain: float = _knob(0, -12, 12, "dB", "low gain", "The low shelf's boost (below 0: cut)")
    mid_freq: float = _knob(3000, 100, 12000, "Hz", "band", "The middle of the peaking band", log=True)
    mid_gain: float = _knob(0, -12, 12, "dB", "band gain", "The band's boost (below 0: cut)")
    mid_q: float = _knob(1, 0.3, 8, "", "band Q", "How narrow the band is: 1.4 spans an octave", log=True)
    high_freq: float = _knob(6000, 1000, 16000, "Hz", "high shelf", "Boosts or cuts what is above", log=True)
    high_gain: float = _knob(0, -12, 12, "dB", "high gain", "The high shelf's boost (below 0: cut)")
    gate_threshold: float = _knob(-70, -90, -30, "dBFS", "gate", "The gate turns down what is quieter: the room and the noises between words")
    gate_range: float = _knob(0, -40, 0, "dB", "gate range", "How far down the gate turns it (0: no gate)")
    threshold: float = _knob(-30, -60, 0, "dBFS", "compressor", "The compressor turns down what is louder")
    ratio: float = _knob(1, 1, 20, ":1", "ratio", "2: what is 2 dB over the threshold comes out 1 dB over; 1: no compression", log=True)
    attack: float = _knob(20, 1, 200, "ms", "attack", "How fast the compressor turns down", log=True)
    release: float = _knob(250, 10, 2000, "ms", "release", "How fast it lets go", log=True)
    loudness: float = _knob(-15.5, -30, -6, "LUFS", "loudness", "The level of the whole reel (the references: -15.5)")


# The gate's slope and timing, the same for every recording; chosen on the reel of input/recording.mov on 2026-12-21.
# agate follows the peaks of the squared sound: it opens within a fraction of a millisecond (attack 1), so no word's
# start is softened, and lets go over about 0.1 s (release 50): inside the pauses the edit leaves (0.14-0.35 s), yet
# after a word's tail has died away. A slower release leaves those pauses open; a faster one cuts into the tails.
# Under the threshold (ratio 3), a steady tone 1 dB under it loses 0.15 dB, 3 dB under 2.9 dB, 6 dB under 13 dB, and
# 4 dB more for every dB lower, down to the range.
GATE = "ratio=3:attack=1:release=50"


def sound_filters(s: Sound) -> str:
    """The ffmpeg filters of `s` up to the compressor, for a 48 kHz voice. The gain to `loudness` and the
    limiter come after them (they depend on the whole reel: reel_pipeline.render). A browser hears the same
    with BiquadFilterNodes set to these values (a high-pass's Q in dB there: -3.0103) and ports of agate and
    acompressor (apps/ui). A gate_range of 0 dB passes the sound as it is."""
    return (f"highpass=f={s.highpass}:t=q:w=0.7071,lowshelf=f={s.low_freq}:g={s.low_gain}:t=s:w=1,"
            f"equalizer=f={s.mid_freq}:t=q:w={s.mid_q}:g={s.mid_gain},highshelf=f={s.high_freq}:g={s.high_gain}:t=s:w=1,"
            f"agate=threshold={10 ** (s.gate_threshold / 20):.6g}:range={10 ** (s.gate_range / 20):.6g}:{GATE},"
            f"acompressor=threshold={10 ** (s.threshold / 20):.6g}:ratio={s.ratio}:attack={s.attack}:release={s.release}")


# ---------- overlays ----------


class Faces(Model):
    """Where the presenter's face is in the recording (output/edit/faces.json): what the overlays are placed by.
    `reel analyze` measures it; it is not for editing."""

    schema_version: str = SCHEMA_VERSION
    # each face found, about 5 a second, in order: when (s), its centre x and y, its width and height (shares of the
    # recording's frame)
    faces: list[tuple[float, float, float, float, float]]


class _Overlay(Model):
    """What every overlay has in common: when it shows, how it comes in and goes. It always comes in with an animation:
    there is no way to have none."""

    # when it appears, in one of two ways: as words are said, whatever take says them, or at a second of the recording,
    # as cut.json times the words: then it is left out when its scene plays another take
    words: str | None = Field(None, pattern=r"\w")  # said one after the other, as a sound effect's: "makes Claude"
    nth: int = Field(1, ge=1)  # which time, when the reel says them more than once
    event: Literal["start", "end", "cut"] = "start"  # which moment of the words. cut: the cut nearest to their start
    at: float | None = Field(None, ge=0)
    # until when, in one of two ways. dur: seconds of the reel, its entrance included; 2 when neither is given. until:
    # "cut", the next cut; "scene", the end of its scene; or words, the next time they are said
    dur: float | None = Field(None, gt=0)
    until: str | None = Field(None, pattern=r"\w")
    enter: Literal["slide-in", "fade-in"] = "slide-in"
    side: Literal["left", "right", "top", "bottom"] = "left"  # the edge of the frame a slide-in comes from
    enter_dur: float = Field(0.4, ge=0.2)  # seconds the entrance takes
    exit_dur: float = Field(0.2, ge=0)  # seconds the fade at its end takes; 0: none, it goes with the cut
    by: Literal["auto", "user"] = "user"  # auto: proposed and not decided yet; user: kept, or made by hand
    note: str = ""  # for whoever reads the file: what it is for, where its picture is from

    @model_validator(mode="after")
    def _makes_sense(self):
        if (self.words is None) == (self.at is None):
            raise ValueError("say when it appears in one way: words or at" + (" (this has both)" if self.words else ""))
        if self.words is None and (self.nth > 1 or self.event != "start"):
            raise ValueError("nth and event are for words, not for at")
        if self.until is None and self.dur is None:
            self.dur = 2.0
        elif self.until is not None and self.dur is not None:
            raise ValueError("say how long it stays in one way: dur or until (this has both)")
        if self.dur is not None and self.dur <= self.enter_dur:
            raise ValueError(f"dur ({self.dur} s) must be longer than enter_dur ({self.enter_dur} s), "
                             "or it would be gone before it is in place")
        return self


class _ByHead(_Overlay):
    """What an icon and a text have in common as well: where they are by the presenter's head, and how big."""

    # above: above the head; overlapping: over the head; both keep still. tracking: above the head, following it
    position: Literal["above", "overlapping", "tracking"] = "above"
    # or by something else than the head, a hand: where its centre is, as (second of the recording, x, y), x and y as
    # shares of the recording's frame; straight from one to the next, and still before the first and after the last
    path: list[tuple[float, float, float]] = []
    # moved from there to the right and down, by these shares of the frame's width and height
    offset: tuple[Annotated[float, Field(ge=-1, le=1)], Annotated[float, Field(ge=-1, le=1)]] = (0, 0)
    width: float = Field(0.3, gt=0, le=1)  # a share of the frame's width; the height follows the picture

    @model_validator(mode="after")
    def _goes_on(self):
        if any(a[0] >= b[0] for a, b in zip(self.path, self.path[1:])):
            raise ValueError("path: each point must be later than the one before it")
        if self.path and self.at is None:  # its places are those of one take, and words may be said in another
            raise ValueError("a path is places at seconds of the recording: say when with at, not with words")
        return self


class Icon(_ByHead):
    """An image: a logo, a symbol, a picture."""

    type: Literal["icon"]
    asset: str = Field(pattern=r"(?i)\.(svg|png)$")  # the file, from the edit folder: "overlays/claude.svg"
    confetti: bool = False  # a burst of confetti from behind it as it lands


class Text(_ByHead):
    """A string in the captions' style (white in a black outline): words, an emoji, or both."""

    type: Literal["text"]
    text: str = Field(pattern=r"\S")


class Meme(_Overlay):
    """An animated GIF, or a still picture (a PNG). It covers its layout's part of the frame: scaled, never stretched,
    until it does, and what sticks out is cropped, as much on one side as on the other. A GIF plays at its own pace for
    as long as its dur says: from its start again when it is shorter, cut off when it is longer."""

    type: Literal["meme"]
    asset: str = Field(pattern=r"(?i)\.(gif|png)$")  # the file, from the edit folder: "overlays/shrug.gif"
    # full-screen: the whole frame. top-half: its upper half, and the picture moves down, so that the presenter's face is
    # in the lower one. centred: the middle, with the picture all around
    layout: Literal["full-screen", "top-half", "centred"]


Overlay = Annotated[Icon | Text | Meme, Field(discriminator="type")]


class Overlays(Model):
    """The icons, texts and memes over the talking head (output/edit/overlays.json), drawn in this order, under the captions.
    They are yours or an agent's to write (apps/pipeline/OVERLAYS.md shows how); the analysis starts the file empty
    and never changes it."""

    schema_version: str = SCHEMA_VERSION
    overlays: list[Overlay] = []


# ---------- sound effects ----------


class CoverItem(Model):
    """Something on the cover: a picture of the reel, a speech bubble or a name tag, the last two lettered by hand."""

    kind: Literal["sticker", "bubble", "tag"]
    # a sticker's file: "overlays/x.svg", of the edit, or "cover/x.svg", of the cover's own folder
    asset: str | None = Field(None, pattern=r"(?i)^(overlays|cover)/[^./\\][^/\\]*\.(svg|png)$")
    text: str = Field("", max_length=80)  # what the other two say, a line each; a tag's first of several is its heading
    x: float = Field(ge=0, le=1)  # its centre, as shares of the cover
    y: float = Field(ge=0, le=1)
    width: float = Field(0.3, ge=0.05, le=1)  # a share of the cover's width
    turn: float = Field(0, ge=-45, le=45)  # degrees, clockwise
    behind: bool = False  # behind the presenter

    @model_validator(mode="after")
    def _says_or_shows(self) -> CoverItem:
        if self.kind == "sticker" and not self.asset:
            raise ValueError("a sticker needs a file")
        if self.kind != "sticker" and not self.text.strip():
            raise ValueError(f"write something in the {'name tag' if self.kind == 'tag' else 'speech bubble'}")
        return self


class Cover(Model):
    """cover/cover.json: the still for the reel's post (reel_pipeline/cover.py draws it)."""

    schema_version: str = SCHEMA_VERSION
    at: float = Field(ge=0)  # the photo: seconds of the recording, any moment of it
    zoom: float = Field(1, ge=0.6, le=2)  # how close, from the face at its usual size
    cutout: bool = True  # the presenter cut out like a sticker, in front of the headline
    headline: str = Field("", max_length=80)  # a line each; the last of several is amber
    items: list[CoverItem] = Field([], max_length=12)  # drawn in this order
    with_video: bool = True  # every export makes it too, beside the video


class SoundEffect(Model):
    """A sound over the voice. When it is heard is said in one way: at a second of the recording, like an overlay, or
    with something of the reel it then stays with, wherever that moves: an overlay, words that are said, a scene."""

    # the file, from the edit folder: "sfx/sparkle.wav"
    asset: str = Field(pattern=r"(?i)\.(wav|mp3|m4a|aac|ogg|opus|flac|aiff?)$")
    at: float | None = Field(None, ge=0)  # seconds of the recording, as cut.json times the words
    overlay: str | None = Field(None, pattern=r"\S")  # an overlay: its asset or its text, as overlays.json has it
    words: str | None = Field(None, pattern=r"\w")  # words said one after the other: "makes Claude"
    scene: str | None = Field(None, pattern=r"\S")  # a scene of cut.json: "G05"
    nth: int = Field(1, ge=1)  # which one, when overlays.json has that overlay, or the reel says the words, more than once
    # which moment of the overlay, words or scene. landed: an overlay is in place (its confetti bursts)
    event: Literal["start", "landed", "end"] = "start"
    offset: float = Field(0, ge=-10, le=10)  # seconds of the reel after that moment; before it, when negative
    dur: float | None = Field(None, gt=0)  # seconds of the reel it plays for; none: as long as the sound lasts
    # dB against the voice: 0 is as loud as the voice, whatever the file's own level (its loudest 0.4 s is measured)
    volume: float = Field(-14, ge=-60, le=6)
    fade_in: float = Field(0, ge=0)  # seconds
    fade_out: float = Field(0, ge=0)
    play: Literal["once", "loop"] = "once"  # loop: over and over, for its dur
    # auto: proposed (by `reel sfx` or the creative analysis) and not decided yet: both replace it when they run again
    by: Literal["auto", "user"] = "user"
    note: str = ""  # for whoever reads the file: what it is for, where its sound is from

    @model_validator(mode="after")
    def _makes_sense(self):
        when = [k for k in ("at", "overlay", "words", "scene") if getattr(self, k) is not None]
        if len(when) != 1:
            raise ValueError("say when it is heard in one way: at, overlay, words or scene"
                             + (f" (this has {' and '.join(when)})" if when else ""))
        if self.event == "landed" and self.overlay is None or self.event == "end" and self.at is not None:
            raise ValueError(f"{when[0]} has no event {self.event!r}")
        if self.nth > 1 and self.overlay is None and self.words is None:
            raise ValueError(f"nth is for an overlay or words, not for {when[0]}")
        if self.play == "loop" and self.dur is None:
            raise ValueError("a loop needs a dur: how long it plays")
        if self.dur is not None and self.fade_in + self.fade_out > self.dur:
            raise ValueError(f"the fades ({self.fade_in} s + {self.fade_out} s) are longer than dur ({self.dur} s)")
        return self


class SoundEffects(Model):
    """The sounds over the voice (output/edit/sfx.json), mixed on top of it: the voice itself stays as it is. They may
    overlap. `reel sfx` proposes some; you or an agent write, change and remove them (apps/pipeline/SFX.md shows how)."""

    schema_version: str = SCHEMA_VERSION
    effects: list[SoundEffect] = []


# ---------- the creative analysis: what it did, and what the user made of it (projects/<slug>/creative/) ----------


def entry_key(e: Icon | Text | Meme | SoundEffect) -> str:
    """The name of an entry of overlays.json or sfx.json in every file and route, and of its frames: it follows what
    the entry shows or plays, not who decided on it (by) nor its note. Two identical entries share one."""
    return hashlib.sha1(e.model_dump_json(exclude={"by", "note"}, exclude_none=True).encode()).hexdigest()[:12]


class Refused(Model):
    """An entry the render would stop on."""

    key: str
    name: str  # its asset or its text
    error: str


class ShownEntry(Model):
    """An entry that is in the reel, from when to when."""

    key: str
    start: float  # seconds of the reel, here and in all that follows
    end: float
    frame: str | None = None  # the reel with it in place: "check/<key>.jpg"; None: not drawn yet, or a sound
    frame_end: str | None = None  # a meme's: near its end
    # an overlay's place, for a preview that draws it over the playing recording: from a second of the reel on, its centre, its
    # width and height (shares of the frame), and how far down it moves the picture
    track: list[tuple[float, float, float, float, float, float]] = []
    media: str | None = None  # what such a preview shows or plays: an icon's or a text's picture, a sound as it is heard; "check/<key>.png", ".wav"


class LeftOutEntry(Model):
    """An entry whose moment is not in the reel: it does not show, and nothing stops."""

    key: str
    name: str
    why: str


class Warned(Model):
    key: str
    text: str  # "Already used in <reel>."


class Line(Model):
    """What is said with no pause and no cut in it, as in the brief."""

    scene: str
    start: float
    end: float
    text: str


class Amount(Model):
    """How much the overlays show."""

    overlays: int
    seconds: float  # the reel's length
    every_s: float | None  # one overlay every so many seconds; None: there are none
    on_screen: float  # the share of the time with something on screen, 0-1
    alone: list[tuple[float, float]]  # the stretches of 4 s or more with the presenter alone


class Check(Model):
    """What the edit's overlays and sounds come to in the reel (creative/check.json)."""

    made_at: str
    cut_saved_at: str  # the saved_at of the cut.json it was made for: another one means it is out of date
    ok: bool  # nothing refused
    refused: list[Refused]
    left_out: list[LeftOutEntry]
    warnings: list[Warned]
    overlays: list[ShownEntry]
    sounds: list[ShownEntry]
    lines: list[Line]
    amount: Amount


class Ask(Model):
    """Something Claude would have used and did not have (creative/asks.json is a list of them)."""

    kind: Literal["logo", "meme", "clip", "sound", "screenshot", "other"]
    name: str
    why: str
    words: str | None = None  # the words of the reel it is for


class Link(Model):
    """A news article that the user wants shown, on a split screen."""

    url: str = Field(pattern=r"^https?://[^\s<>\"']+$", max_length=2000)
    why: str | None = Field(None, max_length=300)  # why it is not in the video, as Claude says it


MOST_LINKS = 12


class Links(Model):
    """The articles that the user pasted into the page (creative/links.json). Only these are opened: never an address of Claude's own."""

    links: list[Link] = Field([], max_length=MOST_LINKS)


class Added(Model):
    """An entry the run put in the edit."""

    key: str
    kind: Literal["overlay", "sound"]
    name: str
    note: str
    made_by: str | None = None  # what its picture or sound was made from: "make/mug.svg.json"


# the looks a reel's icons can have, by the names that styles.py of the creative-analysis skill gives its pens
IconStyle = Literal["hand", "8-bit"]


class Report(Model):
    """How the last creative analysis went (creative/report.json). A run that failed writes none."""

    made_at: str
    icons: IconStyle = "hand"  # the style it drew in
    minutes: float
    summary: str  # Claude's last words
    added: list[Added]
    refused: list[Refused]
    asks: list[Ask]
    warnings: list[str]
    replaced: int  # the auto entries it replaced
    kept: int  # the user entries it left


class Removed(Model):
    """What the user turned down (creative/removed.json): it can be put back, and is not proposed again."""

    overlays: list[Overlay] = []
    effects: list[SoundEffect] = []


def memes_used(but: Path | None = None) -> dict[str, list[str]]:
    """The memes of the library that a reel already uses: {file name: the reels}, but for the reel in the folder `but` (a
    project, or an edit). Looks in every project and in output/edit*/, so it cannot know of a reel made elsewhere."""
    edits = [f for f in projects_dir().glob("*/edit/overlays.json") if re.fullmatch(SLUG, f.parts[-3])]
    used: dict[str, list[str]] = {}
    memes = sorted(m for m in library_dir().glob("memes/*") if m.is_file() and not m.name.startswith("."))
    for f in sorted(edits) + sorted(ROOT.glob("output/edit*/overlays.json")):
        edit = f.parent
        if but and but.resolve() in (edit.resolve(), edit.parent.resolve()):
            continue
        try:
            named = {Path(o["asset"]).stem for o in json.loads(f.read_text())["overlays"]
                     if o.get("asset", "").startswith("overlays/")}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:  # that reel's trouble, not this one's
            log.warning("%s: its memes are not counted as used: %s", f, e)
            continue
        try:
            where = Project.load(edit.parent).name if f in edits else f"output/{edit.name}"
        except (OSError, ValueError):  # no readable project.json: its memes are used all the same
            where = edit.parent.name
        for m in memes:  # ponytail: by name, so a "cat.gif" is also found in "cat-tail.png"; record each picture's source if that shows
            if any(n == m.stem or n.startswith(f"{m.stem}-") for n in named):
                used.setdefault(m.name, []).append(where)
    return used


# ---------- writing any of them ----------


def save(path: Path, model: Model, **how: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(model.model_dump_json(indent=1, **how))
    put(tmp, path)


def put(part: Path, to: Path) -> None:
    """A file that is whole now, in the place of the one that is there; or a folder, where there is none. Windows refuses that while somebody
    has the old file open, or a file in the folder: a virus scanner does so with new, large ones, for some seconds."""
    from .system import WINDOWS

    # its content goes to the disk before its name: a computer that loses its power then has the old file or the new one, never an empty one.
    # Windows does that only for a file that is open for writing; on macOS, that can kill a program (the ffmpeg that we fetch). What does not
    # open, as a folder or a file that we may not write, moves as before
    with suppress(OSError), part.open("rb+" if WINDOWS else "rb") as f:
        os.fsync(f.fileno())
    move = part.rename if part.is_dir() else part.replace
    for wait in (0.02, 0.1, 0.4, 1, 2, 4, 8):
        with suppress(PermissionError):
            move(to)
            return
        time.sleep(wait)
    move(to)
