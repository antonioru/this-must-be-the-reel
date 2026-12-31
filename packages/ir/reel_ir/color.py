"""The colour correction and the skin smoothing: edit/color.json, and their tables.

The render and the preview of the page draw with the same tables.
"""

from __future__ import annotations

import itertools
import math

from pydantic import Field

from .base import Model
from .paths import DEFAULTS

LUMA = (0.2126, 0.7152, 0.0722)  # Rec. 709: what red, green and blue each add to brightness


class Color(Model):
    """The look of the reel (output/edit/color.json): the colour correction and the skin smoothing.

    The defaults leave the picture as it is; a new edit starts from the house look instead
    (house_look). Applied to every frame in this order: skin smoothing (skin_tables), then white
    balance and exposure (in linear light), then contrast, highlights and shadows (a curve), then
    saturation (color_tables).
    """

    exposure: float = Field(0.0, ge=-2, le=2, description="Stops: +1 doubles the light")
    contrast: float = Field(
        0.0, ge=-1, le=1, description="An S-curve around middle grey; below 0 flattens"
    )
    highlights: float = Field(
        0.0, ge=-1, le=1, description="Brightens (darkens) the upper tones; white stays white"
    )
    shadows: float = Field(
        0.0, ge=-1, le=1, description="Brightens (darkens) the lower tones; black stays black"
    )
    temperature: float = Field(
        0.0, ge=-1, le=1, description="Cooler (blue) to warmer (amber); 0: as recorded"
    )
    tint: float = Field(0.0, ge=-1, le=1, description="Greener to more magenta; 0: as recorded")
    saturation: float = Field(1.0, ge=0, le=2, description="0: black and white; 1: as recorded")
    smoothing: float = Field(
        0.0,
        ge=0,
        le=1,
        description="Smooths the skin: pores, fine lines and small blemishes "
        "fade, the eyes, brows, lips and stubble stay sharp; 0: off",
    )


def house_look() -> Color:
    """The colour that every new edit starts from: packages/defaults/color.json."""
    return Color.model_validate_json((DEFAULTS / "color.json").read_text())


def color_tables(c: Color) -> tuple[list[list[float]], list[list[float]]]:
    """The correction as (curves, matrix), for the render and the preview.

    For each of R, G, B the value (0-1) that each 8-bit level i/255 becomes, then a 3x3 matrix on
    (R, G, B). The renderer applies exactly these to every frame, and the page previews them as an
    SVG filter (feComponentTransfer, then feColorMatrix).
    """
    # ponytail: +-1 temperature / tint is +-1/4 stop on red and blue / on green; a camera-profile
    # white balance if this falls short
    gains = (2 ** (c.temperature / 4), 2 ** (-c.tint / 4), 2 ** (-c.temperature / 4))
    # white balance alone keeps grey as bright
    k = 2**c.exposure / sum(w * g for w, g in zip(LUMA, gains))
    curves = []
    for g in gains:
        curve = []
        for i in range(256):
            x = i / 255  # sRGB to linear light, the gains, and back
            lin = min(1.0, (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) * g * k)
            y = lin * 12.92 if lin <= 0.0031308 else 1.055 * lin ** (1 / 2.4) - 0.055
            # slope 1 + contrast at the middle
            y -= c.contrast * math.sin(2 * math.pi * y) / (2 * math.pi)
            # bumps that peak at 1/4 (shadows) and 3/4 (highlights): +-0.1 at full strength, 0 at
            # black and white
            y += 0.1 * 256 / 27 * (c.shadows * y * (1 - y) ** 3 + c.highlights * y**3 * (1 - y))
            curve.append(round(min(1.0, max(0.0, y)), 4))
        # a brighter input never comes out darker
        curves.append(list(itertools.accumulate(curve, max)))
    s = c.saturation
    matrix = [
        [round((1 - s) * w + (s if i == j else 0), 6) for j, w in enumerate(LUMA)]
        for i in range(3)
    ]
    return curves, matrix


# the smoothing's blur (a Gaussian's sigma) as a share of the source's width: 6.5 px of 1080
SKIN_BLUR = 0.006
# faint detail (pores, fine lines: a few levels of 255) goes; strong (eyes, brows, stubble) stays
SKIN_DETAIL = 0.05
# the blurred frame's redness (R minus luma) over which the mask goes from 0 to 1
SKIN_REDNESS = (0.01, 0.04)


def skin_tables(c: Color) -> tuple[list[float], list[float]]:
    """The skin smoothing as (removal, mask).

    The frame is blurred (a Gaussian of SKIN_BLUR) and its detail, the frame minus the blur, is
    taken away where there is skin: removal[k] (0-1) from a detail of +k/255 in a channel,
    -removal[k] from -k/255. At full smoothing a faint detail goes whole and a strong one stays.
    The skin is the mask, a row (r, g, b, offset) on the blurred frame clamped to 0-1: its redness.
    Applied before the colour correction. The renderer applies exactly these, and the page previews
    them in its SVG filter.
    """
    # ponytail: redness alone finds the skin. The walls, clothes, chair and hair of our first test
    # recording have none in its blue-purple light (40 frames measured), but a skin-toned wall or
    # brown hair would be smoothed too: mask with the face detector (visual.py's YuNet) if that
    # shows
    removal = [
        round(c.smoothing * k / 255 * math.exp(-((k / 255 / SKIN_DETAIL) ** 2)), 6)
        for k in range(256)
    ]
    lo, hi = SKIN_REDNESS
    mask = [round(v / (hi - lo), 4) for v in (1 - LUMA[0], -LUMA[1], -LUMA[2], -lo)]
    return removal, mask
