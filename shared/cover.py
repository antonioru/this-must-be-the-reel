"""The cover, the still for the reel's post: cover/cover.json."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .base import SCHEMA_VERSION, Model


class CoverItem(Model):
    """Something on the cover: a picture of the reel, a speech bubble or a name tag.

    The last two are lettered by hand.
    """

    kind: Literal["sticker", "bubble", "tag"]
    # a sticker's file: "overlays/x.svg", of the edit, or "cover/x.svg", of the cover's own folder
    asset: str | None = Field(None, pattern=r"(?i)^(overlays|cover)/[^./\\][^/\\]*\.(svg|png)$")
    # what the other two say, a line each; a tag's first of several is its heading
    text: str = Field("", max_length=80)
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
            raise ValueError(
                f"write something in the {'name tag' if self.kind == 'tag' else 'speech bubble'}"
            )
        return self


class Cover(Model):
    """cover/cover.json: the still for the reel's post (engine/creative/cover.py draws it)."""

    schema_version: str = SCHEMA_VERSION
    at: float = Field(ge=0)  # the photo: seconds of the recording, any moment of it
    zoom: float = Field(1, ge=0.6, le=2)  # how close, from the face at its usual size
    cutout: bool = True  # the presenter cut out like a sticker, in front of the headline
    headline: str = Field("", max_length=80)  # a line each; the last of several is amber
    items: list[CoverItem] = Field([], max_length=12)  # drawn in this order
    with_video: bool = True  # every export makes it too, beside the video
