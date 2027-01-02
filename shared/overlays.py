"""What shows over the talking head: edit/overlays.json, and edit/faces.json to place it."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .base import SCHEMA_VERSION, Model


class Faces(Model):
    """Where the presenter's face is in the recording (output/edit/faces.json).

    The overlays are placed by it. `reel analyze` measures it; it is not for editing.
    """

    schema_version: str = SCHEMA_VERSION
    # each face found, about 5 a second, in order: when (s), its centre x and y, its width and
    # height (shares of the recording's frame)
    faces: list[tuple[float, float, float, float, float]]


class _Overlay(Model):
    """What every overlay has in common: when it shows, how it comes in and goes.

    It always comes in with an animation: there is no way to have none.
    """

    # when it appears, in one of two ways: as words are said, whatever take says them, or at a
    # second of the recording, as cut.json times the words: then it is left out when its scene
    # plays another take
    # said one after the other, as a sound effect's: "makes Claude"
    words: str | None = Field(None, pattern=r"\w")
    nth: int = Field(1, ge=1)  # which time, when the reel says them more than once
    # which moment of the words. cut: the cut nearest to their start
    event: Literal["start", "end", "cut"] = "start"
    at: float | None = Field(None, ge=0)
    # until when, in one of two ways. dur: seconds of the reel, its entrance included; 2 when
    # neither is given. until: "cut", the next cut; "scene", the end of its scene; or words, the
    # next time they are said
    dur: float | None = Field(None, gt=0)
    until: str | None = Field(None, pattern=r"\w")
    enter: Literal["slide-in", "fade-in"] = "slide-in"
    # the edge of the frame a slide-in comes from
    side: Literal["left", "right", "top", "bottom"] = "left"
    enter_dur: float = Field(0.4, ge=0.2)  # seconds the entrance takes
    # seconds the fade at its end takes; 0: none, it goes with the cut
    exit_dur: float = Field(0.2, ge=0)
    # auto: proposed and not decided yet; user: kept, or made by hand
    by: Literal["auto", "user"] = "user"
    note: str = ""  # for whoever reads the file: what it is for, where its picture is from

    @model_validator(mode="after")
    def _makes_sense(self) -> Self:
        if (self.words is None) == (self.at is None):
            raise ValueError(
                "say when it appears in one way: words or at"
                + (" (this has both)" if self.words else "")
            )
        if self.words is None and (self.nth > 1 or self.event != "start"):
            raise ValueError("nth and event are for words, not for at")
        if self.until is None and self.dur is None:
            self.dur = 2.0
        elif self.until is not None and self.dur is not None:
            raise ValueError("say how long it stays in one way: dur or until (this has both)")
        if self.dur is not None and self.dur <= self.enter_dur:
            raise ValueError(
                f"dur ({self.dur} s) must be longer than enter_dur ({self.enter_dur} s), "
                "or it would be gone before it is in place"
            )
        return self


class _ByHead(_Overlay):
    """What an icon and a text have in common as well: their place by the head, and their size."""

    # above: above the head; overlapping: over the head; both keep still. tracking: above the head,
    # following it
    position: Literal["above", "overlapping", "tracking"] = "above"
    # or by something else than the head, a hand: where its centre is, as (second of the recording,
    # x, y), x and y as shares of the recording's frame; straight from one to the next, and still
    # before the first and after the last
    path: list[tuple[float, float, float]] = []
    # moved from there to the right and down, by these shares of the frame's width and height
    offset: tuple[Annotated[float, Field(ge=-1, le=1)], Annotated[float, Field(ge=-1, le=1)]] = (
        0,
        0,
    )
    # a share of the frame's width; the height follows the picture
    width: float = Field(0.3, gt=0, le=1)

    @model_validator(mode="after")
    def _goes_on(self) -> Self:
        if any(a[0] >= b[0] for a, b in zip(self.path, self.path[1:])):
            raise ValueError("path: each point must be later than the one before it")
        # its places are those of one take, and words may be said in another
        if self.path and self.at is None:
            raise ValueError(
                "a path is places at seconds of the recording: say when with at, not with words"
            )
        return self


class Icon(_ByHead):
    """An image: a logo, a symbol, a picture."""

    type: Literal["icon"]
    # the file, from the edit folder: "overlays/claude.svg"
    asset: str = Field(pattern=r"(?i)\.(svg|png)$")
    confetti: bool = False  # a burst of confetti from behind it as it lands


class Text(_ByHead):
    """A string in the captions' style (white in a black outline): words, an emoji, or both."""

    type: Literal["text"]
    text: str = Field(pattern=r"\S")


class Meme(_Overlay):
    """An animated GIF, or a still picture (a PNG).

    It covers its layout's part of the frame: scaled, never stretched, until it does, and what
    sticks out is cropped, as much on one side as on the other. A GIF plays at its own pace for as
    long as its dur says: from its start again when it is shorter, cut off when it is longer.
    """

    type: Literal["meme"]
    # the file, from the edit folder: "overlays/shrug.gif"
    asset: str = Field(pattern=r"(?i)\.(gif|png)$")
    # full-screen: the whole frame. top-half: its upper half, and the picture moves down, so that
    # the presenter's face is in the lower one. centred: the middle, with the picture all around
    layout: Literal["full-screen", "top-half", "centred"]
    # what shows where the picture is clear, as behind an article's page: a picture of the edit,
    # "overlays/pattern-stars.png", side by side as often as it takes, which moves to the lower
    # right all the time. Without one, that is white
    pattern: str | None = Field(None, pattern=r"(?i)^overlays/[^/\\]+\.(png|jpe?g|webp)$")


Overlay = Annotated[Icon | Text | Meme, Field(discriminator="type")]


class Overlays(Model):
    """The icons, texts and memes over the talking head (output/edit/overlays.json).

    They are drawn in this order, under the captions. They are yours or an agent's to write
    (engine/video/OVERLAYS.md shows how); the analysis starts the file empty and never changes it.
    """

    schema_version: str = SCHEMA_VERSION
    overlays: list[Overlay] = []
