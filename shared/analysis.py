"""What the analysis found: analysis/analysis.json, and the files of its stages.

The recording, what was heard and seen, the script, and the takes with the evidence behind them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from .base import SCHEMA_VERSION, Model

Range = tuple[int, int]


def stage_result[M: Model](path: Path, kind: type[M]) -> M:
    """What a stage found, as transcript.json and visual.json have it beside the stage's key."""
    return kind.model_validate(json.loads(path.read_text())["data"])


class Source(Model):
    """The recording, as ffprobe describes it."""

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
        """The number of the frame that shows at a second of the recording."""
        return max(0, min(self.frame_count - 1, int(round(t * self.fps))))


class Span(Model):
    """A stretch of the recording, in seconds."""

    start: float
    end: float


class AudioAnalysis(Model):
    """What the level of the sound says: where somebody speaks, and where nobody does."""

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
    """A word as the speech model heard it."""

    i: int
    text: str  # as recognised (with punctuation)
    start: float
    end: float
    conf: float  # 0..1, mean token probability


class Transcript(Model):
    """All that was heard in the recording."""

    model: str
    chunks: list[Span]
    words: list[Word]


class FaceSample(Model):
    """The presenter's face at one moment, in shares of the frame."""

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
    """A stretch of the recording between two physical cuts."""

    id: str
    start: float
    end: float
    start_frame: int
    end_frame: int  # exclusive


class VisualAnalysis(Model):
    """What the picture says: its physical cuts, and where the face is."""

    analysis_size: tuple[int, int]
    shot_detector: str
    shots: list[Shot]
    faces: list[FaceSample]
    motion: list[float]  # per source frame: mean |luma diff| to the previous frame (0..255)
    brightness: list[float]  # per source frame: mean luma (0..255)


class ScriptSentence(Model):
    """A sentence of the script, as a range of its words."""

    id: str  # "P2.S1"
    paragraph: str
    text: str
    tokens: Range  # into Script.tokens


class ScriptParagraph(Model):
    """A paragraph of the script, as a range of its words."""

    id: str  # "P2"
    section: str | None
    text: str
    sentences: list[str]
    tokens: Range


class Script(Model):
    """The script, divided into paragraphs, sentences and words."""

    path: str
    tokens: list[str]  # normalised words of everything meant to be spoken
    raw: list[str]  # per token: the Markdown word it starts ("" for the rest of a split word)
    breaks: list[int]  # per token: break before it (0 none, 1 phrase, 2 sentence, 3 paragraph)
    paragraphs: list[ScriptParagraph]
    sentences: list[ScriptSentence]


Op = Literal["match", "near", "sub", "ins", "off"]


class AlignedToken(Model):
    """A spoken word, and the word of the script that it stands for."""

    token: str  # normalised spoken token
    word: int  # Transcript.words index it came from
    word_to: int | None = None  # set when the token spans two words ("Chat GPT" -> chatgpt)
    op: Op
    script_token: int | None  # aligned script token (for "ins": the one it follows)
    run: int | None  # contiguous forward pass through the script it belongs to
    take: str | None = None  # take containing it (off-script words inside a take included)


class SpeechSegment(Model):
    """Words that were said in one breath, up to the next long pause."""

    id: str
    start: float
    end: float
    words: Range
    text: str


class TakeMetrics(Model):
    """What is measured of a take; the score is made from it."""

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
    """One attempt to say a part of the script."""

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
    criteria: dict[str, float] = {}  # 0..1 per scoring criterion (engine/analysis/rank_takes.py)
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
    """A place where something ends or begins, and why we think so."""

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
    """Something that was said and is not in the script."""

    start: float
    end: float
    words: Range
    text: str
    conf: float
    inside: str | None = None  # take id when it interrupts a take


class ReviewItem(Model):
    """Something that a person should look at."""

    ref: str
    time: float
    reason: str


class Analysis(Model):
    """All that the analysis found: analysis/analysis.json."""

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
