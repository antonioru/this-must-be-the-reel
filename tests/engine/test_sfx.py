"""Sound effects (shared.SoundEffect, engine/video/sfx.py): what sfx.json may say, when each
effect is heard and stops, how loud, that the voice stays as it is and nothing clips, what the
analysis says of a library's sounds and what `reel sfx` proposes. Its sounds are made here, but for
the last test's; it needs ffmpeg, which reads them.
"""

import json
import plistlib
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
import pytest

from engine.video import render, sfx
from shared import (
    CaptionWord,
    Crop,
    Cut,
    CutScene,
    Overlays,
    PlannedShot,
    Reel,
    SoundEffects,
    Source,
)

RATE = render.RATE
RNG = np.random.default_rng(0)


def cut(length: float = 2) -> Cut:
    """Two scenes of `length` seconds in the reel: G10, from 10 s of the recording, and G30, from
    30 s of it, 1.2 times as fast and zooming in.
    """
    src = Source(
        path="x.mov",
        size_bytes=0,
        mtime=0,
        duration_s=600,
        fps=25,
        frame_count=15000,
        width=1080,
        height=1920,
        video_codec="none",
    )
    said = {
        10: [("Anthropic", 10.2, 10.6), ("makes", 10.6, 10.8), ("Claude,", 10.8, 11.2)],
        30: [("Claude", 30.6, 30.9), ("costs", 30.9, 31.2), ("$20.", 31.2, 31.8)],
    }
    return Cut(
        source=src,
        output=(720, 1280),
        analysed_at="",
        saved_at="",
        scenes=[
            CutScene(
                scene=f"G{a}",
                take=f"T{a}",
                start=a,
                end=a + length * v,
                by="auto",
                speed=v,
                words=[CaptionWord(text=w, start=s, end=e) for w, s, e in said[a]],
                shots=[
                    PlannedShot(
                        start=a,
                        end=a + length * v,
                        cut="start",
                        level="close",
                        crop=Crop(zoom=1, x=0.5, y=0.5),
                        crop_end=z,
                    )
                ],
            )
            for a, v, z in ((10, 1, None), (30, 1.2, Crop(zoom=1.1, x=0.5, y=0.5)))
        ],
    )


def icon(asset: str = "overlays/a.svg", **kw) -> dict:
    return {**dict(type="icon", asset=asset, at=10.4, dur=1.0), **kw}


# 20 s is not in the cut
OVERLAYS = [
    icon(),
    icon("overlays/b.svg", at=20),
    icon(at=31.2, enter_dur=0.5),
    icon("overlays/c.svg", at=None, dur=None, words="costs $20", until="scene"),
]


def tone(hz: float, s: float, level: float = 0.5) -> np.ndarray:
    return level * np.sin(2 * np.pi * hz * np.arange(round(s * RATE)) / RATE)


def hush(s: float) -> np.ndarray:
    return np.zeros(round(s * RATE))


def wav(file: Path, *parts: np.ndarray) -> None:
    with wave.open(str(file), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.concatenate(parts) * 32767).astype("<i2").tobytes())


def mixer(*entries: dict) -> sfx.Mixer:
    with tempfile.TemporaryDirectory() as d:
        wav(Path(d) / "beep.wav", hush(0.3), tone(1000, 0.2), hush(0.5))  # heard from 0.3 s on
        wav(Path(d) / "faint.wav", hush(0.1), tone(1000, 0.2, 0.01))  # the same, 34 dB fainter
        wav(Path(d) / "long.wav", tone(500, 6))
        wav(Path(d) / "high.wav", tone(3000, 6))
        wav(Path(d) / "silent.wav", hush(1))
        (Path(d) / "text.wav").write_text("not a sound")
        effects = SoundEffects.model_validate_json(json.dumps({"effects": entries}))
        return sfx.Mixer(
            render.timeline(cut()),
            effects,
            Overlays.model_validate_json(json.dumps({"overlays": OVERLAYS})),
            Path(d),
        )


