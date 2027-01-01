"""What Claude draws and makes sounds of by requests (engine/creative/make_assets.py,
web_search.Maker): what comes of a list, and what is refused.
"""

import json
import re
import tempfile
import wave
from pathlib import Path
from unittest import mock

import numpy as np

from engine.creative import make_assets, web_search
from shared import ROOT

MUG = [
    {"band": [[70, 20], [110, 40], [75, 70]], "color": "cream"},
    {"box": [0, 0, 80, 90, 14], "color": "cream"},
    {"heart": [40, 40, 30], "color": "red"},
    {
        "group": {
            "x": 40,
            "y": -30,
            "turn": 20,
            "size": 0.5,
            "shapes": [{"line": [[0, 0], [0, 30]]}],
        }
    },
    {"write": ["GO", 20, 60, 18]},
    {"dot": [20, 20, 4]},
    {"dash": [10, 100, 0, 20]},
    {"circle": [40, 40, 34, 34], "color": "none"},
]
BAR = {
    "layout": "top-half",
    "seconds": 0.8,
    "page": "#f1e6d2",
    "parts": [
        {
            "steps": [
                {
                    "at": 0,
                    "x": 100,
                    "y": 200,
                    "draw": [{"box": [0, 0, 40, 60, 4], "color": "red"}],
                },
                {"at": 0.4, "draw": [{"box": [0, 0, 400, 60, 4], "color": "red"}]},
            ]
        },
        {
            "steps": [
                {
                    "at": 0.2,
                    "x": 360,
                    "y": 500,
                    "draw": [{"circle": [0, 0, 60, 60], "color": "purple"}],
                }
            ],
            "until": 0.6,
        },
    ],
}
TICK = [
    {"wave": "sine", "hz": [880, 440], "dur": 0.1},
    {"wave": "noise", "hz": [2000, 8000], "at": 0.05, "dur": 0.05, "loud": 0.4},
]


def refused(what, *args) -> str:
    try:
        what(*args)
    except ValueError as e:  # pydantic's is one too
        return str(e)
    raise AssertionError(f"not refused: {args}")


def test_icon() -> None:
    skill = (ROOT / "engine/creative/skill/SKILL.md").read_text(encoding="utf-8")
    mug = json.loads(re.search(r'\{"name": "mug".*?\]\}\n', skill, re.S)[0])
    pen = make_assets.load_pens().Hand("mug")  # as its section "Drawing an icon" has it
    pen.line([(194, 96), (238, 104), (236, 150), (194, 160)], 9)
    pen.blob(
        make_assets.load_pens().hand.rounded(50, 60, 150, 140, 24), make_assets.load_pens().AMBER
    )
    pen.dash(78, 94, 80, 16, 3.5, make_assets.load_pens().CREAM)
    pen.line([(104, 44), (94, 28), (106, 10)], 5)
    assert make_assets.drawing("hand", **mug) == (".svg", pen.svg().encode()), (
        "the skill's two ways to draw one mug are two mugs"
    )
    with (
        tempfile.TemporaryDirectory() as d,
        mock.patch.object(web_search, "on_grey", wraps=web_search.on_grey) as look,
    ):
        for style in make_assets.load_pens().STYLES:
            ending, data = make_assets.drawing(style, "mug", MUG)
            text, img = web_search.Maker(Path(d), style).draw("mug", MUG)
            assert (Path(d) / f"edit/overlays/mug{ending}").read_bytes() == data, (
                "the same list, another picture"
            )
            assert (
                ending == (".svg" if style == "hand" else ".png")
                and re.search(r"1[2-7]\d units wide and 1[4-9]\d high", text)
                and np.ptp(img) > 100
            ), text
        web_search.Maker(Path(d), "hand").draw("pole", [{"line": [[0, 0], [0, 500]]}])
        assert max(look.call_args[0][0].shape) == 480, (
            "as wide as the others it is thousands of pixels high, and takes minutes"
        )
    for shapes, why in (
        ([{"circle": [0, 0, 9, 9], "box": [0, 0, 9, 9, 1]}], "a shape is one of"),
        ([{"color": "red"}], "a shape is one of"),
        ([], "at least 1"),
        ([{"circle": [0, 0, float("nan"), 9]}], "finite"),
        ([{"circle": [0, 0, 9, 1e9]}], "less than"),
        ([{"line": [[5, 5], [5, 5]]}], "all in one place"),
        ([{"dot": [0, 0, 9], "color": "none"}], "no colour"),
        ([{"dot": [0, 0, 9], "onload": "x()"}], "not permitted"),
        ([{"write": ["<g/>", 0, 0, 20]}], "<"),
        ([{"group": {"shapes": [{"group": {"shapes": MUG[:1]}}]}}], "no group in it"),
        ([{"box": [0, 0, 700, 40, 1]}], "at most 600"),
        ([{"write": [" ", 0, 0, 20]}], "nothing is seen"),
        ([{"group": {"size": 0.02, "shapes": [{"dot": [0, 0, 9]}]}}], "nothing is seen"),
        # drawn, it takes 14 GB of memory
        ([{"blob": [[560 * (i % 2), 9 * i] for i in range(60)]}], "one is at most 8000"),
        ([{"line": [[500 * (i % 2), 9 * i] for i in range(12)]}] * 20, "more than 100000"),
    ):
        for style in make_assets.load_pens().STYLES:
            assert why in (said := refused(make_assets.drawing, style, "x", shapes)), said


