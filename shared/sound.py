"""The sound of the voice: edit/sound.json, and the ffmpeg filters that it stands for."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .base import Model


def _knob(
    default: float,
    lo: float,
    hi: float,
    unit: str,
    title: str,
    description: str,
    log: bool = False,
) -> Any:  # noqa: ANN401  as pydantic's own Field
    """A setting of the page: its range, unit and label, and whether its slider is logarithmic."""
    return Field(
        default,
        ge=lo,
        le=hi,
        title=title,
        description=description,
        json_schema_extra={"unit": unit, "log": log},
    )


class Sound(Model):
    """The sound of the voice (output/edit/sound.json), from the EQ to the level of the reel.

    The analysis proposes it for each recording, to make the voice sound like the reference reels'
    (engine.analysis.voice_sound); the page changes it. Applied to the whole reel in this order: a
    high-pass, a low shelf, a peaking band and a high shelf (ffmpeg's highpass, lowshelf, equalizer
    and highshelf: the RBJ cookbook filters, which browsers' BiquadFilterNode computes the same
    way), a gate that turns down what is quieter than `gate_threshold` by up to `gate_range`
    (ffmpeg's agate, GATE), ffmpeg's compressor (acompressor: RMS detection, a 9 dB soft knee), one
    gain that brings the reel to `loudness`, and a limiter that keeps the peaks under -1.5 dBFS.
    The defaults leave the voice as recorded, but for its level.
    """

    by: Literal["auto", "user"] = Field(
        "auto", description="auto: the analysis's proposal; user: saved in the page"
    )
    highpass: float = _knob(
        20,
        20,
        300,
        "Hz",
        "high-pass",
        "Cuts what is below (20 Hz: nothing you can hear)",
        log=True,
    )
    low_freq: float = _knob(
        200, 50, 1000, "Hz", "low shelf", "Boosts or cuts what is below", log=True
    )
    low_gain: float = _knob(0, -12, 12, "dB", "low gain", "The low shelf's boost (below 0: cut)")
    mid_freq: float = _knob(
        3000, 100, 12000, "Hz", "band", "The middle of the peaking band", log=True
    )
    mid_gain: float = _knob(0, -12, 12, "dB", "band gain", "The band's boost (below 0: cut)")
    mid_q: float = _knob(
        1, 0.3, 8, "", "band Q", "How narrow the band is: 1.4 spans an octave", log=True
    )
    high_freq: float = _knob(
        6000, 1000, 16000, "Hz", "high shelf", "Boosts or cuts what is above", log=True
    )
    high_gain: float = _knob(
        0, -12, 12, "dB", "high gain", "The high shelf's boost (below 0: cut)"
    )
    gate_threshold: float = _knob(
        -70,
        -90,
        -30,
        "dBFS",
        "gate",
        "The gate turns down what is quieter: the room and the noises between words",
    )
    gate_range: float = _knob(
        0, -40, 0, "dB", "gate range", "How far down the gate turns it (0: no gate)"
    )
    threshold: float = _knob(
        -30, -60, 0, "dBFS", "compressor", "The compressor turns down what is louder"
    )
    ratio: float = _knob(
        1,
        1,
        20,
        ":1",
        "ratio",
        "2: what is 2 dB over the threshold comes out 1 dB over; 1: no compression",
        log=True,
    )
    attack: float = _knob(
        20, 1, 200, "ms", "attack", "How fast the compressor turns down", log=True
    )
    release: float = _knob(250, 10, 2000, "ms", "release", "How fast it lets go", log=True)
    loudness: float = _knob(
        -15.5, -30, -6, "LUFS", "loudness", "The level of the whole reel (the references: -15.5)"
    )


# The gate's slope and timing, the same for every recording; chosen on our first test recording.
# agate follows the peaks of the squared sound: it opens within a fraction of a millisecond (attack
# 1), so no word's start is softened, and lets go over about 0.1 s (release 50): inside the pauses
# the edit leaves (0.14-0.35 s), yet after a word's tail has died away. A slower release leaves
# those pauses open; a faster one cuts into the tails. Under the threshold (ratio 3), a steady tone
# 1 dB under it loses 0.15 dB, 3 dB under 2.9 dB, 6 dB under 13 dB, and 4 dB more for every dB
# lower, down to the range.
GATE = "ratio=3:attack=1:release=50"


def sound_filters(s: Sound) -> str:
    """The ffmpeg filters of `s` up to the compressor, for a 48 kHz voice.

    The gain to `loudness` and the limiter come after them (they depend on the whole reel:
    engine.video.render). A browser hears the same with BiquadFilterNodes set to these values (a
    high-pass's Q in dB there: -3.0103) and ports of agate and acompressor (ui). A gate_range
    of 0 dB passes the sound as it is.
    """

    def share(db: float) -> str:  # of full scale, as agate and acompressor take a level
        return f"{10 ** (db / 20):.6g}"

    return ",".join(
        (
            f"highpass=f={s.highpass}:t=q:w=0.7071",
            f"lowshelf=f={s.low_freq}:g={s.low_gain}:t=s:w=1",
            f"equalizer=f={s.mid_freq}:t=q:w={s.mid_q}:g={s.mid_gain}",
            f"highshelf=f={s.high_freq}:g={s.high_gain}:t=s:w=1",
            f"agate=threshold={share(s.gate_threshold)}:range={share(s.gate_range)}:{GATE}",
            f"acompressor=threshold={share(s.threshold)}:ratio={s.ratio}"
            f":attack={s.attack}:release={s.release}",
        )
    )
