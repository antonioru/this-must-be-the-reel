"""Checks of reel_ir: what select() accepts and the cut it makes, your own cuts and shots over it,
save(), the house look, the colour curves, the skin smoothing's tables and the sound filters (no
media, no app needed).
"""

import json
import tempfile
from pathlib import Path

from reel_ir import (
    LUMA,
    CaptionWord,
    Color,
    Crop,
    Cut,
    PlannedShot,
    Played,
    Scene,
    Scenes,
    SceneTake,
    Shots,
    Smoothness,
    Sound,
    Source,
    Spelled,
    color_tables,
    house_look,
    save,
    select,
    skin_tables,
    sound_filters,
    with_own_shots,
    zoom_at,
)


def take(tid: str, start: float, speed: float = 1.0) -> SceneTake:
    return SceneTake(
        take=tid,
        start=start,
        end=start + 5,
        text="",
        coverage=1,
        fidelity=1,
        score=1,
        rank=1,
        pace=4.0,
        speed=speed,
        clips=[(start, start + 5)],
        shots=[
            PlannedShot(
                start=start,
                end=start + 5,
                cut="start",
                level="close",
                crop=Crop(zoom=1, x=0.5, y=0.5),
            )
        ],
    )


def scenes() -> Scenes:
    return Scenes(
        generated_at="2026-01-01T00:00:00+00:00",
        analysis="analysis.json",
        source=Source(
            path="rec.mov",
            size_bytes=1,
            mtime=0,
            duration_s=40,
            fps=25,
            frame_count=1000,
            width=1920,
            height=1080,
            video_codec="h264",
        ),
        output=(720, 1280),
        eye_target=(0.5, 0.5),
        pace_target=4.0,
        max_speed=1.2,
        scenes=[
            Scene(
                id="G01",
                paragraphs=["P1"],
                sentences=["P1.S1"],
                script_text="",
                auto="T02",
                takes=[take("T02", 10, speed=1.1), take("T03", 20)],
                excluded=[take("T01", 0)],
            ),
            Scene(
                id="G02",
                paragraphs=["P2"],
                sentences=["P2.S1"],
                script_text="",
                auto="T04",
                takes=[take("T04", 30)],
                excluded=[],
            ),
        ],
    )


def test_select() -> None:
    sc, auto = scenes(), {"G01": "T02", "G02": "T04"}
    rows = lambda cut: [(c.take, c.by, c.speed, c.speed_by) for c in cut.scenes]
    assert rows(select(sc, auto)) == [("T02", "auto", 1.1, "auto"), ("T04", "auto", 1.0, "auto")]
    # a left-out take can be picked; a speed of the user's is marked as theirs
    assert rows(select(sc, {"G01": "T01", "G02": "T04"}, {"G02": 1.15})) == [
        ("T01", "user", 1.0, "auto"),
        ("T04", "auto", 1.15, "user"),
    ]
    for v in (1, 1.1, 1.12, 1.15, 1.2):  # up to max_speed, inclusive
        assert select(sc, auto, {"G02": v}).scenes[1].speed == v
    # all the render needs: the picked takes' shots, the source, the size
    cut = select(sc, {"G01": "T03", "G02": "T04"})
    assert cut.scenes[0].shots == sc.scenes[0].takes[1].shots and (cut.source, cut.output) == (
        sc.source,
        sc.output,
    )
    for picks, speeds in (
        ({"G01": "T02"}, {}),  # a scene without a pick
        ({"G01": "T04", "G02": "T04"}, {}),  # another scene's take
        # out of range
        (auto, {"G02": 1.21}),
        (auto, {"G02": 1.201}),
        (auto, {"G02": 0.99}),
        (auto, {"G9": 1.1}),
    ):  # an unknown scene
        try:
            select(sc, picks, speeds)
            raise AssertionError(f"accepted {picks} {speeds}")
        except ValueError:
            pass