def test_small_and_wide() -> None:
    """In every style: a small outline can be drawn, and a wide line is as wide as asked, not cut
    to a bar.
    """
    with tempfile.TemporaryDirectory() as d:
        for style in make_assets.load_pens().STYLES:
            draw = web_search.Maker(Path(d), style).draw
            # the line round it has fewer than 30 points
            draw("speck", [{"circle": [0, 0, 2, 2], "color": "red"}])
            text, _ = draw("road", [{"line": [[0, 0], [300, 0]], "wide": 120, "color": "red"}])
            assert 100 < int(re.search(r"wide and (\d+) high", text)[1]) < 200, f"{style}: {text}"
            # it counts the middle of a line. With what is painted beside it, these are 680 and 616
            # units large, and one is 840 off the page
            if style != "hand":
                road = [{"line": [[0, 0], [400, 0]], "wide": 200}]
                ring = [{"circle": [0, 0, 280, 280], "pen": 40}]
                assert all(
                    "at most 600" in refused(make_assets.drawing, style, "x", big)
                    for big in (road, ring)
                )
                assert "off the page" in refused(
                    make_assets._page,
                    style,
                    "x",
                    (720, 640),
                    "#f1e6d2",
                    [{"x": -700, "y": 0, "turn": 0, "size": 1, "draw": road}],
                )