def beep(**kw) -> dict:
    return {
        **dict(asset="beep.wav"),
        **({} if {"at", "overlay", "words", "scene"} & kw.keys() else {"at": 10.5}),
        **kw,
    }


def fx(*entries: dict) -> np.ndarray:
    """What the effects add to a silent reel, on one channel."""
    out = mixer(*entries)(np.zeros((4 * RATE, 2), np.float32))
    assert (out[:, 0] == out[:, 1]).all()
    return out[:, 0]


def heard(x: np.ndarray) -> list[tuple[float, float]]:
    """When something sounds: the spans within 40 dB of the loudest, with less than 20 ms between
    them joined.
    """
    on = np.nonzero(np.abs(x) > np.abs(x).max() / 100)[0]
    cuts = np.nonzero(np.diff(on) > 0.02 * RATE)[0]
    return [
        (round(a / RATE, 2), round(b / RATE, 2))
        for a, b in zip(on[np.r_[0, cuts + 1]], on[np.r_[cuts, len(on) - 1]])
    ]


def refused(entries: list[dict], *words: str) -> None:
    try:
        mixer(*entries)
    except ValueError as e:
        assert all(w in str(e) for w in words), e
    else:
        raise AssertionError(f"accepted: {entries}")


def test_format() -> None:
    for bad, word in (
        # one moment, and only one
        (dict(asset="beep.wav"), "one way"),
        (beep(at=1, words="makes"), "at and words"),
        (beep(event="landed"), "landed"),
        (beep(event="end"), "end"),
        (beep(words="makes", event="landed"), "landed"),
        (beep(nth=2), "nth"),
        (beep(scene="G10", nth=2), "nth"),
        (beep(play="loop"), "dur"),
        (beep(dur=0.5, fade_in=0.3, fade_out=0.3), "fades"),
        (beep(dur=0), "dur"),
        (beep(volume=20), "volume"),
        (beep(asset="beep.svg"), "asset"),
        (beep(words="..."), "words"),
        (beep(start=3), "start"),
    ):
        refused([bad], "effects.0", word)
    refused(
        [beep(), beep(asset="no.wav")], "effects.1 (no.wav): there is no file no.wav in this reel"
    )
    refused([beep(asset="text.wav")], "effects.0 (text.wav)", "not a sound")
    refused([beep(asset="silent.wav")], "effects.0 (silent.wav)", "silent")


def test_when() -> None:
    for entry, t in (
        # as an overlay's `at`
        (dict(at=10.5), 0.5),
        (dict(at=30.6), 2.5),
        (dict(at=29.8), 2),
        (dict(at=20), None),
        (dict(at=10.5, offset=0.25), 0.75),
        (dict(at=10.5, offset=-0.25), 0.25),
        (dict(at=30.6, offset=2), None),
        (dict(overlay="overlays/a.svg"), 0.4),
        (dict(overlay="overlays/a.svg", event="landed"), 0.4 + 0.8 * 0.4),
        (dict(overlay="overlays/a.svg", event="end"), 1.4),
        (dict(overlay="overlays/a.svg", nth=2), 3),
        (dict(overlay="overlays/a.svg", nth=2, event="landed"), 3 + 0.8 * 0.5),
        (dict(overlay="overlays/a.svg", nth=3), None),
        (dict(overlay="overlays/b.svg"), None),
        # by its words
        (dict(overlay="overlays/c.svg"), 2.76),
        (dict(overlay="overlays/c.svg", event="end", offset=-0.5), 3.5),
        # however it is written
        (dict(words="makes Claude"), 0.6),
        (dict(words="MAKES claude!", event="end"), 1.2),
        (dict(words="claude"), 0.8),
        (dict(words="Claude", nth=2), 2.5),
        (dict(words="Claude", nth=3), None),
        (dict(words="costs $20", event="end"), 3.5),
        (dict(words="Anthropic builds Claude"), None),
        (dict(scene="G30"), 2),
        (dict(scene="G10", event="end"), 2),
        (dict(scene="G99"), None),
    ):
        got = [round(h.start, 6) for h in mixer(beep(**entry)).heard]
        assert got == ([] if t is None else [round(t, 6)]), (entry, got)