def test_own_shots(caplog) -> None:
    def shot(
        start: float, end: float, zoom: float, to: float = 0, since: float = 0
    ) -> PlannedShot:
        """A still shot, or a push-in from `zoom` to `to` that starts at `since`."""
        return PlannedShot(
            start=start,
            end=end,
            cut="split",
            level="close",
            crop=Crop(zoom=zoom, x=0.5, y=0.5),
            **(dict(crop_end=Crop(zoom=to, x=0.5, y=0.5), zoom_from=since) if to else {}),
        )

    # two clips: a pause was cut out from 13 to 14 s; the second one ends on a push-in
    plan = [
        shot(10, 11, 1.2),
        shot(11, 11.5, 2),
        shot(11.5, 13, 1.5),
        shot(14, 16, 1.5, to=2, since=15),
    ]

    def played(*own: PlannedShot, **kw) -> list[PlannedShot]:
        """What plays with these shots (and these fields changed) in shots.json: the same in a cut
        and in the takes.
        """
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "shots.json"
            sc = scenes()
            sc.scenes[0].takes[0].shots = plan
            f.write_text(json.dumps({"shots": [o.model_dump() | kw for o in own]}))
            cut = with_own_shots(
                select(sc.model_copy(deep=True), {"G01": "T02", "G02": "T04"}),
                f,
            )
            assert with_own_shots(sc, f).scenes[0].takes[0].shots == cut.scenes[0].shots
            # another scene's are left alone
            assert cut.scenes[1].shots == scenes().scenes[1].takes[0].shots
            return cut.scenes[0].shots

    def brief(shots: list[PlannedShot]) -> list[tuple]:
        return [(s.start, s.end, s.crop.zoom) for s in shots]

    # a close-up lasts longer: the shot after it starts later
    assert brief(played(shot(11, 12.2, 2))) == [
        (10, 11, 1.2),
        (11, 12.2, 2),
        (12.2, 13, 1.5),
        (14, 16, 1.5),
    ]
    # near a planned cut: on it, so that nothing flashes by in between
    assert brief(played(shot(11.04, 12.95, 3))) == [(10, 11, 1.2), (11, 13, 3), (14, 16, 1.5)]
    # shorter than that, and around a planned cut: still shown
    assert brief(played(shot(10.95, 11.05, 3)))[:3] == [
        (10, 10.95, 1.2),
        (10.95, 11.05, 3),
        (11.05, 11.5, 2),
    ]
    # over a pause that was cut out, which stays out
    assert brief(played(shot(10.5, 14.5, 3))) == [
        (10, 10.5, 1.2),
        (10.5, 13, 3),
        (14, 14.5, 3),
        (14.5, 16, 1.5),
    ]
    # the later one shows
    assert brief(played(shot(10, 12, 3), shot(11, 13, 4))) == [
        (10, 11, 3),
        (11, 13, 4),
        (14, 16, 1.5),
    ]

    def look(s: PlannedShot, t: float) -> float:  # the zoom at t, as the render works it out
        return zoom_at(s.crop, s.crop_end, (t - s.zoom_from) / (s.end - s.zoom_from)).zoom

    # a push-in cut short, one joined midway, and one of your own over the pause: each part looks
    # as the whole did then
    own = shot(12, 15, 1, to=3, since=12)
    for whole, parts in (
        (plan[3], [played(shot(15.5, 16, 3))[3]]),
        (plan[3], [played(shot(14, 15.5, 3))[4]]),
        (own, played(own)[3:5]),
    ):
        for s in parts:
            assert all(
                abs(look(s, t) - look(whole, t)) < 1e-9
                for t in (s.start, (s.start + s.end) / 2, s.end)
            ), s
    before, _, after = played(shot(14.5, 14.8, 3))[3:]
    # it has not started yet
    assert before.crop_end is None and after == plan[3].model_copy(update={"start": 14.8})

    # outside the 1920x1080 frame: moved inside
    c = played(shot(11, 12.2, 2), crop=dict(zoom=2, x=0, y=1))[1].crop
    assert abs(c.x - 0.31640625 / 4) < 1e-9 and c.y == 0.75
    # a stretch nothing plays is left out, and the log says so
    # the last: all but one frame of it
    for own in (shot(13.2, 13.8, 3), shot(500, 501, 3), shot(13.5, 14.05, 3)):
        assert played(own) == plan and caplog.messages[0].startswith(
            f"shots.json, shots.0: nothing plays {own.start:.2f}-"
        ), caplog.text
        caplog.clear()
    # the same as planned: shown, so nothing to say
    assert played(plan[1]) == plan and not caplog.messages
    for bad, word in (
        (dict(end=10), "end"),
        (dict(crop=dict(zoom=0.8, x=0.5, y=0.5)), "zoom"),
        (dict(size=2), "size"),
    ):
        try:
            played(shot(11, 12, 2), **bad)
            raise AssertionError(f"accepted {bad}")
        except ValueError as e:
            assert "shots.0" in str(e) and word in str(e), e
    cut = select(scenes(), {"G01": "T02", "G02": "T04"})
    # no shots.json: as planned
    assert with_own_shots(cut.model_copy(deep=True), Path("no such folder")) == cut


