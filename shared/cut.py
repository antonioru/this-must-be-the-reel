"""The cut of the reel, edit/cut.json, and what the user changed over it, edit/shots.json.

The engine writes the automatic choices, the server the user's.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .analysis import Source
from .base import SCHEMA_VERSION, Model, now
from .scenes import CaptionWord, PlannedShot, Scenes, Stretch


class CutScene(Model):
    """One scene of the reel: the take that plays, how fast, its shots and its captions."""

    scene: str
    take: str
    # the take as the analysis found it (scenes.json): how a new analysis recognises it
    start: float
    end: float
    by: Literal["auto", "user"]  # auto: the analysis's pick, which a new analysis may change
    speed: float  # playback speed of the scene, 1..Scenes.max_speed
    speed_by: Literal["auto", "user"] = "auto"
    # what plays, in order: source spans, cuts and framing (zooms too), as planned for the take
    shots: list[PlannedShot]
    # the take's words, for the captions (the render keeps those its shots play)
    words: list[CaptionWord] = []
    # shots and words are automatic: a new analysis or a save from the page copies them from the
    # take again, over a hand edit here. A cut or a shot of your own goes in shots.json (Shots); a
    # wrong caption is corrected in the script, or, where the script has no word for it, respelled
    # there too (Shots.spelled; see engine/README.md)


class Cut(Model):
    """The cut of the reel (output/edit/cut.json): which take of each scene plays, and how fast.

    It also has how each of the shots is cut and framed, and the words for the captions. Shots that
    touch play as one clip; between clips, time is cut (a long pause shortened). With color.json
    and sound.json, everything the render reads.
    """

    schema_version: str = SCHEMA_VERSION
    source: Source  # the recording the shots come from
    output: tuple[int, int]  # width, height of the reel; the crops keep this aspect ratio
    analysed_at: str  # when the analysis the takes were picked from was made (its scenes.json)
    saved_at: str
    scenes: list[CutScene]  # in script order


class LeftOut(Stretch):
    """A stretch of the recording that the reel does not play."""

    note: str = ""


class Played(Stretch):
    """A stretch of the recording that plays, whatever is planned."""

    # what is said in it, for the captions; only an edge's count, outside its take's planned time
    words: list[CaptionWord] = []


class Smoothness(Model):
    """How calm the picture and the rhythm are, against what is planned.

    1, 1 and 0 are as planned.
    """

    closeups: float = Field(
        1,
        ge=0,
        le=1.5,
        description="how much closer the closer shots come: 1 as planned, 0 all as wide as the "
        "widest",
    )
    zooms: float = Field(
        1, ge=0, le=2, description="how far the slow zooms go: 1 as planned, 0 none"
    )
    pauses: float = Field(
        0, ge=-0.1, le=0.5, description="seconds more (below 0: less) that each pause keeps"
    )


class Spelled(Model):
    """A caption that reads another way than the analysis worked it out."""

    wrong: str  # as the captions write it: a word, or a few in a row
    right: str  # as they are to read


class Shots(Model):
    """What you cut out and framed yourself (output/edit/shots.json), over what is planned.

    It is yours or an agent's to write (engine/README.md shows how), or the page's. Another take
    never changes this file, and a new analysis only its edges, whose take can be no more: all else
    outlasts both. with_own_shots applies it.
    """

    schema_version: str = SCHEMA_VERSION
    cuts: list[LeftOut] = []  # left out of the reel, on top of the pauses the plan shortens
    # each shows in place of what is planned there; where two overlap, the later one
    shots: list[PlannedShot] = []
    # from where to where a take plays: a scene made longer or shorter at its ends. An edge is the
    # take's whose planned time it is about (take_of), so it holds when another take was picked in
    # between
    edges: list[Played] = []
    keeps: list[Played] = []  # what plays of the pauses that the plan shortens inside a take
    # of what is planned: your own shots stay as they are
    smoothness: Smoothness = Field(default_factory=Smoothness)
    # captions of your own (respelled): for words that the transcription heard wrong and the
    # analysis did not pair with the script's, so that they are captioned as heard. A word that the
    # script itself writes wrong is corrected in the script
    spelled: list[Spelled] = []


def select(sc: Scenes, picks: dict[str, str], speeds: dict[str, float] | None = None) -> Cut:
    """The cut for {scene id: take id} (and the user's {scene id: speed}).

    Each picked take has its shots as the analysis planned them. Every scene needs exactly one take
    of its own, and speeds stay within 1..sc.max_speed.
    """
    speeds = speeds or {}
    ids = [s.id for s in sc.scenes]
    if set(picks) != set(ids) or not set(speeds) <= set(ids):
        raise ValueError(
            f"need one pick per scene; missing {sorted(set(ids) - set(picks))}, "
            f"unknown {sorted((set(picks) | set(speeds)) - set(ids))}"
        )
    rows = []
    for s in sc.scenes:
        t = next((t for t in s.takes + s.excluded if t.take == picks[s.id]), None)
        if t is None:
            raise ValueError(f"scene {s.id} has no take {picks[s.id]}")
        v = speeds.get(s.id, t.speed)
        if not 1.0 <= v <= sc.max_speed:  # checked before rounding: 1.201 is over 1.2, not 1.2
            raise ValueError(f"scene {s.id}: speed {v} is outside 1-{sc.max_speed}")
        v = round(v, 2)
        rows.append(
            CutScene(
                scene=s.id,
                take=t.take,
                start=t.start,
                end=t.end,
                by="auto" if t.take == s.auto else "user",
                speed=v,
                speed_by="auto" if abs(v - t.speed) < 0.005 else "user",
                shots=t.shots,
                words=t.words,
            )
        )
    return Cut(
        source=sc.source,
        output=sc.output,
        analysed_at=sc.generated_at,
        saved_at=now(),
        scenes=rows,
    )
