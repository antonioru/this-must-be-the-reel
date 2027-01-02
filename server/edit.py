"""The edit, as the page saves it: the takes, what the user cut and framed, the colour, the sound.

All of it is checked before anything is written (Saving, in server/README.md).
"""

from __future__ import annotations

import logging
import re
import subprocess
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from shared import (
    CaptionWord,
    Cut,
    Model,
    NothingLeftError,
    Scenes,
    Shots,
    Sound,
    Transcript,
    load,
    save,
    select,
    sound_filters,
    stage_result,
    with_own_shots,
)

from . import projects
from .errors import RequestError
from .reel_folder import Place

log = logging.getLogger(__name__)

LEVEL_S = 60  # how long a measure may take: under a second, as voice.wav has 90 s at the most


class SaveRequest(BaseModel):
    """The takes that the user picked."""

    model_config = ConfigDict(extra="forbid")
    picks: dict[str, str]  # scene id -> take id
    speeds: dict[str, float] = {}  # scene id -> speed, where the user set one
    draft: bool = False  # kept as the user goes, before they say that the scenes are good


def scenes(place: Place) -> Scenes:
    """What the analysis offers, once it has run."""
    if not place.scenes.exists():
        raise RequestError(409, "not_analysed")
    return load(place.scenes, Scenes)


def saved[M: Model](file: Path, kind: type[M]) -> M | None:
    """A part of the edit as it was saved. None: it never was."""
    try:
        return load(file, kind) if file.exists() else None
    except ValueError as e:
        raise ValueError(f"{file}: {e}") from None


def put[M: Model](file: Path, what: M) -> M:
    """Save a part of the edit."""
    save(file, what)
    log.info("%s saved: %s", file, what.model_dump())
    return what


def save_cut(place: Place, request: SaveRequest) -> Cut:
    """Save which take of each scene plays, and how fast."""
    cut = select(scenes(place), request.picks, request.speeds)
    try:
        was = load(place.cut, Cut)
    except (FileNotFoundError, ValueError):  # none yet, or one of another version
        was = None
    if was and was.model_copy(update={"saved_at": cut.saved_at}) == cut:
        cut = was  # the same cut stays as it was saved: what was checked on it still holds
    else:
        save(place.cut, cut)
        log.info("cut saved: %s", ", ".join(f"{c.scene}={c.take}@{c.speed}x" for c in cut.scenes))
    if not request.draft:
        projects.scenes_saved(place)
    return cut


def save_shots(place: Place, new: Shots) -> Shots:
    """Save what the user cut, put back and framed.

    What is said in the time that it adds is filled in here, from the transcript.
    """
    plans: list[Scenes | Cut] = [scenes(place)]
    heard = stage_result(place.transcript, Transcript).words if place.transcript.exists() else []
    for edges in new.edges:
        edges.words = [
            CaptionWord(text=w.text, start=w.start, end=w.end)
            for w in heard
            if edges.start <= (w.start + w.end) / 2 < edges.end
        ]
    if place.cut.exists():
        plans.append(load(place.cut, Cut))
    with tempfile.TemporaryDirectory() as d:  # a mistake is found before it is saved
        save(tried := Path(d) / "shots.json", new)
        for plan in plans:
            try:
                with_own_shots(plan, tried)
            except NothingLeftError:
                raise RequestError(400, "nothing_left") from None
            except ValueError as e:
                raise RequestError(400, "invalid", str(e)) from None
    return put(place.shots, new)


def sound_level(place: Place, settings: dict[str, str]) -> dict[str, float]:
    """The gains (dB) that bring the preview to its loudness, with these settings and without."""
    wav = place.voice
    if not wav.exists():
        raise RequestError(404, "not_analysed")
    try:
        s = Sound.model_validate(settings)
        on, off = level(wav, sound_filters(s)), level(wav, "anull")
    except ValueError as e:
        raise RequestError(400, "invalid", str(e)) from None
    # with the settings, and without them (the recording as it is, as loud)
    return {"on": round(s.loudness - on, 2), "off": round(s.loudness - off, 2)}


def level(wav: Path, af: str) -> float:
    """The integrated loudness (LUFS, EBU R128) of the mono `wav` through the ffmpeg filters `af`.

    On both channels, as in the reel.
    """
    r = subprocess.run(
        [
            *("ffmpeg", "-nostats", "-i", str(wav)),
            *("-af", f"pan=stereo|c0=c0|c1=c0,{af},ebur128=framelog=quiet", "-f", "null", "-"),
        ],
        capture_output=True,
        text=True,
        timeout=LEVEL_S,
    )
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if r.returncode or not found:
        raise ValueError(f"ffmpeg could not measure {wav.name}: {r.stderr.strip()[-300:]}")
    return float(found[-1])