def test_own_cuts(caplog) -> None:
    def shot(start: float, end: float, zoom: float, **kw) -> PlannedShot:
        return PlannedShot(
            start=start,
            end=end,
            cut="split",
            level="close",
            crop=Crop(zoom=zoom, x=0.5, y=0.5),
            **kw,
        )

    # two clips, 10-13 and 14-16 s, with a word every half second; the second one ends on a push-in
    push = shot(14, 16, 1.5, crop_end=Crop(zoom=2, x=0.5, y=0.5), zoom_from=15)
    plan = [shot(10, 11, 1.2), shot(11, 13, 2), push]
    said = [10.1, 10.6, 11.1, 11.6, 12.1, 12.6, 14.1, 14.6, 15.1, 15.6]

    def played(*cuts: tuple, shots: tuple = ()) -> tuple[list[PlannedShot], list[float]]:
        """The shots and the words that play with these cuts in shots.json: the same in a cut and
        in the takes.
        """
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "shots.json"
            sc = scenes()
            t = sc.scenes[0].takes[0]
            t.shots, t.words = plan, [CaptionWord(text="word", start=w, end=w + 0.3) for w in said]
            f.write_text(
                json.dumps(
                    {
                        "cuts": [dict(start=a, end=b) for a, b in cuts],
                        "shots": [s.model_dump() for s in shots],
                    }
                )
            )
            cut = with_own_shots(
                select(sc.model_copy(deep=True), {"G01": "T02", "G02": "T04"}),
                f,
            )
            t = with_own_shots(sc, f).scenes[0].takes[0]
            assert (t.shots, t.words) == (cut.scenes[0].shots, cut.scenes[0].words)
            # what the page plays: its shots
            assert [c for c in t.clips if any(s.start == c[0] for s in t.shots)] == t.clips
            assert sum(b - a for a, b in t.clips) == sum(s.end - s.start for s in t.shots)
            # another scene's are left alone
            assert cut.scenes[1].shots == scenes().scenes[1].takes[0].shots
            return cut.scenes[0].shots, [w.start for w in cut.scenes[0].words]

    def brief(*cuts: tuple, **kw) -> list[tuple]:
        return [(s.start, s.end, s.crop.zoom) for s in played(*cuts, **kw)[0]]

    a, b, c = (10, 11, 1.2), (11, 13, 2), (14, 16, 1.5)
    shots, words = played((11.5, 12))
    assert [(s.start, s.end) for s in shots] == [(10, 11), (11, 11.5), (12, 13), (14, 16)]
    assert [s.cut for s in shots] == ["split", "split", "pause", "split"] and words == [
        w for w in said if w != 11.6
    ]
    # most of a word is in it: not heard, so not shown
    assert played((11.7, 12.05))[1] == [w for w in said if w != 11.6]
    assert played((11.85, 12.2))[1] == said  # little of the two at its edges is
    # what would flash by goes to the shot beside it, or goes too
    assert brief((11.06, 12)) == [(10, 11.06, 1.2), (12, 13, 2), c] and brief((10.5, 10.95)) == [
        (10, 10.5, 1.2),
        (10.95, 13, 2),
        c,
    ]
    assert brief((12.4, 12.95)) == [a, (11, 12.4, 2), c] and brief((10.05, 10.5)) == [
        (10.5, 11, 1.2),
        b,
        c,
    ]
    # over a pause that was cut out already
    assert brief((12.5, 14.5)) == [a, (11, 12.5, 2), (14.5, 16, 1.5)]
    late = played((12.5, 15.5))[0][-1]  # joined midway, a push-in looks as it did then
    assert all(
        abs(
            zoom_at(
                late.crop, late.crop_end, (t - late.zoom_from) / (late.end - late.zoom_from)
            ).zoom
            - zoom_at(push.crop, push.crop_end, t - 15).zoom
        )
        < 1e-9
        for t in (15.5, 15.8, 16)
    )
    assert brief((9, 13.5)) == [c] and brief((10.5, 11.5), (12, 12.5)) == [
        (10, 10.5, 1.2),
        (11.5, 12, 2),
        (12.5, 13, 2),
        c,
    ]
    assert played((5, 20)) == ([], [])  # the whole scene
    # a shot of your own over it plays on both sides
    assert brief((11.5, 12), shots=(shot(11.2, 12.4, 3),)) == [
        a,
        (11, 11.2, 2),
        (11.2, 11.5, 3),
        (12, 12.4, 3),
        (12.4, 13, 2),
        c,
    ]
    assert played((13.2, 13.8))[0] == plan and caplog.messages[0].startswith(
        "shots.json, cuts.0: nothing plays 13.20-13.80"
    ), caplog.text
    try:
        played((0, 1000))
        raise AssertionError("cuts that leave nothing to play were accepted")
    except ValueError as e:
        assert "leave nothing to play" in str(e), e
    try:
        played((12, 12))
        raise AssertionError("accepted a cut of nothing")
    except ValueError as e:
        assert "cuts.0" in str(e) and "end" in str(e), e


