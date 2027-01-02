"""A made-up reel for the tests: its recording, its shots, its scenes, its cut and its edit."""

import json
from collections.abc import Sequence
from pathlib import Path

from shared import (
    CaptionWord,
    Color,
    Crop,
    Cut,
    CutScene,
    Faces,
    FaceSample,
    Overlay,
    Overlays,
    PlannedShot,
    Shots,
    Sound,
    SoundEffect,
    SoundEffects,
    Source,
    VisualAnalysis,
    save,
    save_text,
)


def recording(duration_s: float = 60, **other) -> Source:
    """What is known of a recording. The file itself is not there."""
    usual = dict(
        path="rec.mov",
        size_bytes=1,
        mtime=0,
        fps=25,
        frame_count=int(duration_s * 25),
        width=1080,
        height=1920,
        video_codec="h264",
    )
    return Source(duration_s=duration_s, **usual | other)


def shot(start: float, end: float, zoom: float = 1, to: float = 0, **other) -> PlannedShot:
    """A shot of these seconds of the recording. With `to`, it zooms from `zoom` to there."""
    usual = dict(
        cut="split",
        level="close",
        crop=Crop(zoom=zoom, x=0.5, y=0.5),
        crop_end=Crop(zoom=to, x=0.5, y=0.5) if to else None,
    )
    return PlannedShot(start=start, end=end, **usual | other)


def scene(
    name: str,
    shots: Sequence[PlannedShot],
    words: Sequence[tuple[str, float, float]] = (),
    speed: float = 1,
) -> CutScene:
    """A scene that plays these shots, and the words in it: each with its start and its end."""
    return CutScene(
        scene=name,
        take="T1",
        start=shots[0].start,
        end=shots[-1].end,
        by="auto",
        speed=speed,
        shots=shots,
        words=[CaptionWord(text=text, start=a, end=b) for text, a, b in words],
    )


def film(*scenes: CutScene, source: Source | None = None, saved_at: str = "") -> Cut:
    """The cut of a reel that plays these scenes."""
    return Cut(
        source=source or recording(),
        output=(720, 1280),
        analysed_at="",
        saved_at=saved_at,
        scenes=scenes,
    )


def write_edit(project: Path, cut: Cut, faces: Sequence[tuple[float, ...]] = ()) -> None:
    """The edit of a project: this cut, and nothing else yet."""
    for name, part in (
        ("cut", cut),
        ("color", Color()),
        ("sound", Sound()),
        ("shots", Shots()),
        ("overlays", Overlays()),
        ("sfx", SoundEffects()),
        ("faces", Faces(faces=faces)),
    ):
        save(project / f"edit/{name}.json", part)


def write_seen(project: Path, *faces: FaceSample) -> None:
    """What the analysis saw in the recording of a project: these faces, in visual.json."""
    seen = VisualAnalysis(
        analysis_size=(0, 0), shot_detector="", shots=[], faces=faces, motion=[], brightness=[]
    )
    (project / "analysis").mkdir(exist_ok=True)
    save_text(
        project / "analysis/visual.json",
        json.dumps({"key": "", "data": seen.model_dump(mode="json")}),
    )


def put(project: Path, *entries: Overlay | SoundEffect) -> None:
    """Make these the overlays and the sounds of a project's edit."""
    save(
        project / "edit/overlays.json",
        Overlays(overlays=[e for e in entries if not isinstance(e, SoundEffect)]),
    )
    save(
        project / "edit/sfx.json",
        SoundEffects(effects=[e for e in entries if isinstance(e, SoundEffect)]),
    )