def test_play() -> None:
    # from its moment, not 0.3 s later, for as long as it lasts
    assert heard(fx(beep())) == [(0.5, 0.7)]
    assert heard(fx(beep(asset="long.wav", dur=0.6))) == [(0.5, 1.1)]  # for its dur
    assert heard(fx(beep(asset="long.wav"))) == [(0.5, 4)]  # to the end of the reel at most
    # from its start at the earliest
    assert heard(fx(beep(asset="long.wav", at=10, offset=-1, dur=1.5))) == [(0, 0.5)]
    # again and again: the file is 1 s long
    assert heard(fx(beep(play="loop", dur=2.1))) == [(0.5, 0.7), (1.5, 1.7), (2.5, 2.6)]
    assert heard(fx(beep(), beep(words="Claude", nth=2))) == [(0.5, 0.7), (2.5, 2.7)]
    plain = fx(beep(asset="long.wav", dur=2))
    faded = fx(beep(asset="long.wav", dur=2, fade_in=0.4, fade_out=1))
    level = lambda x, t: np.abs(x[round(t * RATE) : round((t + 0.02) * RATE)]).max()
    for t, share in ((0.6, 0.25), (0.7, 0.5), (1.2, 1), (2, 0.5), (2.25, 0.25)):
        assert abs(level(faded, t) / level(plain, t) - share) < 0.06, (
            t,
            level(faded, t) / level(plain, t),
        )
    # no click at either end
    assert np.abs(np.diff(plain)).max() < 1.05 * np.abs(np.diff(plain[RATE : 2 * RATE])).max()


def test_volume() -> None:
    voice = render.Sound().loudness
    for volume in (0, -14):  # against the voice, whatever the level of the file
        for asset in ("beep.wav", "faint.wav", "long.wav"):
            got = sfx._loudest(
                np.repeat(fx(beep(asset=asset, volume=volume))[:, None], 2, 1).astype(np.float32)
            )
            assert abs(got - (voice + volume)) < 0.3, (asset, volume, got)


def test_voice_stays() -> None:
    peak = 10 ** (render.LIMIT_DB / 20)  # as loud as the render lets the voice be
    voice = np.clip(RNG.normal(0, 0.4, (4 * RATE, 2)), -peak, peak).astype(np.float32)
    kept = voice.copy()
    loud = [
        beep(asset=a, at=10.5, dur=1, volume=v)
        for a, v in (("long.wav", 6), ("high.wav", 6), ("beep.wav", 0))
    ]
    m = mixer(*loud)
    out = m(voice)
    assert (voice == kept).all()
    for a, b in ((0, 0.5), (1.5, 4)):  # nothing else is touched
        assert (
            out[round(a * RATE) : round(b * RATE)] == voice[round(a * RATE) : round(b * RATE)]
        ).all()
    # three at once, louder than the voice: nothing clips
    assert np.abs(out).max() <= sfx.CEILING + 1e-6
    alone = m(np.zeros_like(voice))
    assert np.abs(alone).max() <= sfx.CEILING + 1e-6
    # what was turned down is the effects: each sample of them, by 0 to 1 times
    added = out - voice
    full = sum(_placed(h.start, h.sound, len(voice)) for h in m.heard)
    assert (added * full >= -1e-6).all() and (np.abs(added) <= np.abs(full) + 1e-6).all()
    quiet = mixer(*({**e, "volume": -30} for e in loud))
    soft = voice * 0.5  # with room for both, not even the effects are turned down
    want = soft + sum(_placed(h.start, h.sound, len(voice)) for h in quiet.heard)
    assert np.allclose(quiet(soft), want, atol=1e-6)