def test_edges_and_smoothness() -> None:
    def shot(
        start: float, end: float, zoom: float, cut: str = "split", to: float = 0
    ) -> PlannedShot:
        # the eyes stay at 0.44 of the height
        crop = lambda z: Crop(zoom=z, x=0.5, y=0.5 + 0.06 * (1 / z - 1))
        return PlannedShot(
            start=start,
            end=end,
            cut=cut,
            level="close",
            crop=crop(zoom),
            **(dict(crop_end=crop(to), zoom_from=start) if to else {}),
        )

    def word(text: str, start: float, end: float) -> CaptionWord:
        return CaptionWord(text=text, start=start, end=end)

    # one take over both scenes (10-15 and, right after it, 15-20), and another of the first
    def plan() -> Scenes:
        sc = scenes()
        sc.source = sc.source.model_copy(update=dict(width=1080, height=1920))
        sc.eye_target = (0.5, 0.44)
        a, b = sc.scenes[0].takes[0], sc.scenes[1].takes[0]
        a.shots = [
            shot(10, 12, 1.0, "start"),
            shot(12, 13, 1.4),
            shot(13.4, 15, 1.2, "pause", to=1.5),
        ]
        a.words = [word("one", 10.1, 11), word("two", 12, 12.9), word("three", 13.5, 14.8)]
        b.start = 15
        b.end = 20
        b.shots = [shot(15, 20, 1.0, "start")]
        b.words = [word("four", 15.1, 16)]
        return sc

    def played(**own):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "shots.json"
            save(f, Shots(**own))
            sc = with_own_shots(plan(), f)
        return sc.scenes[0].takes[0], sc.scenes[1].takes[0], sc.scenes[0].takes[1]

    spans = lambda t: [(s.start, s.end) for s in t.shots]
    as_planned = plan().scenes[0].takes[0]
    a, b, other = played()
    assert (a.shots, a.words) == (as_planned.shots, as_planned.words)

    # a scene goes on for longer: only that one, though the next begins where it ended, and with
    # what is said there (the take's last word was heard a little later than it has it: it is not
    # said twice)
    a, b, other = played(
        edges=[
            Played(
                start=10, end=15.5, words=[word("three", 14.7, 14.98), word("more", 15.05, 15.4)]
            )
        ]
    )
    assert (
        spans(a) == [(10, 12), (12, 13), (13.4, 15.5)]
        and spans(b) == [(15, 20)]
        and spans(other) == [(20, 25)]
    )
    assert [w.text for w in a.words] == ["one", "two", "three", "more"] and a.clips == [
        (10, 13),
        (13.4, 15.5),
    ]
    # and shorter, at its other end: what goes takes its words along
    a, *_ = played(edges=[Played(start=11.5, end=15)])
    assert (
        spans(a)[0] == (11.5, 12)
        and a.shots[0].cut == "start"
        and [w.text for w in a.words] == ["two", "three"]
    )
    # an edge of a take that does not play is no other take's: the first scene plays its other
    # take, and the second stays
    cut = select(plan(), {"G01": "T03", "G02": "T04"})
    with tempfile.TemporaryDirectory() as d:
        save(Path(d) / "shots.json", Shots(edges=[Played(start=10, end=15.5)]))
        cut = with_own_shots(cut, Path(d) / "shots.json")
    assert [spans(c) for c in cut.scenes] == [[(20, 25)], [(15, 20)]]

    # a pause inside a scene comes back: to the shot before it, to the one after it, or all of it
    assert spans(played(keeps=[Played(start=13, end=13.25)])[0]) == [
        (10, 12),
        (12, 13.25),
        (13.4, 15),
    ]
    assert spans(played(keeps=[Played(start=13.3, end=13.4)])[0]) == [
        (10, 12),
        (12, 13),
        (13.3, 15),
    ]
    a, b, other = played(keeps=[Played(start=12.9, end=13.6)])
    assert (
        a.clips == [(10, 15)]
        and [w.text for w in a.words] == ["one", "two", "three"]
        and spans(b) == [(15, 20)]
    )

    # closer shots less close: the eyes stay where they were on screen. None closer: one framing,
    # and no zoom
    # where the point y of the recording shows
    eyes = lambda c, y: 0.5 + (y - c.y) * c.zoom
    a, *_ = played(smoothness=Smoothness(closeups=0.5, zooms=0.5))
    assert [round(s.crop.zoom, 3) for s in a.shots] == [
        1.0,
        round(1.4**0.5, 3),
        round(1.2**0.5, 3),
    ]
    assert abs(a.shots[2].crop_end.zoom / a.shots[2].crop.zoom - 1.25**0.5) < 1e-6
    y = 0.44  # the eyes, where the planned crops hold them
    assert all(abs(eyes(c, y) - 0.44) < 1e-3 for s in a.shots for c in (s.crop, s.crop_end) if c)
    a, *_ = played(smoothness=Smoothness(closeups=0, zooms=0))
    assert {s.crop.zoom for s in a.shots} == {1.0} and not any(s.crop_end for s in a.shots)
    # longer pauses get back what was cut out, and no more than that; shorter ones never cut into a
    # word
    assert [round(x, 3) for x in sum(spans(played(smoothness=Smoothness(pauses=0.2))[0]), ())] == [
        10,
        12,
        12,
        13.1,
        13.3,
        15,
    ]
    assert played(smoothness=Smoothness(pauses=0.5))[0].clips == [(10, 15)]
    assert [
        round(x, 3) for x in sum(spans(played(smoothness=Smoothness(pauses=-0.1))[0]), ())
    ] == [10, 12, 12, 12.95, 13.45, 15]


