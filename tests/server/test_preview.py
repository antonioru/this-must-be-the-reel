"""Checks of the page's preview against the export: each rule that the page has a copy of runs in
node, as it is in ui/src/, on the same input as the engine's own, or as ffmpeg (needs node).
"""

import json
import math
import random
import re
import shutil
import subprocess
from array import array
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from engine.analysis import framing
from engine.video import captions, overlays, timeline
from server.projects import undecided
from server.reel_folder import Place
from shared import (
    CaptionWord,
    Crop,
    Cut,
    CutScene,
    Faces,
    Overlays,
    PlannedShot,
    Sound,
    Source,
    runs,
    sound_filters,
)
from shared.library import asset_of

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="there is no node on this computer")
PAGE = Path(__file__).parents[2] / "ui/src"


def in_page(file: str, run: str, given: object) -> Any:
    """What the page's code says: `run` is an expression with the file as `page`, and `given`."""
    code = (
        f"import({json.dumps((PAGE / file).as_uri())}).then(page => {{"
        ' const given = JSON.parse(require("fs").readFileSync(0, "utf8"));'
        f" process.stdout.write(JSON.stringify({run})); }});"
    )
    done = subprocess.run(
        [NODE, "-e", code], input=json.dumps(given), capture_output=True, encoding="utf-8"
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def recording(width: int = 1080, height: int = 1920, fps: float = 25) -> Source:
    return Source(
        path="rec.mov",
        size_bytes=1,
        mtime=0,
        duration_s=20,
        fps=fps,
        frame_count=500,
        width=width,
        height=height,
        video_codec="h264",
    )


def scene(
    name: str,
    speed: float,
    spans: Sequence[tuple[float, float]],
    words: Sequence[tuple[str, float, float]] = (),
) -> CutScene:
    """A scene that plays these seconds of the recording, and what is said in them."""
    return CutScene(
        scene=name,
        take="T01",
        start=spans[0][0],
        end=spans[-1][1],
        by="auto",
        speed=speed,
        shots=[
            PlannedShot(
                start=a, end=b, cut="start", level="close", crop=Crop(zoom=1, x=0.5, y=0.5)
            )
            for a, b in spans
        ],
        words=[CaptionWord(text=t, start=a, end=b) for t, a, b in words],
    )


def film(*scenes: CutScene, source: Source | None = None) -> Cut:
    return Cut(
        source=source or recording(),
        output=(720, 1280),
        analysed_at="",
        saved_at="",
        scenes=list(scenes),
    )


def clips(cut: Cut) -> list[dict]:
    """What the page plays of a cut (steps/scenes/edit.ts, editList)."""
    scenes = [
        {
            "id": s.scene,
            "auto": s.take,
            "takes": [s.model_dump() | {"clips": runs(s.shots)}],
            "excluded": [],
        }
        for s in cut.scenes
    ]
    return in_page(
        "steps/scenes/edit.ts",
        "page.editList(given, page.auto(given.scenes))",
        {"source": cut.source.model_dump(), "scenes": scenes},
    )


# ---------- the sound ----------


def tone(levels: list[int]) -> array:
    """A tone of 2.5 s, 0.25 s at each of these levels (dBFS)."""
    return array(
        "f",
        (
            10 ** (levels[i // 12000] / 20) * math.sin(2 * math.pi * 220 * i / 48000)
            for i in range(120000)
        ),
    )


def in_worklet(file: str, settings: str, samples: array) -> array:
    """The samples through one of the page's AudioWorklets."""
    run = """const sampleRate = 48000; let P;
class AudioWorkletProcessor { constructor() { this.port = {}; } }
const registerProcessor = (name, c) => { P = c; };
%s
const x = new Float32Array(require("fs").readFileSync(0).buffer.slice(0)), p = new P(), y = new Float32Array(x.length);
p.set(%s);
for (let i = 0; i < x.length; i += 128) {  // the browser's blocks of 128, the same samples left and right
  const l = x.subarray(i, i + 128), o = new Float32Array(l.length);
  p.process([[l, l]], [[o]]);
  y.set(o, i);
}
process.stdout.write(Buffer.from(y.buffer));""" % ((PAGE / "preview" / file).read_text(), settings)  # noqa: E501, UP031  the code has braces
    done = subprocess.run(
        [NODE, "-e", run], input=samples.tobytes(), capture_output=True, check=True
    )
    return array("f", done.stdout)


def in_ffmpeg(filters: str, samples: array) -> array:
    raw = ["-f", "f32le", "-ar", "48000", "-ac", "1"]
    done = subprocess.run(
        ["ffmpeg", "-v", "error", *raw, "-i", "-", "-af", filters, "-f", "f32le", "-"],
        input=samples.tobytes(),
        capture_output=True,
        check=True,
    )
    return array("f", done.stdout)


def same_sound(page: array, ffmpeg: array, given: array) -> bool:
    return len(page) == len(ffmpeg) == len(given) and (
        max(abs(a - b) for a, b in zip(page, ffmpeg)) < 1e-5
    )


def test_compressor() -> None:
    """The page's port of ffmpeg's acompressor, against ffmpeg on the same samples."""
    x = tone([-60, -45, -30, -20, -10, -35, -50, -25, -15, -40])
    page = in_worklet("acompressor.js", "{threshold: -30, ratio: 4, attack: 5, release: 100}", x)
    ffmpeg = in_ffmpeg("acompressor=threshold=0.0316228:ratio=4:attack=5:release=100", x)
    assert same_sound(page, ffmpeg, x)
    # -10 dBFS (0.32) squeezed: the compressor did work
    assert max(abs(v) for v in page[50000:60000]) < 0.2


def test_gate() -> None:
    """The page's port of ffmpeg's agate, against the agate of shared.sound_filters (its slope and
    timing, shared.GATE) in ffmpeg, on the same samples.
    """
    gate = re.search(r"agate=[^,]+", sound_filters(Sound(gate_threshold=-40, gate_range=-18)))[0]
    # over, around and under the threshold
    x = tone([-60, -45, -30, -42, -38, -50, -20, -70, -35, -44])
    page = in_worklet("agate.js", "{threshold: -40, range: -18}", x)
    assert same_sound(page, in_ffmpeg(gate, x), x)
    # -70 dBFS down by the range: the gate did work
    assert max(abs(v) for v in page[90000:96000]) < 10 ** ((-70 - 17) / 20)


# ---------- the picture ----------


def test_framing() -> None:
    """The part of the recording that the reel shows: at zoom 1, of recordings of any shape, and in
    the middle of a zoom (preview/player.ts, preview/zoom.ts; framing.base_window,
    timeline.crop_at).
    """
    sizes = ((1920, 1080), (1080, 1920), (1440, 1080), (1000, 1000), (1080, 2400), (640, 480))
    shown = in_page(
        "preview/player.ts",
        "given.map(([width, height]) => page.windowOf({width, height}, [1080, 1920]))",
        sizes,
    )
    for size, got in zip(sizes, shown, strict=True):
        assert got == pytest.approx(framing.base_window(*size), abs=1e-9), size

    near, far = {"zoom": 1.1, "x": 0.5, "y": 0.4}, {"zoom": 1.7, "x": 0.56, "y": 0.35}
    still = {"start": 10, "end": 12, "crop": near, "crop_end": None, "zoom_from": None}
    shots = [still, still | {"crop_end": far}, still | {"crop_end": far, "zoom_from": 8.5}]
    moments = [(s, t) for s in shots for t in (9.9, 10, 10.5, 11.3, 12, 12.1)]
    crops = in_page("preview/zoom.ts", "given.map(([shot, t]) => page.cropAt(shot, t))", moments)
    for (shot, t), got in zip(moments, crops, strict=True):
        planned = timeline.TimelineShot(
            scene="G01", take="T01", speed=1, frames=50, cut="start", level="close", **shot
        )
        want = timeline.crop_at(planned, t).model_dump()
        assert got == pytest.approx(want, abs=1e-9), (shot, t)


def played(cut: Cut) -> tuple[list[float], list[float]]:
    """From where each clip plays, and for how long: in the export, and on the page."""
    export = timeline.clips(timeline.timeline(cut))
    return (
        [x for c in export for x in (c[0].start, sum(s.frames for s in c) / timeline.FPS)],
        [x for c in clips(cut) for x in (c["start"], (c["end"] - c["start"]) / c["speed"])],
    )


def test_whole_frames() -> None:
    """Every clip has whole frames of the video, on the page as in the export. So all that comes
    after it comes at the same moment.
    """
    export, page = played(
        film(
            scene("G01", 1.0, [(1.0, 3.0), (3.4, 5.01)]),
            scene("G02", 1.17, [(10.0, 10.97), (11.2, 12.15), (13.0, 13.01)]),
            scene("G03", 1.04, [(16.0, 17.53), (18.0, 19.0)]),
        )
    )
    assert page == pytest.approx(export, abs=1e-6) and len(page) == 14


@pytest.mark.parametrize("fps", [25, 30000 / 1001, 50])
def test_whole_frames_between_two(fps) -> None:
    """A clip whose start is between two frames of the recording begins on the nearer one, which
    can make it a frame longer or shorter. A half goes to the even one, as Python rounds: 6.02 s
    are 150.5 frames at 25 a second, 8.17 s are 408.5 at 50, and 1.06 s are 26.5 of the video.
    """
    spans = [(0.0, 1.06), (1.518, 2.99), (6.02, 7.98), (8.17, 9.5)]
    export, page = played(film(scene("G01", 1.0, spans), source=recording(fps=fps)))
    assert page == pytest.approx(export, abs=1e-4)


# ---------- the captions ----------


def pages(cut: Cut) -> tuple[list[captions.Page], list[dict]]:
    """The captions of a cut: the export's, and the page's."""
    return (
        timeline.timeline(cut).pages,
        in_page("preview/captions.ts", "page.captionPages(given)", clips(cut)),
    )


def test_captions() -> None:
    """The page's port of the captions (timeline.placed, captions.pages and Painter's numbers), on
    a cut with a clause, a sentence, a word too long to share a page, a pause, a word in a pause
    the cut shortened, one past the cut, one outside it, a second scene at another speed, and two
    scenes of one take without a pause between them.
    """
    want, got = pages(
        film(
            scene(
                "G01",
                1.0,
                [(1.02, 3.0), (3.42, 5.0)],
                [
                    ("Hello", 1.05, 1.3),
                    ("there,", 1.3, 1.6),
                    ("my", 1.62, 1.8),
                    ("friend.", 1.8, 2.2),
                    ("This", 2.3, 2.45),
                    ("is", 2.45, 2.55),
                    ("extraordinarily", 2.55, 2.95),
                    ("long", 3.2, 3.35),
                    ("pause", 3.45, 3.8),
                    ("after", 4.4, 4.6),
                    ("here", 4.6, 5.1),
                    ("gone", 6.0, 6.2),
                ],
            ),
            # "Next" would join "after here" but for the change of scene
            scene(
                "G02",
                1.2,
                [(10.0, 10.96), (11.2, 12.16)],
                [
                    ("Next", 10.02, 10.3),
                    ("scene", 10.3, 10.6),
                    ("goes", 10.6, 10.9),
                    ("faster", 11.22, 11.6),
                    ("now!", 11.6, 12.3),
                ],
            ),
            scene("G03", 1.0, [(14.0, 15.0)], [("Without", 14.1, 14.5), ("any", 14.6, 15.04)]),
            scene("G04", 1.0, [(15.0, 16.0)], [("pause", 15.1, 15.5), ("here.", 15.5, 15.9)]),
        )
    )
    assert len(want) >= 10 and [p["text"] for p in got] == [p.text for p in want], (got, want)
    assert all(
        abs(p["start"] - q.start) < 2e-3 and abs(p["end"] - q.end) < 2e-3
        for p, q in zip(got, want)
    ), (got, want)


def test_caption_over_a_gap() -> None:
    """Two clips that are less than a frame apart touch on the frame grid, and are one clip for a
    word that goes on over both.
    """
    said = [("Well", 1.1, 2.6), ("then.", 2.7, 2.9)]
    want, got = pages(film(scene("G01", 1.0, [(1.0, 2.0), (2.01, 3.0)], said)))
    assert [p["text"] for p in got] == [p.text for p in want] == ["Well then."]


def test_caption_look() -> None:
    """The page's numbers for the captions are the engine's."""
    painter = captions.Painter
    assert in_page("preview/captions.ts", "page.CAPTION", None) == pytest.approx(
        {
            "words": captions.MAX_WORDS,
            "chars": captions.MAX_CHARS,
            "gap": captions.GAP_S,
            "page": captions.MAX_PAGE_S,
            "lead": captions.LEAD_S,
            "bridge": captions.BRIDGE_S,
            "tail": captions.TAIL_S,
            "min": captions.MIN_PAGE_S,
            "cap": painter.CAP,
            "baseline": painter.BASELINE,
            "outline": painter.OUTLINE,
            "capEm": captions.CAP_EM,
            "grow": captions.GROW,
            "wide": captions.WIDE,
            "anim": captions.ANIM_S,
            "slide": captions.SLIDE,
        }
    )


@pytest.mark.parametrize("mark", "\"')]\u201d\u2019\u201c\u00ab\u00bb")
def test_caption_after_a_mark(mark) -> None:
    """A sentence or a clause ends its caption, also where one of these marks follows it."""
    said = [
        ("Yes." + mark, 1.1, 1.4),
        ("Oh", 1.45, 1.6),
        ("well," + mark, 1.6, 1.9),
        ("no", 2, 2.2),
    ]
    want, got = pages(film(scene("G01", 1.0, [(1.0, 3.0)], said)))
    assert [p.text for p in want] == ["Yes." + mark, "Oh well," + mark, "no"]
    assert [p["text"] for p in got] == [p.text for p in want]


# ---------- what lies on the picture ----------


def test_overlays(tmp_path) -> None:
    """The page's port of where the overlays are and how far they push the picture
    (overlays.Drawer's pose and _make_room), against the engine's: each entrance, over a head
    that moves under a zoom, along a path, and two top-half memes, the second of which takes over
    from the first.
    """
    cut = film(
        CutScene(
            scene="G01",
            take="T01",
            start=10,
            end=14,
            by="auto",
            speed=1,
            words=[],
            shots=[
                PlannedShot(
                    start=10,
                    end=12,
                    cut="start",
                    level="close",
                    crop=Crop(zoom=1, x=0.5, y=0.5),
                    crop_end=Crop(zoom=1.4, x=0.5, y=0.5),
                ),
                PlannedShot(
                    start=12,
                    end=14,
                    cut="beat",
                    level="tight",
                    crop=Crop(zoom=1.6, x=0.5, y=0.5),
                ),
            ],
        )
    )
    icon = dict(type="icon", asset="red.svg", width=0.3, dur=1.5)
    meme = dict(type="meme", asset="red.png", dur=1)
    entries = [
        icon | dict(at=10, side="left"),
        icon | dict(at=10.2, position="tracking", enter="fade-in", exit_dur=0.3),
        icon | dict(at=11.4, side="top", offset=[0.1, 0.1]),
        icon | dict(at=10, side="bottom", path=[[10, 0.2, 0.2], [11, 0.8, 0.4]]),
        meme | dict(at=12, layout="top-half"),
        meme | dict(at=13, layout="top-half", exit_dur=0.2),
        meme | dict(at=10.5, layout="centred", side="right"),
        meme | dict(at=11, layout="full-screen", enter="fade-in"),
    ]
    (tmp_path / "red.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><rect width="40" '
        'height="20" fill="red"/></svg>'
    )
    red = ["-f", "lavfi", "-i", "color=red:s=40x30", "-frames:v", "1"]
    subprocess.run(["ffmpeg", "-v", "error", *red, str(tmp_path / "red.png")], check=True)
    draw = overlays.Drawer(
        timeline.timeline(cut),
        Overlays.model_validate({"overlays": entries}),
        Faces(faces=[(9 + k / 5, 0.35 + 0.01 * k, 0.5, 0.2, 0.2) for k in range(31)]),
        tmp_path,
    )
    want = []
    for i, p in enumerate(draw.shown):
        for t in (p.start, p.start + 0.12, (p.start + p.end) / 2, p.end - 0.04):
            (x, y, _, a), (w, h), moved = draw.pose(p, t), draw._rest(p, t)[2:4], 0.0
            if getattr(p.o, "layout", "") == "top-half":
                u, e = draw._motion(p, t)
                moved = (1 - (1 - u) ** 3) * e
            want.append(
                [i, t, x, y, w, h, a, moved and moved * draw._room(p, t), moved * overlays.SEAM]
            )
    shown = [
        {
            "entry": p.o.model_dump(mode="json"),
            "at": {"key": "", "start": p.start, "end": p.end, "track": draw.track(p)},
        }
        for p in draw.shown
    ]
    got = in_page(
        "preview/overlays.ts",
        "given[1].map(([i, t]) => { const p = page.poseAt(given[0][i], given[0], t);"
        " return p && [p.x, p.y, p.w, p.h, p.opacity, p.down, p.up]; })",
        [shown, [w[:2] for w in want]],
    )
    assert len(got) == 4 * len(entries) and any(w[7] for w in want), want
    for g, (i, t, *w) in zip(got, want):
        assert g and max(abs(a - b) for a, b in zip(g, w)) < 2e-3, (entries[i], t, g, w)


def test_library_files() -> None:
    """What a file of the library is called in an edit: the page's name for it
    (steps/creative/doc.ts, assetOf) is the check's.
    """
    files = [
        *(("sfx", x) for x in ("pop.wav", "Ding Dong.MP3")),
        *(("memes", x) for x in ("cat.gif", "CAT.GIF", "cat.PNG", "badge.svg", "a.goose.jpg")),
        *(("logos", x) for x in ("acme.svg", "acme.SVG", "acme.png", "acme.webp", "acme.gif")),
    ]
    page = in_page(
        "steps/creative/doc.ts", "given.map(([kind, file]) => page.assetOf({kind, file}))", files
    )
    assert page == [asset_of(Path(kind, name)) for kind, name in files]
    assert page[-1] == "overlays/acme.png"  # an icon is no GIF


def test_cards_that_wait(tmp_path) -> None:
    """How many cards of the review wait for a decision, as the page counts them
    (steps/creative/doc.ts, cards) and as the server says it on the card of the reel
    (projects.undecided).
    """
    pick = random.Random(7)
    some = lambda of, most: [pick.choice(of) for _ in range(pick.randrange(most))]
    edits = [
        {
            "overlays": [
                {"type": "icon", "asset": f"overlays/{name}.png", "by": by, "words": "x", "nth": 1}
                for name, by in some([(n, by) for n in "abc" for by in ("auto", "user")], 6)
            ],
            "effects": [
                {"asset": "sfx/p.wav", "by": by, "overlay": on, "nth": nth, "words": None}
                for by in some(["auto", "user"], 7)
                for on in some([None, *(f"overlays/{n}.png" for n in "abcd")], 3)
                for nth in some([1, 1, 2, 3], 3)
            ],
        }
        for _ in range(300)
    ]
    waits = in_page(
        "steps/creative/doc.ts",
        "given.map(e => page.cards(page.open({...e, removed: {overlays: [], effects: []}}), null)"
        '.filter(c => c.state === "todo").length)',
        [
            {
                part: [{"key": str(i), "entry": x} for i, x in enumerate(edit[part])]
                for part in edit
            }
            for edit in edits
        ],
    )
    for edit, want in zip(edits, waits, strict=True):
        (tmp_path / "overlays.json").write_text(json.dumps({"overlays": edit["overlays"]}))
        (tmp_path / "sfx.json").write_text(json.dumps({"effects": edit["effects"]}))
        place = Place("x", "", tmp_path, None, tmp_path, tmp_path)
        assert undecided(place)[1] == want, edit
    assert len(set(waits)) > 5