def _placed(t: float, x: np.ndarray, n: int) -> np.ndarray:
    out = np.zeros((n, 2), np.float32)
    out[round(t * RATE) : round(t * RATE) + len(x)] = x
    return out


def proposed(
    overlays: list[dict], *stock: dict, mine: tuple = (), length: float = 2
) -> list[tuple]:
    library = sfx.Library(sounds=[sfx.Stock(**{"seconds": 1, "volume": -14, **s}) for s in stock])
    tl = render.timeline(cut(length))
    ov = Overlays.model_validate_json(json.dumps({"overlays": overlays}))
    return [
        (e.asset, round(sfx.when(e, tl, ov), 2), e.by)
        for e in sfx.propose(
            tl, ov, library, SoundEffects.model_validate({"effects": list(mine)}).effects
        )
    ]


def test_proposals() -> None:
    bell = dict(file="bell.wav", on=["confetti", "🎉"])
    pop = dict(file="pop.wav", on=["meme", "graphic"])
    party = [
        icon(confetti=True),
        dict(type="text", text="so 🎉 good", at=36, dur=1),
        icon(at=40, side="top"),
    ]
    # by what an overlay is or shows, as it lands; the more telling sound first; none within 4 s of
    # another
    assert proposed(party, pop, bell, length=20) == [
        ("sfx/pop.wav", 0.72, "auto"),
        ("sfx/pop.wav", 25.32, "auto"),
    ]
    assert proposed(party, bell, pop, length=20) == [
        ("sfx/bell.wav", 0.72, "auto"),
        ("sfx/bell.wav", 25.32, "auto"),
    ]
    assert proposed(party[2:], bell, pop, length=20) == [("sfx/pop.wav", 28.64, "auto")]
    # it fades in: no pop, but what goes with a reveal, as it starts
    assert proposed([icon(enter="fade-in")], pop) == []
    assert proposed([icon(enter="fade-in"), icon(at=36)], dict(file="a.wav", on=["reveal"])) == [
        ("sfx/a.wav", 0.4, "auto")
    ]
    # over the face it is a meme, in a pause; while something is said it is not
    meme = dict(position="overlapping", enter="fade-in", dur=0.6)
    assert proposed([icon(at=11.32, **meme)], pop) == [("sfx/pop.wav", 1.64, "auto")]
    assert proposed([icon(at=10.9, **meme)], pop) == []
    gif = dict(type="meme", asset="overlays/shrug.gif", layout="centred", enter="fade-in", dur=0.6)
    assert (
        proposed([dict(gif, at=11.32)], pop) == [("sfx/pop.wav", 1.64, "auto")]
        and proposed([dict(gif, at=10.9)], pop) == []
    )
    # by the words: as they end, or on an overlay that shows them; whole words only
    assert proposed([], dict(file="a.wav", on=["makes Claude"])) == [("sfx/a.wav", 1.2, "auto")]
    assert proposed(
        [dict(type="text", text="ONE more", at=31.2)], dict(file="a.wav", on=["one"])
    ) == [("sfx/a.wav", 3.32, "auto")]
    assert proposed([], dict(file="a.wav", on=["cost"])) == []  # "costs" is another word
    # by the picture, and never when it goes with nothing
    assert proposed([], dict(file="a.wav", on=["scene"])) == [("sfx/a.wav", 2, "auto")]
    assert proposed([], dict(file="a.wav", on=["zoom"])) == [("sfx/a.wav", 2, "auto")]
    assert proposed(party, dict(file="a.wav")) == []
    # yours stay, and none is proposed near them
    own = dict(asset="sfx/own.wav", at=12, note="mine")
    assert proposed(party, bell, pop, mine=(own,), length=20) == [
        ("sfx/own.wav", 2, "user"),
        ("sfx/bell.wav", 25.32, "auto"),
    ]


