"""The creative analysis: what it did, and what the user made of it (projects/<slug>/creative/)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import paths
from .base import Model
from .library import comes_from
from .overlays import Icon, Meme, Overlay, Text
from .project import SLUG, Project
from .sfx import SoundEffect

log = logging.getLogger(__name__)


def entry_key(e: Icon | Text | Meme | SoundEffect) -> str:
    """What an entry of overlays.json or sfx.json is called in every file and route.

    And its frames. It follows what the entry shows or plays, not who decided on it (by) nor its
    note. Two identical entries share one.
    """
    return hashlib.sha1(
        e.model_dump_json(exclude={"by", "note"}, exclude_none=True).encode()
    ).hexdigest()[:12]


def name_of(e: Icon | Text | Meme | SoundEffect) -> str:
    """What an entry is called in what we say of it: a text's words, or its file.

    A sound names its overlay so too (SoundEffect.overlay).
    """
    return e.text if isinstance(e, Text) else e.asset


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
    # the reel with it in place: "check/<key>.jpg"; None: not drawn yet, or a sound
    frame: str | None = None
    frame_end: str | None = None  # a meme's: near its end
    # an overlay's place, for a preview that draws it over the playing recording: from a second of
    # the reel on, its centre, its width and height (shares of the frame), and how far down it
    # moves the picture
    track: list[tuple[float, float, float, float, float, float]] = []
    # what such a preview shows or plays: an icon's or a text's picture, a sound as it is heard;
    # "check/<key>.png", ".wav"
    media: str | None = None


class LeftOutEntry(Model):
    """An entry whose moment is not in the reel: it does not show, and nothing stops."""

    key: str
    name: str
    why: str


class Warned(Model):
    """Something about an entry that the user may want to know: "Already used in <reel>."."""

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
    # the saved_at of the cut.json it was made for: another one means it is out of date
    cut_saved_at: str
    ok: bool  # nothing refused
    refused: list[Refused]
    left_out: list[LeftOutEntry]
    warnings: list[Warned]
    overlays: list[ShownEntry]
    sounds: list[ShownEntry]
    lines: list[Line]
    amount: Amount


class About(Model):
    """What the user has in front of them."""

    at: float | None = None  # the recording's second that shows
    scene: str | None = None
    key: str | None = None  # the overlay or sound that is open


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
    """The articles that the user pasted into the page (creative/links.json).

    Only these are opened: never an address of Claude's own.
    """

    links: list[Link] = Field([], max_length=MOST_LINKS)


class Added(Model):
    """An entry the run put in the edit."""

    key: str
    kind: Literal["overlay", "sound"]
    name: str
    note: str
    made_by: str | None = None  # what its picture or sound was made from: "make/mug.svg.json"


# the looks a reel's icons can have, by the names that styles.py of the creative-analysis skill
# gives its pens
IconStyle = Literal["hand", "8-bit"]


class Report(Model):
    """How the last creative analysis went (creative/report.json).

    A run that failed writes none.
    """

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
    """What the user turned down (creative/removed.json).

    It can be put back, and is not proposed again.
    """

    overlays: list[Overlay] = []
    effects: list[SoundEffect] = []


def memes_used(but: Path | None = None) -> dict[str, list[str]]:
    """The memes of the library that a reel already uses: {file name: the reels}.

    Leaves out the reel in the folder `but` (a project, or an edit). Looks in every project and in
    output/edit*/, so it cannot know of a reel made elsewhere.
    """
    edits = [
        f
        for f in paths.projects_dir().glob("*/edit/overlays.json")
        if re.fullmatch(SLUG, f.parts[-3])
    ]
    used: dict[str, list[str]] = {}
    memes = sorted(
        m
        for m in paths.library_dir().glob("memes/*")
        if m.is_file() and not m.name.startswith(".")
    )
    for f in sorted(edits) + sorted(paths.ROOT.glob("output/edit*/overlays.json")):
        edit = f.parent
        if but and but.resolve() in (edit.resolve(), edit.parent.resolve()):
            continue
        try:
            named = {
                Path(o["asset"]).stem
                for o in json.loads(f.read_text())["overlays"]
                if o.get("asset", "").startswith("overlays/")
            }
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            # that reel's trouble, not this one's
            log.warning("%s: its memes are not counted as used: %s", f, e)
            continue
        try:
            where = Project.load(edit.parent).name if f in edits else f"output/{edit.name}"
        except (OSError, ValueError):  # no readable project.json: its memes are used all the same
            where = edit.parent.name
        # ponytail: by name, so a "cat.gif" is also found in "cat-tail.png"; record each picture's
        # source if that shows
        for m in memes:
            if any(comes_from(n, m.stem) for n in named):
                used.setdefault(m.name, []).append(where)
    return used
