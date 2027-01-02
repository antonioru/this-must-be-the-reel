"""A made-up reel for the tests: its recording and what is measured in it, its shots, its scenes,
its cut and its edit.
"""

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from shared import (
    AudioAnalysis,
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
    Project,
    Recording,
    Scene,
    Scenes,
    SceneTake,
    Shot,
    Shots,
    Sound,
    SoundEffect,
    SoundEffects,
    Source,
    VisualAnalysis,
    Word,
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


def measured(words: Sequence[Word]) -> tuple[Source, np.ndarray, AudioAnalysis, VisualAnalysis]:
    """A recording in which these words are said, and what the analysis measures in it: how loud
    it is every 10 ms, what else there is about its sound, and its picture, which is one shot
    without a face.
    """
    end = words[-1].end + 1
    loud = np.full(int(end / 0.01), -80.0)
    for w in words:
        loud[int(w.start / 0.01) : int(w.end / 0.01)] = -35.0
    sound = AudioAnalysis(
        sample_rate=16000,
        hop_s=0.01,
        noise_floor_db=-80,
        speech_level_db=-35,
        speech_threshold_db=-60,
        peak_db=-20,
        clipped_samples=0,
        voiced=[],
        silences=[],
    )
    picture = VisualAnalysis(
        analysis_size=(270, 480),
        shot_detector="none",
        shots=[Shot(id="S1", start=0, end=end, start_frame=0, end_frame=int(end * 25))],
        faces=[],
        motion=[],
        brightness=[],
    )
    return recording(end), loud, sound, picture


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


def make(projects: Path, slug: str, **kw) -> Path:
    """A project with the edit that the analysis starts, of a 'recording' of 1 KiB of bytes."""
    video = projects.parent / f"{slug}.mov"
    video.write_bytes(bytes(range(256)) * 4)
    folder = projects / slug
    (folder / "edit").mkdir(parents=True)
    (folder / "edit" / "cut.json").write_text("{}")
    Project(
        slug=slug,
        name=slug.replace("-", " ").capitalize(),
        made_at="2026-01-01T00:00:00+00:00",
        **kw,
        recording=Recording(
            path=str(video),
            size_bytes=1024,
            mtime=0,
            duration_s=10,
            width=1080,
            height=1920,
            fps=25,
        ),
    ).save(folder)
    return folder


def write_scenes(project: Path) -> None:
    """What the analysis found in the recording of a project: one scene, with one take."""
    take = SceneTake(
        take="T01",
        start=1,
        end=6,
        text="hi",
        coverage=1,
        fidelity=1,
        score=1,
        rank=1,
        pace=4,
        speed=1.0,
        clips=[(1, 6)],
        shots=[shot(1, 6)],
    )
    found = Scenes(
        generated_at="2026-01-01T00:00:00+00:00",
        analysis="analysis.json",
        source=recording(10),
        output=(720, 1280),
        eye_target=(0.5, 0.5),
        pace_target=4.0,
        max_speed=1.2,
        sound=Sound(low_gain=2.5),
        scenes=[
            Scene(
                id="G01",
                paragraphs=["P1"],
                sentences=["P1.S1"],
                script_text="hi",
                auto="T01",
                takes=[take],
                excluded=[],
            )
        ],
    )
    (project / "analysis").mkdir()
    save(project / "analysis/scenes.json", found)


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