def test_own_spelling() -> None:
    """Captions of your own (Shots.spelled): what was heard wrong reads as it should, in the cut
    and in every take, with the punctuation and the times that were there; more or fewer words
    share the time of all; what is not there changes nothing.
    """

    def caption(*spelled: tuple[str, str]) -> list[tuple]:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "shots.json"
            sc = scenes()
            sc.scenes[0].takes[0].words = [
                CaptionWord(text=w, start=10 + i, end=10.5 + i, heard=h)
                for i, (w, h) in enumerate(
                    [
                        ("out", None),
                        ("eyes", None),
                        ("lop,", None),
                        ("the", None),
                        ("AI...", "eye."),
                    ]
                )
            ]
            save(
                f,
                Shots(spelled=[Spelled(wrong=a, right=b) for a, b in spelled]),
            )
            cut = with_own_shots(
                select(sc.model_copy(deep=True), {"G01": "T02", "G02": "T04"}),
                f,
            )
            assert cut.scenes[0].words == with_own_shots(sc, f).scenes[0].takes[0].words
            return [(w.text, w.start, w.end, w.heard) for w in cut.scenes[0].words]

    plain = caption()
    assert caption(("eyes lop", "AI slop")) == [
        plain[0],
        ("AI", 11, 11.5, "eyes"),
        ("slop,", 12, 12.5, "lop,"),
        *plain[3:],
    ]
    # two words as one
    assert caption(("Eyes LOP,", "AI-slop")) == [
        plain[0],
        ("AI-slop,", 11, 12.5, "eyes lop,"),
        *plain[3:],
    ]
    # one as two
    assert caption(("lop", "a slop!"))[2:4] == [
        ("a", 12, 12.08, "lop,"),
        ("slop!", 12.08, 12.5, "lop,"),
    ]
    # each in turn
    assert caption(("eyes lop", "AI slop"), ("ai slop", "A.I. slop"))[1][0] == "A.I."
    # where a caption follows the script, what was heard stays
    assert caption(("ai", "Ai"))[4] == ("Ai...", 14, 14.5, "eye.")
    assert caption(("eyes stop", "AI slop"), ("...", "x"), ("lop", " ")) == plain
    assert caption(("AI", "the AI")) == plain  # it reads so already: no second "the"
    # fewer words
    assert [w for w, *_ in caption(("eyes lop", "lop"))] == ["out", "lop,", "the", "AI..."]