def test_scene() -> None:
    with tempfile.TemporaryDirectory() as d:
        for style in make_assets.load_pens().STYLES:
            shown = make_assets.scene(style, "bar", Path(d) / "bar.gif", BAR)
            frames, seconds = web_search._frames((Path(d) / "bar.gif").read_bytes())
            assert (frames[0].shape[:2], round(seconds, 2)) == ((640, 720), 0.8) and np.abs(
                frames[-1][..., :3].astype(int) - shown[-1][1]
            ).mean() < 4, seconds
            assert [round(t, 2) for t, _ in shown] == [
                0,
                0.12,
                0.2,
                0.32,
                0.44,
                0.56,
                0.64,
                0.76,
            ], shown
            # how much of the line through it is not the page
            bar = [int((np.abs(f[230].astype(int) - f[5, 5]).max(1) > 60).sum()) for _, f in shown]
            assert bar[0] < bar[1] < bar[2] < bar[3] <= bar[4] and 380 < bar[4] < 480, bar
            ball = [bool(np.abs(f[500, 360].astype(int) - f[5, 5]).max() > 40) for _, f in shown]
            assert ball == [False, False, True, True, True, True, False, False], (
                "it comes at 0.2 and is gone at 0.6"
            )
            # on its way it is a point. And a blank shows nothing
            flip = [{"line": [[0, 0], [0, y]], "wide": 10, "color": "red"} for y in (-50, 50)]
            parts = [
                {
                    "steps": [
                        {"at": 0, "x": 360, "y": 300, "draw": flip[:1]},
                        {"at": 0.4, "draw": flip[1:]},
                    ]
                },
                {"steps": [{"at": 0, "draw": [{"write": [" ", 0, 0, 20]}]}]},
            ]
            shown = make_assets.scene(style, "bar", Path(d) / "bar.gif", BAR | {"parts": parts})
            assert [
                [bool(np.abs(f[y, 360].astype(int) - f[5, 5]).max() > 40) for y in (270, 330)]
                for _, f in (shown[0], shown[-1])
            ] == [[True, False], [False, True]]
        was = (Path(d) / "bar.gif").read_bytes()
        for change, why in (
            ({"page": "red"}, "pattern"),
            ({"seconds": 60}, "less than"),
            ({"parts": [{"steps": [{"at": 0}]}]}, "no draw"),
            (
                {"parts": [{"steps": [BAR["parts"][0]["steps"][0]] * 2}]},
                "later than the one before",
            ),
            (
                {
                    "parts": [
                        {
                            "steps": [
                                {
                                    "at": 0,
                                    "x": 1500,
                                    "size": 3,
                                    "draw": [{"box": [0, 0, 900, 9, 1]}],
                                }
                            ]
                        }
                    ]
                },
                "off the page",
            ),
        ):
            assert why in (
                said := refused(
                    make_assets.scene, "hand", "bar", Path(d) / "bar.gif", BAR | change
                )
            ), said
        make_assets.LONG, long = -1, make_assets.LONG
        assert "minutes" in refused(make_assets.scene, "hand", "bar", Path(d) / "bar.gif", BAR)
        make_assets.LONG = long
        assert [f.name for f in Path(d).iterdir()] == ["bar.gif"] and (
            Path(d) / "bar.gif"
        ).read_bytes() == was, "a refused one took its place"


def test_sound() -> None:
    with tempfile.TemporaryDirectory() as d:
        for kind in ("sine", "square", "triangle", "saw", "noise"):
            assert (
                make_assets.sound(f := Path(d) / "x.wav", [TICK[0] | {"wave": kind}, TICK[1]])
                == 0.1
            )
            with wave.open(str(f)) as w:
                assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 48000)
                y = np.frombuffer(w.readframes(-1), "<i2") / 32767
            assert (
                abs(np.abs(y).max() - 0.7) < 0.001
                and np.abs(y[-20:]).max() < 0.05
                and abs(len(y) / 48000 - 0.1) < 0.001
            ), "no clipping, no click at its end"
        for tones, why in (
            ([], "at least 1"),
            ([TICK[0] | {"at": 1.4, "dur": 0.5}], "at most 1.5"),
            ([TICK[0] | {"hz": [1, 2]}], "greater than"),
            ([TICK[1] | {"hz": [8001, 8009]}], "nothing is heard"),
        ):
            assert why in (said := refused(make_assets.sound, Path(d) / "y.wav", tones)), said
        assert not (Path(d) / "y.wav").exists()


def test_maker() -> None:
    """The files are in the edit of its folder and nowhere else, with the lists that they were made
    from.
    """
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "work/output"
        make = web_search.Maker(out, "hand")
        assert "overlays/coffee-mug.svg is drawn" in make.draw("../../Coffee mug", MUG)[0]
        assert "0.8 s long" in make.scene("bar", **BAR | {"seconds": "0.8"})[0] and [
            make.sound("tick", TICK) for _ in range(2)
        ][1] == ("sfx/tick.wav is made, 0.10 s long.", None)
        for how, name, more in (
            (make.draw, "x", {"shapes": [{"dot": [0, 0, 9], "run": "ls"}]}),
            (make.draw, "/", {"shapes": MUG}),
            (make.draw, "Aux", {"shapes": MUG}),
            (make.scene, "y", {"to": "/x", **BAR}),
        ):
            refused(lambda: how(name, **more))
        assert {f.relative_to(out).as_posix() for f in Path(d).rglob("*.*")} == {
            "edit/overlays/coffee-mug.svg",
            "edit/overlays/bar.gif",
            "edit/sfx/tick.wav",
            *(f"creative/make/{f}.json" for f in ("coffee-mug.svg", "bar.gif", "tick.wav")),
        }
        assert json.loads((out / "creative/make/coffee-mug.svg.json").read_text()) == {
            "shapes": MUG
        }
