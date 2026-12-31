"""The sound effects over the voice: edit/sfx.json."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import Field, model_validator

from .base import SCHEMA_VERSION, Model


class SoundEffect(Model):
    """A sound over the voice.

    When it is heard is said in one way: at a second of the recording, like an overlay, or with
    something of the reel it then stays with, wherever that moves: an overlay, words that are said,
    a scene.
    """

    # the file, from the edit folder: "sfx/sparkle.wav"
    asset: str = Field(pattern=r"(?i)\.(wav|mp3|m4a|aac|ogg|opus|flac|aiff?)$")
    at: float | None = Field(None, ge=0)  # seconds of the recording, as cut.json times the words
    # an overlay: its asset or its text, as overlays.json has it
    overlay: str | None = Field(None, pattern=r"\S")
    # words said one after the other: "makes Claude"
    words: str | None = Field(None, pattern=r"\w")
    scene: str | None = Field(None, pattern=r"\S")  # a scene of cut.json: "G05"
    # which one, when overlays.json has that overlay, or the reel says the words, more than once
    nth: int = Field(1, ge=1)
    # which moment of the overlay, words or scene. landed: an overlay is in place (its confetti
    # bursts)
    event: Literal["start", "landed", "end"] = "start"
    # seconds of the reel after that moment; before it, when negative
    offset: float = Field(0, ge=-10, le=10)
    # seconds of the reel it plays for; none: as long as the sound lasts
    dur: float | None = Field(None, gt=0)
    # dB against the voice: 0 is as loud as the voice, whatever the file's own level (its loudest
    # 0.4 s is measured)
    volume: float = Field(-14, ge=-60, le=6)
    fade_in: float = Field(0, ge=0)  # seconds
    fade_out: float = Field(0, ge=0)
    play: Literal["once", "loop"] = "once"  # loop: over and over, for its dur
    # auto: proposed (by `reel sfx` or the creative analysis) and not decided yet: both replace it
    # when they run again
    by: Literal["auto", "user"] = "user"
    note: str = ""  # for whoever reads the file: what it is for, where its sound is from

    @model_validator(mode="after")
    def _makes_sense(self) -> Self:
        when = [k for k in ("at", "overlay", "words", "scene") if getattr(self, k) is not None]
        if len(when) != 1:
            raise ValueError(
                "say when it is heard in one way: at, overlay, words or scene"
                + (f" (this has {' and '.join(when)})" if when else "")
            )
        if (
            self.event == "landed"
            and self.overlay is None
            or self.event == "end"
            and self.at is not None
        ):
            raise ValueError(f"{when[0]} has no event {self.event!r}")
        if self.nth > 1 and self.overlay is None and self.words is None:
            raise ValueError(f"nth is for an overlay or words, not for {when[0]}")
        if self.play == "loop" and self.dur is None:
            raise ValueError("a loop needs a dur: how long it plays")
        if self.dur is not None and self.fade_in + self.fade_out > self.dur:
            raise ValueError(
                f"the fades ({self.fade_in} s + {self.fade_out} s) are longer than dur "
                f"({self.dur} s)"
            )
        return self


class SoundEffects(Model):
    """The sounds over the voice (output/edit/sfx.json), mixed on top of it.

    The voice itself stays as it is. The sounds may overlap. `reel sfx` proposes some; you or an
    agent write, change and remove them (apps/pipeline/SFX.md shows how).
    """

    schema_version: str = SCHEMA_VERSION
    effects: list[SoundEffect] = []