def test_analyse() -> None:
    # a sound can be named for any cue
    assert set(sfx.CUES) <= {word for names in sfx.NAMES for word in names.split()}
    with tempfile.TemporaryDirectory() as d:
        folder, out = Path(d) / "library/sfx", Path(d) / "output/sounds.json"
        folder.mkdir(parents=True)
        for name, hz, s in (
            ("boom.wav", 30, 2),
            ("zoom-in.wav", 1000, 2),
            ("pop2.wav", 1000, 0.1),
            ("CashIn.wav", 1000, 2),
            ("cash 2.wav", 1000, 2),
            ("Thumbs_up.wav", 1000, 0.2),
        ):
            wav(
                folder / name,
                hush(0.3),
                tone(hz, s, 0.01 if name == "cash 2.wav" else 0.5),
                hush(0.5),
            )
        wav(folder / "silent-pop.wav", hush(1))
        (folder / "pop.txt").write_text("not a sound")
        # what each goes with, by its name, the most telling first. A click gets less than a bell,
        # as it seems louder, whatever the level of its file; a deep sound, which the ear hardly
        # hears, no more than the highest volume
        got = [
            (s.file, s.on[:1], s.seconds, s.volume, s.by) for s in sfx.analyse(folder, out).sounds
        ]
        assert got == [
            ("Thumbs_up.wav", ["👍"], 0.2, -16, "auto"),
            ("CashIn.wav", ["💰"], 2, -13, "auto"),
            ("cash 2.wav", ["💰"], 2, -13, "auto"),
            ("pop2.wav", ["meme"], 0.1, -18, "auto"),
            ("zoom-in.wav", ["zoom"], 2, -13, "auto"),
            ("boom.wav", [], 2, -12, "auto"),
        ], got
        # where it is from, as far as its file says; of two for the same moments, first the one
        # that needs no credit
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=1000:d=0.1",
                "-metadata",
                "title=Plop",
                "-metadata",
                "artist=Ann",
                "-metadata",
                "copyright=CC0 1.0",
                str(folder / "pop9.mp3"),
            ],
            check=True,
        )
        # macOS notes where a file came from, and neither a key nor a person's name is kept
        if mac := shutil.which("xattr"):
            for name, came in (
                (
                    "pop2.wav",
                    [
                        "https://cdn.freesound.org/sounds/0/123.wav?filename=123__ann_b__big-pop.wav&md5=key",
                        "https://freesound.org/",
                    ],
                ),
                (
                    "cash 2.wav",
                    ["https://example.com/coin.wav?key=1", "https://example.com/", "Ann's phone"],
                ),
            ):
                subprocess.run(
                    [
                        mac,
                        "-wx",
                        "com.apple.metadata:kMDItemWhereFroms",
                        plistlib.dumps(came).hex(),
                        str(folder / name),
                    ],
                    check=True,
                )
        # what you changed stays, if you say so; a sound that is gone goes
        saved = {s["file"]: s for s in json.loads(out.read_text())["sounds"]}
        saved["boom.wav"].update(on=["🚀"], volume=-20, by="user")
        saved["zoom-in.wav"].update(volume=-1)
        out.write_text(json.dumps({"sounds": list(saved.values())}))
        (folder / "CashIn.wav").unlink()
        again = sfx.analyse(folder, out).sounds
        assert sfx.Library.model_validate_json(out.read_text()).sounds == again
        assert [s.file for s in again] == [
            "Thumbs_up.wav",
            "cash 2.wav",
            "pop9.mp3",
            "pop2.wav",
            "zoom-in.wav",
            "boom.wav",
        ]
        assert (again[-1].on, again[-1].volume, again[-2].volume) == (["🚀"], -20, -13)
        page, freesound = (
            (
                "https://example.com/coin.wav https://example.com/",
                "big-pop by ann_b, https://freesound.org/s/123/",
            )
            if mac
            else ["source not in the file"] * 2
        )
        assert [s.credit for s in again[:4]] == [
            "source not in the file, licence not in the file",
            f"{page}, licence not in the file",
            "Plop by Ann, CC0 1.0",
            f"{freesound}, licence not in the file",
        ]