def test_save() -> None:
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "edit" / "cut.json"  # the folder is made
        cut = select(scenes(), {"G01": "T03", "G02": "T04"})
        save(path, cut)
        assert (
            Cut.model_validate_json(path.read_text()) == cut
            and not path.with_suffix(".tmp").exists()
        )


def test_color() -> None:
    none = dict(
        exposure=0,
        contrast=0,
        highlights=0,
        shadows=0,
        temperature=0,
        tint=0,
        saturation=1,
        smoothing=0,
    )
    # Color() leaves the picture alone; new edits get the house look
    assert Color() == Color(**none) and house_look() != Color()
    curves, matrix = color_tables(Color())
    assert all(abs(v - i / 255) < 1e-4 for c in curves for i, v in enumerate(c)) and matrix == [
        [1, 0, 0],
        [0, 1, 0],
        [0, 0, 1],
    ]
    for c in (
        Color(exposure=2, contrast=1, shadows=-1),
        Color(exposure=-2, contrast=-1, highlights=1, shadows=1),
        house_look(),
    ):
        # a brighter input never comes out darker
        assert all(a <= b for ch in color_tables(c)[0] for a, b in zip(ch, ch[1:]))
    (r, g, b), _ = color_tables(Color(temperature=0.5))
    assert r[128] > g[128] > b[128]  # warmer
    lin = lambda x: ((x + 0.055) / 1.055) ** 2.4
    # twice the light
    assert abs(lin(color_tables(Color(exposure=1))[0][1][100]) / lin(100 / 255) - 2) < 0.01
    _, m = color_tables(Color(saturation=0))
    # black and white: each channel is the luma
    assert all(abs(row[j] - w) < 1e-6 for row in m for j, w in enumerate(LUMA))
    for bad in ({"saturation": 2.1}, {"smoothing": 1.1}, {"smoothing": -0.1}):
        try:
            Color(**bad)
            raise AssertionError(f"{bad} accepted")
        except ValueError:
            pass


def test_skin() -> None:
    assert not any(skin_tables(Color())[0])  # no smoothing: nothing is taken away
    removal, mask = skin_tables(Color(smoothing=1))
    # faint detail goes whole, strong stays
    assert removal[0] == 0 and abs(removal[1] - 1 / 255) < 1e-4 and removal[60] < 1e-4
    # the mask, before it is clamped to 0-1
    red = lambda r, g, b: sum(w * v / 255 for w, v in zip(mask, (r, g, b, 255)))
    # the skin and the wall of our first test recording, in its blue-purple light (medians of the
    # blurred frames), and grey
    assert red(176, 125, 167) > 1 and red(129, 130, 187) < 0 and red(128, 128, 128) < 0


def test_sound() -> None:
    assert sound_filters(
        Sound(
            highpass=91.1,
            low_gain=2.8,
            mid_freq=3730,
            mid_gain=-6.2,
            mid_q=2.48,
            gate_threshold=-72.5,
            gate_range=-18,
            threshold=-48.5,
            ratio=1.25,
        )
    ) == (
        "highpass=f=91.1:t=q:w=0.7071,lowshelf=f=200:g=2.8:t=s:w=1,equalizer=f=3730.0:t=q:w=2.48:g=-6.2,"
        "highshelf=f=6000:g=0:t=s:w=1,agate=threshold=0.000237137:range=0.125893:ratio=3:attack=1:release=50,"
        "acompressor=threshold=0.00375837:ratio=1.25:attack=20:release=250"
    )
    assert ":range=1:" in sound_filters(Sound())  # no gate by default: it turns nothing down
    # scenes.json from before the sound: no proposal
    assert Scenes.model_fields["sound"].default_factory() == Sound()
    for bad in ({"ratio": 0.5}, {"mid_q": 9}, {"loudness": -5}, {"by": "me"}):
        try:
            Sound(**bad)
            raise AssertionError(f"{bad} accepted")
        except ValueError:
            pass