def test_sounds_of_another_version(tmp_path) -> None:
    """A sounds.json that cannot be read, such as one that another version of the app wrote, is set
    aside. It stopped every analysis.
    """
    folder, out = tmp_path / "sfx", tmp_path / "sounds.json"
    folder.mkdir()
    wav(folder / "pop.wav", tone(1000, 0.2))
    old = '{"sounds": [], "no_such_field": 1}'
    out.write_text(old)
    assert [s.file for s in sfx.analyse(folder, out).sounds] == ["pop.wav"]
    assert (tmp_path / "sounds.unreadable.json").read_text() == old


def test_write() -> None:
    with tempfile.TemporaryDirectory() as d:
        edit, folder, sounds = Path(d) / "edit", Path(d) / "library", Path(d) / "sounds.json"
        here = Reel(None, edit, Path(d) / "analysis")
        edit.mkdir()
        folder.mkdir()
        wav(folder / "sparkle.wav", tone(1000, 0.2))
        wav(folder / "other.wav", tone(1000, 0.2))
        (edit / "cut.json").write_text(cut(20).model_dump_json())
        (edit / "overlays.json").write_text(json.dumps({"overlays": [icon(confetti=True)]}))
        for _ in range(2):  # again: it replaces what it proposed, it does not add to it
            sfx.write(here, folder)
            (one,) = SoundEffects.model_validate_json((edit / "sfx.json").read_text()).effects
            stock = sfx.Library.model_validate_json(sounds.read_text()).sounds[0]
            assert (one.asset, one.overlay, one.event, one.volume, one.by) == (
                "sfx/sparkle.wav",
                "overlays/a.svg",
                "landed",
                stock.volume,
                "auto",
            ) and stock.credit in one.note
            assert (edit / one.asset).read_bytes() == (folder / "sparkle.wav").read_bytes()
        saved = json.loads((edit / "sfx.json").read_text())
        saved["effects"] = [
            {**saved["effects"][0], "by": "user", "volume": -9},
            beep(asset="sfx/mine.wav", at=36),
        ]
        (edit / "sfx.json").write_text(json.dumps(saved))
        sfx.write(here, folder)  # what you changed or added stays
        kept = SoundEffects.model_validate_json((edit / "sfx.json").read_text()).effects
        assert [(e.asset, e.volume, e.by) for e in kept] == [
            ("sfx/sparkle.wav", -9, "user"),
            ("sfx/mine.wav", -14, "user"),
        ]
        # a close-up framed by hand (shots.json) is one of the reel's, as the render shows it
        own = PlannedShot(
            start=14, end=15, cut="beat", level="close", crop=Crop(zoom=1.5, x=0.5, y=0.5)
        )
        (edit / "shots.json").write_text(json.dumps({"shots": [own.model_dump()]}))
        (edit / "sfx.json").unlink()
        (folder / "sparkle.wav").rename(folder / "beat.wav")
        sfx.write(here, folder)
        (one,) = SoundEffects.model_validate_json((edit / "sfx.json").read_text()).effects
        assert (one.asset, one.at) == ("sfx/beat.wav", 14)


def test_library() -> None:
    """The user's own sounds: each can be played, and none is louder or fainter than an effect
    should be.
    """
    folder = Path(__file__).parents[2] / "library/sfx"
    if not folder.is_dir():
        pytest.skip("there is no library/sfx/ here: it is not part of the repository")
    with tempfile.TemporaryDirectory() as d:
        sounds = sfx.analyse(folder, Path(d) / "sounds.json").sounds
    assert {s.file for s in sounds} >= {
        f.name for f in folder.iterdir() if f.suffix in (".wav", ".mp3")
    } and sounds
    assert all(s.seconds >= 0.1 and -20 <= s.volume <= sfx.MOST_DB for s in sounds), sounds
