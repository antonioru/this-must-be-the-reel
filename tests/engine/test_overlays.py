"""Overlays (shared.Icon, shared.Text, shared.Meme, engine/video/overlays.py): what
overlays.json may say, when the words and cuts it names are, where each position puts an overlay by
the head, its entrance and its end, the pictures, the confetti, and the memes: how they fit, play
and make room, and how the pattern behind one moves (no media needed; the emoji need a font of the
system that has them).
"""

import json
import logging
import subprocess
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from made_up import film, scene, shot

from engine.video import overlays
from engine.video.timeline import Timeline, timeline
from shared import Cut, Faces, Overlays

GREY = 128
# twice as wide as high, with margins
RED = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
    '<rect x="10" y="10" width="20" height="10" fill="red"/></svg>'
)


def cut() -> Cut:
    """0-2 s of the reel is 10-12 s of the recording, 2-4 s is 30-32 s of it, framed twice as
    close. The recording has the reel's shape, so in the first shot the shares of the frame are the
    same in both.
    """
    return film(scene("G10", [shot(10, 12)]), scene("G30", [shot(30, 32, zoom=2)]))


def drawer(*entries: dict, gif: bytes = b"") -> overlays.Drawer:
    """The entries, as overlays.json has them, over a head 0.2 of the frame wide that moves to the
    right by 0.05 a second (0.4 at 0 s of the reel); after the cut it is still, in the middle, and
    0.3 wide. `gif`: the memes' file.
    """
    faces = [(9 + k / 5, 0.35 + 0.01 * k, 0.5, 0.2, 0.2) for k in range(21)]
    faces += [(29 + k / 5, 0.5, 0.5, 0.15, 0.15) for k in range(21)]
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "red.svg").write_text(RED)
        cv2.imwrite(f"{d}/red.png", np.full((10, 20, 4), (0, 0, 255, 255), np.uint8))
        cv2.imwrite(f"{d}/hole.png", np.hstack([plain("R"), plain("clear"), plain("R")]))
        half = plain("R", 90, 80)  # clear on the left, but for its edge: nothing of it is cut off
        half[:, 1:45] = 0
        cv2.imwrite(f"{d}/half.png", half)
        # a pattern: blue and green over red and white, as high as wide
        (Path(d) / "overlays").mkdir()
        four = [[plain(c, 180, 180)[..., :3] for c in row] for row in ("BG", "RW")]
        cv2.imwrite(f"{d}/overlays/pattern-four.png", np.vstack([np.hstack(r) for r in four]))
        (Path(d) / "overlays/pattern-text.png").write_text("not a picture")
        (Path(d) / "text.png").write_text("not a picture")
        (Path(d) / "text.svg").write_text("<svg")
        (Path(d) / "empty.png").touch()
        if gif:
            (Path(d) / "meme.gif").write_bytes(gif)
        ov = Overlays.model_validate_json(json.dumps({"overlays": entries}))
        return overlays.Drawer(timeline(cut()), ov, Faces(faces=faces), Path(d))


def icon(**kw) -> dict:
    return {**dict(type="icon", asset="red.svg", at=10, dur=1.0, width=0.2), **kw}


def meme(**kw) -> dict:
    return {**dict(type="meme", asset="meme.gif", layout="centred", at=10, dur=1.0), **kw}


def gif(*pictures: np.ndarray) -> bytes:
    """A GIF of these pictures (blue, green, red, alpha), 0.2 s each."""
    h, w = pictures[0].shape[:2]
    return subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgra",
            "-s",
            f"{w}x{h}",
            "-r",
            "5",
            "-i",
            "-",
            "-filter_complex",
            "split[a][b];[a]palettegen[p];[b][p]paletteuse",
            "-f",
            "gif",
            "-",
        ],
        input=b"".join(p.tobytes() for p in pictures),
        capture_output=True,
        check=True,
    ).stdout


def plain(colour: str, w: int = 40, h: int = 30) -> np.ndarray:
    return np.full(
        (h, w, 4),
        dict(
            R=(0, 0, 255, 255),
            G=(0, 255, 0, 255),
            B=(255, 0, 0, 255),
            W=(255, 255, 255, 255),
            clear=(0, 0, 0, 0),
        )[colour],
        np.uint8,
    )


def frame(d: overlays.Drawer, t: float) -> np.ndarray:
    img = np.full((1280, 720, 3), GREY, np.uint8)
    d(img, t)
    return img


def box(img: np.ndarray) -> tuple[int, int, int, int]:
    """What was drawn: left, top, right, bottom (px)."""
    ys, xs = np.nonzero((img != GREY).any(2))
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def test_format() -> None:
    for bad, word in (
        # it comes in
        (icon(enter="none"), "enter"),
        (icon(enter_dur=0), "enter_dur"),
        (icon(dur=0.3), "enter_dur"),
        (icon(exit_dur=-1), "exit_dur"),
        # one start, one end
        (icon(words="Claude"), "one way: words or at"),
        (icon(at=None), "one way: words or at"),
        (icon(until="cut"), "one way: dur or until"),
        (icon(nth=2), "nth"),
        (icon(event="cut"), "event"),
        (icon(at=None, words="?!"), "words"),
        (icon(at=None, words="Claude", path=[[10, 0.5, 0.5]]), "path"),
        (dict(type="text", text="hi", at=10, confetti=True), "confetti"),  # icons only
        (icon(asset="red.jpg"), "asset"),
        (icon(position="left"), "position"),
        (icon(width=300), "width"),
        (icon(offset=[0, -120]), "offset"),
        (icon(path=[[11, 0.5, 0.5], [10, 0.5, 0.5]]), "path"),
        (dict(type="text", text=" ", at=10), "text"),
        (dict(at=10), "type"),
        (meme(layout="left"), "layout"),
        (dict(type="meme", asset="meme.gif", at=10), "layout"),
        (meme(asset="red.svg"), "asset"),
        (meme(position="above"), "position"),
        (meme(enter="none"), "enter"),
        (meme(pattern="pattern-four.png"), "pattern"),  # a picture in overlays/
        (meme(pattern="overlays/../four.png"), "pattern"),
        (meme(pattern="overlays/four.gif"), "pattern"),
        (icon(pattern="overlays/pattern-four.png"), "pattern"),  # memes only
    ):
        with pytest.raises(ValueError, match=f"(?s)overlays.0.*{word}"):
            drawer(bad)
    emoji = "use an emoji, or an icon" if overlays.EMOJI_FILE else "has no emoji: use an icon"
    on = dict(asset="half.png")
    for bad, why in (
        (icon(asset="no.svg"), r"\(no.svg\): there is no file no.svg in this reel"),
        (icon(asset="no.png"), r"\(no.png\): there is no file no.png in this reel"),
        (icon(asset="text.png"), r"\(text.png\).*not a PNG"),
        (icon(asset="empty.png"), r"\(empty.png\).*not a PNG"),
        (icon(asset="text.svg"), r"\(text.svg\): it is not a picture that can be drawn"),
        (meme(), r"\(meme.gif\): there is no file meme.gif in this reel"),
        (meme(asset="text.png"), r"\(text.png\).*not a PNG"),
        (
            meme(**on, pattern="overlays/pattern-none.png"),
            r"\(half.png\): there is no file overlays/pattern-none.png in this reel",
        ),
        (
            meme(**on, pattern="overlays/pattern-text.png"),
            r"\(half.png\): its pattern overlays/pattern-text.png is not a picture",
        ),
        (dict(type="text", text="中", at=10), rf"\(中\): there is no 中.*{emoji}"),
    ):
        with pytest.raises(ValueError, match=f"overlays.1 {why}"):
            drawer(icon(), bad)
    for data, why in (
        (b"RIFF1234WEBPVP8 ", "not a GIF"),  # what some sites send as a .gif
        (gif(plain("R"))[:13], "not a GIF that ffmpeg can read"),
    ):
        with pytest.raises(ValueError, match=rf"overlays.0 \(meme.gif\).*{why}"):
            drawer(meme(), gif=data)


def test_time() -> None:
    # 20 s is in no shot: left out; 29.8 s, in the pause before one: as the shot starts, like a
    # caption
    assert [p.start for p in drawer(icon(), icon(at=20), icon(at=31), icon(at=29.8)).shown] == [
        0,
        3,
        2,
    ]
    d = drawer(icon(at=10.4))
    # on the frame of its moment ...
    assert (frame(d, 0.36) == GREY).all() and (frame(d, 0.4) != GREY).any()
    assert (frame(d, 1.36) != GREY).any() and (frame(d, 1.4) == GREY).all()  # ... for its dur
    assert drawer(icon(at=31.8)).shown[0].end == 4  # and not past the end of the reel


def test_moments() -> None:
    """By words and cuts: 0-4 s of the reel is one scene, 4-7 s another; a shot starts at 0, 0.6,
    2, 4 and 5.52 s.
    """

    def reel(speed: float = 1) -> Timeline:
        said = lambda words: [(word, at, at + 0.2) for word, at in words.items()]
        first = {"Look": 10.12, "at": 10.72, "Claude.": 11.32, "Now,": 13, "then": 13.8}
        then = {"Claude": 30.12, "wins": 31.2, "again!": 32.72}
        return timeline(
            film(
                scene("G10", [shot(10, 10.6), shot(10.6, 12), shot(12, 14)], said(first), speed),
                scene("G30", [shot(30, 31.52), shot(31.52, 33)], said(then)),
            )
        )

    def when(tl: Timeline | None = None, **kw) -> tuple[float, float] | None:
        tl = tl or reel()
        [o] = Overlays.model_validate(
            {"overlays": [dict(type="icon", asset="red.svg", **kw)]}
        ).overlays
        on = overlays.span(tl, o)
        return on and tuple(round(t, 2) for t in on)

    for start, t in (
        (dict(words="claude"), 1.32),
        (dict(words="wins again"), 5.2),
        (dict(words="Claude", nth=3), None),
        (dict(words="Claude look"), None),
        (dict(words="Now", event="end"), 3.2),
        # near a cut: with it
        (dict(words="at Claude"), 0.6),
        (dict(words="Claude", nth=2), 4),
        (dict(words="then"), 3.8),  # but not with the next scene's
        # the cut nearest to them, ...
        (dict(words="wins", event="cut"), 5.52),
        (dict(words="Claude", event="cut"), 2),
        # ... unless it is over 1 s away
        (dict(words="Now", event="cut"), 2),
        (dict(words="then", event="cut"), 3.8),
    ):
        assert when(**start, dur=1) == (t and (t, round(t + 1, 2))), start
    for end, t in (
        # not one within a second ...
        (dict(words="Look", until="cut"), 2),
        (dict(words="Claude", until="cut"), 4),
        (dict(words="then", until="cut"), 4),  # ... unless its scene is over
        (dict(words="Look", until="cut", enter_dur=2.2), 4),  # and not before it is in place
        (dict(words="Look", until="scene"), 4),
        (dict(words="Claude", nth=2, until="scene"), 7),
        # near a cut: with it
        (dict(words="Look", until="now"), 3),
        (dict(words="Look", until="Claude wins"), 4),
        # said again; or not: the next cut
        (dict(words="Claude", until="claude"), 4),
        (dict(words="wins", until="look"), 7),
        (dict(at=10.12, until="cut"), 2),
        (dict(at=11, until="again"), 6.72),
        (dict(at=10.12), 2.12),
    ):
        assert when(**end)[1] == t, (end, when(**end))
    fast = reel(1.25)  # the cuts are now at 0.48, 1.6 and 3.2 s, and they still go together
    assert when(fast, words="at Claude", until="cut") == (0.48, 1.6) and when(
        fast, words="Now", until="scene"
    ) == (2.4, 3.2)

    logged: list[str] = []
    logging.getLogger("engine.video.overlays").addFilter(lambda r: logged.append(r.getMessage()))
    assert (
        drawer(icon(at=None, words="wins"), icon(at=20), icon(dur=None, until="wins")).shown[0].end
        == 2
    )
    logging.getLogger("engine.video.overlays").filters.clear()
    assert ["left out" in m for m in logged] == [True, True, False] and "next cut" in logged[2], (
        logged
    )


def test_position() -> None:
    h = 0.2 * 720 / 2 / 1280  # the overlays' height
    # above each head
    y1, y2 = (0.5 - w * (0.5 + overlays.CROWN) - overlays.GAP - h / 2 for w in (0.2, 0.3))

    def at(p: overlays.Shown, t: float) -> list[float]:
        return [round(float(v), 4) for v in d.pose(p, t)[:3]]

    def near(got: list[float], *want: float) -> bool:
        return bool(np.allclose(got, want, atol=2e-4))

    d = drawer(
        icon(), icon(position="overlapping"), icon(position="tracking"), icon(offset=[0.1, -0.05])
    )
    above, over, track, moved = d.shown
    # still, where the head is on average
    assert at(above, 0.5) == at(above, 0.9) and near(at(above, 0.5), 0.424, y1, 1)
    assert at(over, 0.5) == at(over, 0.9) and near(at(over, 0.5), 0.424, 0.5, 1)
    assert near(at(track, 0.4), 0.42, y1, 1) and near(at(track, 0.8), 0.44, y1, 1)  # with the head
    assert near(at(moved, 0.5), 0.524, y1 - 0.05, 1)

    # over the cut to the closer shot
    d = drawer(icon(at=11.5), icon(at=11.5, position="tracking"))
    still, track = d.shown
    # its size, above the head again
    assert near(at(still, 1.96), 0.487, y1, 1) and near(at(still, 2.2), 0.5, y2, 1)
    # as much larger as the head, beside it as before
    assert near(at(track, 2.2), 0.5, 0.5 + 1.5 * (y1 - 0.5), 1.5)
    assert track.pics[0].shape[1] == 1.5 * still.pics[0].shape[1]  # drawn at its largest: sharp

    # along a path of its own, in seconds and places of the recording: straight from point to
    # point, still outside them, and through the framing of the shot, twice as close after the cut
    hand = [[10.4, 0.3, 0.6], [10.8, 0.5, 0.7], [31, 0.5, 0.7]]
    d = drawer(
        icon(path=hand, dur=2.4),
        icon(path=hand, dur=2.4, position="tracking", offset=[0.1, 0]),
        icon(at=30.5, path=hand),
    )
    a, b, c = d.shown
    assert (
        near(at(a, 0.4), 0.3, 0.6, 1)
        and near(at(a, 0.6), 0.4, 0.65, 1)
        and near(at(a, 1.6), 0.5, 0.7, 1)
    )
    assert near(at(b, 0.6), 0.5, 0.65, 1) and near(at(c, 2.96), 0.5, 0.9, 1)

    x0, y0, x1, y1 = box(frame(drawer(icon(offset=[0.9, -0.9])), 0.6))
    assert (x1, y0) == (720 - 36, 64)  # whole, 5 % from the edges


def test_entrance_and_end() -> None:
    d = drawer(*(icon(side=s) for s in ("left", "right", "top", "bottom")), icon(enter="fade-in"))
    rest = np.array(d.pose(d.shown[0], 0.5)[:2])
    for p, side in zip(d.shown, ((-1, 0), (1, 0), (0, -1), (0, 1))):
        path = np.array([d.pose(p, n / 25)[:2] for n in range(25)]) - rest
        away = path @ side
        # from its side, ...
        assert np.allclose(path, np.outer(away, side)) and away[0] > 0.1, side
        # ever closer, in place after 0.4 s
        assert (np.diff(away[:10]) < 0).all() and np.allclose(away[9:], 0)
    alpha = [d.pose(d.shown[4], n / 25)[3] for n in range(25)]
    assert np.allclose(alpha[:10], np.arange(1, 11) / 10) and np.allclose(
        alpha[-5:], (1, 0.8, 0.6, 0.4, 0.2)
    )
    assert all(np.isclose(d.pose(p, 0.96)[3], 0.2) for p in d.shown)  # each fades out ...
    d = drawer(icon(exit_dur=0.4), icon(exit_dur=0))
    # ... for as long as it says, or not at all
    assert np.allclose([d.pose(p, 0.96)[3] for p in d.shown], (0.1, 1))


def test_pictures() -> None:
    for asset in ("red.svg", "red.png"):
        img = frame(drawer(icon(asset=asset, position="overlapping")), 0.6)
        x0, y0, x1, y1 = box(img)
        assert (x1 - x0, y1 - y0) == (144, 72) and tuple(img[(y0 + y1) // 2, (x0 + x1) // 2]) == (
            0,
            0,
            255,
        ), asset
    img = frame(drawer(dict(type="text", text="R&D <AI>", at=10, width=0.5)), 0.6)
    x0, _, x1, _ = box(img)
    # white in a black outline
    assert x1 - x0 == 360 and (img == 255).all(2).any() and (img == 0).all(2).any()
    if not overlays.EMOJI_FILE:
        print("no font with emoji here: the emoji are not checked")
        return
    # an emoji alone or among words, joined, a flag, a keycap, with a skin tone: in its colours,
    # never an empty box
    for text in (
        "\U0001f525",
        "\u2764\ufe0f",
        "hot \U0001f525",
        "I \u2764\ufe0f it",
        "Italy \U0001f1ee\U0001f1f9!",
        "dev \U0001f468\u200d\U0001f4bb",
        "1\ufe0f\u20e3 first",
        "OK \U0001f44d\U0001f3fd",
    ):
        pic = overlays.draw_text(text, 400)
        solid = pic[..., 3] > 200
        colour = solid & (np.ptp(pic[..., :3].astype(int), axis=2) > 40)
        # Windows has no flags: it writes the two letters
        letters = "\U0001f1ee" in text and overlays.EMOJI_FONT == "Segoe UI Emoji"
        assert abs(pic.shape[1] - 400) <= 8 and (letters or colour.sum() > 0.05 * solid.sum()), (
            text,
            pic.shape,
        )


def test_sticker_edge() -> None:
    """The quick way to an edge comes out as the plain one does, but for a pixel along it."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><filter id="e" '
        'x="-30%" y="-30%" width="160%" height="160%"><feMorphology in="SourceAlpha" '
        'operator="dilate" radius="6.0" result="fat"/><feFlood flood-color="#fff"/><feComposite '
        'in2="fat" operator="in" result="w"/><feMerge><feMergeNode in="w"/><feMergeNode '
        'in="SourceGraphic"/></feMerge></filter></defs><circle cx="50" cy="50" r="30" '
        'fill="#c00" filter="url(#e)"/></svg>'
    )
    quick = overlays.quick_edges(svg)
    assert quick.count("<feMorphology") == 2 and overlays.quick_edges(quick) == quick
    a, b = (overlays.draw_svg(s, width=400)[..., 3] > 127 for s in (svg, quick))
    near = np.ones((5, 5), np.uint8)
    assert a.sum() > np.pi * 135**2  # the edge is there
    assert not (a & ~cv2.dilate(b.astype(np.uint8), near).astype(bool)).any()
    assert not (b & ~cv2.dilate(a.astype(np.uint8), near).astype(bool)).any()


def test_strangers_logo() -> None:
    """A file from somewhere can be strange, and a logo can be lost on a large, empty page.

    Neither costs hours or gigabytes, and the logo is as large and as sharp as one that fills its
    page.
    """
    began = time.monotonic()
    # 0.4 MB
    overlays.quick_edges("<svg><!-- <feMorphology" + ' radius="1"' * 40_000 + " --></svg>")
    assert time.monotonic() - began < 5, (
        "twice the length takes four times as long: a minute for this one, and a day for 20 MB"
    )
    drawn, real = [], overlays.draw_svg

    def seen(svg: str, **how) -> np.ndarray:
        drawn.append(real(svg, **how))
        return drawn[-1]

    def logo(page: str, x: int = 0, y: int = 0, svg: str = "svg") -> np.ndarray:
        (Path(d) / "logo.svg").write_text(
            f'<?xml version="1.0"?><{svg} xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:s="http://www.w3.org/2000/svg" {page}><path transform="translate({x} {y})" '
            f'd="M0 0h20v50H0zM40 0h20v50H40zM80 0h20v20H80z" fill="#06f"/></{svg}>'
        )
        return overlays.draw_icon(Path(d) / "logo.svg", 300)

    overlays.draw_svg = seen
    try:
        with tempfile.TemporaryDirectory() as d:
            want = logo('viewBox="0 0 100 50"')
            for page, svg in (
                ('viewBox="0 0 2500 2500"', "svg"),
                ('width="210mm" height="210mm" viewBox="0 0 2500 2500"', "svg"),
                ('width="2500" height="2500px"', "svg"),
                ('x="0px" y="0px" viewBox="0 0 2500 2500"', "s:svg"),
            ):
                got = logo(page, 2000, 100, svg)  # it takes 4 % of its page's width
                assert abs(got.shape[1] - 300) <= 3 and abs(got.shape[0] - 150) <= 3, (
                    page,
                    got.shape,
                )
                assert np.abs(cv2.resize(got, want.shape[1::-1]).astype(int) - want).mean() < 4, (
                    page
                )
    finally:
        overlays.draw_svg = real
    assert max(img.shape[0] * img.shape[1] for img in drawn) <= 25_000_000, (
        "at ten bytes for a pixel"
    )


def test_confetti() -> None:
    plain, party = (drawer(icon(confetti=c, dur=2.0)) for c in (False, True))
    assert (frame(plain, 0.2) == frame(party, 0.2)).all()  # not before the icon lands
    a, b = frame(plain, 0.8), frame(party, 0.8)
    x0, y0, x1, y1 = box(a)
    # all around, behind it
    assert (a != b).any(2).sum() > 2000 and (a[y0:y1, x0:x1] == b[y0:y1, x0:x1]).all()
    assert (b == frame(party, 0.8)).all()  # the same in every render


def test_meme_fits() -> None:
    for layout, x, y, w, h in (
        ("full-screen", 0, 0, 720, 1280),
        ("top-half", 0, 0, 720, 640),
        ("centred", 86, 435, 547, 410),
    ):
        # wide, square and tall: a red square in the middle of green
        for gw, gh in ((320, 180), (180, 180), (180, 320)):
            pic = plain("G", gw, gh)
            pic[gh // 2 - 30 : gh // 2 + 30, gw // 2 - 30 : gw // 2 + 30] = plain("R", 1, 1)
            d = drawer(meme(layout=layout), gif=gif(pic))
            img, case = frame(d, 0.6), (layout, gw, gh)
            # all of it
            assert (img[y : y + h, x : x + w] != GREY).any(2).all() and box(img) == (
                x,
                y,
                x + w,
                y + h,
            ), case
            assert (img != GREY).any(2).sum() == w * h, case  # and nothing else
            ys, xs = np.nonzero(img[..., 2] > img[..., 1])
            # as large as it takes to cover it, the square still a square, in the middle
            side = 60 * max(w / gw, h / gh)
            assert np.allclose((np.ptp(xs) + 1, np.ptp(ys) + 1), side, atol=2), (
                *case,
                np.ptp(xs) + 1,
                np.ptp(ys) + 1,
                side,
            )
            assert np.allclose(
                (xs.mean(), ys.mean()), (x + (w - 1) / 2, y + (h - 1) / 2), atol=1
            ), case
            # it comes in: not there at once
            assert (frame(d, 0) == GREY).all(2)[y : y + h, x : x + w].any(), case
        clear = frame(
            drawer(meme(layout=layout), gif=gif(np.hstack([plain("clear"), plain("R")]))), 0.6
        )
        # what is transparent in it hides the picture too
        assert (clear[y + h // 2, x + 9] == 255).all(), layout
        still = frame(drawer(meme(layout=layout, asset="hole.png")), 0.6)  # and in a PNG
        assert (
            box(still) == (x, y, x + w, y + h) and (still[y + h // 2, x + w // 2] == 255).all()
        ), layout


def test_meme_on_its_pattern() -> None:
    """Where a meme's picture is clear, its pattern shows: as wide as the meme's part of the frame,
    side by side, and further to the lower right on each frame.
    """
    on = dict(layout="top-half", asset="half.png", dur=3.9, exit_dur=0)
    d = drawer(meme(**on, pattern="overlays/pattern-four.png"))
    # 1.25 s apart: at 0.04 of its width a second, a twentieth of it, which is 36 px
    a, b = (frame(d, t)[:640].astype(int) for t in (2.5, 3.75))
    assert overlays.drift(2.5) == (0.1, 0.1) and overlays.drift(25) == (1, 1)
    for img in (a, b):  # the picture covers it: red on the right, as it was
        assert (img[:, 380:] == (0, 0, 255)).all()
    # one pattern from edge to edge, 72 px along after 2.5 s: its colours meet there, and the
    # right and lower ones come in again at the left and on top
    green, blue, white, red = (0, 255, 0), (255, 0, 0), (255, 255, 255), (0, 0, 255)
    assert [tuple(a[y, x]) for y in (150, 500) for x in (40, 100, 300)] == [
        *(green, blue, blue),
        *(white, red, red),
    ]
    assert [tuple(a[y, 100]) for y in (30, 420, 444)] == [red, blue, red]
    # it moves, as it is, to the right and down
    assert np.abs(b[36:, 60:340] - a[:-36, 24:304]).max() <= 1
    assert np.abs(b - a)[:, 24:340].max() == 255
    # after 25 s it is where it began, and goes on from there
    tile, clear = d.shown[0].tile, np.zeros((640, 720, 4), np.float32)
    at = [clear.copy() for _ in range(3)]
    for pic, seconds in zip(at, (2.5, 27.5, 52.5)):
        overlays._on_pattern(pic, tile, seconds)
    assert np.abs(at[0] - at[1]).max() < 0.01 and np.abs(at[0] - at[2]).max() < 0.01
    assert (at[0][..., 3] == 1).all() and (at[0][..., :3].round() == a)[:, 24:340].all()
    # without one, what is clear is white, as before
    assert (frame(drawer(meme(**on)), 2.5)[:640, 24:340] == 255).all()
    # and a picture that is clear nowhere shows nothing of it
    full = drawer(
        meme(layout="top-half", pattern="overlays/pattern-four.png"), gif=gif(plain("G"))
    )
    assert (frame(full, 0.6)[:640].argmax(2) == 1).all()


def test_meme_plays() -> None:
    clip = gif(*map(plain, "RRGB"))  # red for 0.4 s, green and blue for 0.2 s each

    # in the middle of each frame of the first 2 s: nothing, or the GIF's colour
    def seen(**kw) -> str:
        d = drawer(meme(at=10.2, enter="fade-in", enter_dur=0.2, **kw), gif=clip)
        return "".join(
            "BGR"[px.argmax()] if np.ptp(px) else "."
            for px in (frame(d, n / 25)[640, 360] for n in range(50))
        )

    # and again from its start
    assert seen(dur=1.4) == "." * 5 + "R" * 10 + "G" * 5 + "B" * 5 + "R" * 10 + "G" * 5 + "." * 10
    assert seen(dur=0.48) == "." * 5 + "R" * 10 + "G" * 2 + "." * 33  # cut off
    assert seen(dur=1.4, asset="red.png") == "." * 5 + "R" * 35 + "." * 10  # a still stays
    # what stays in it is in memory once
    assert len({id(pic) for pic in drawer(meme(), gif=clip).shown[0].pics}) == 3


def test_meme_makes_room() -> None:
    # a picture brighter and brighter towards its bottom
    rows = np.uint8(50 + np.arange(1280) // 8)[:, None, None]
    # over the cut to the closer shot
    d = drawer(meme(layout="top-half", side="top", dur=2.4), gif=gif(plain("G")))
    for n in range(60):
        img = np.broadcast_to(rows, (1280, 720, 3)).copy()
        up = d(img, n / 25)
        # under the GIF: the picture, moved down
        below = img[(img[:, 0] != img[:, 0, :1]).any(1).sum() :, 0, 0].astype(int)
        # and only it: nothing shows between the two on the way
        assert (np.diff(below) >= 0).all(), n
        if 10 <= n < 55:
            # face at 3/4
            assert (
                len(below) == 640
                and below[320] == rows[640, 0, 0]
                and np.isclose(up, overlays.SEAM)
            ), n
        assert 0 < up <= overlays.SEAM, n
    # the caption is back, or never moved
    assert d(img, 2.4) == 0 and drawer(meme(), gif=gif(plain("G")))(img, 0.6) == 0


def test_meme_takes_over() -> None:
    rows = np.uint8(50 + np.arange(1280) // 8)[:, None, None]
    top = dict(layout="top-half", side="top", exit_dur=0)

    def seen(n: int, **first) -> tuple[int, int]:
        """On frame n, with a second meme from 1 s on: the rows the GIF covers, and how far down
        the picture is (within 8 px; 320 puts the face at 3/4).
        """
        d = drawer(meme(**{**top, **first}), meme(**top, at=11, dur=0.8), gif=gif(plain("G")))
        img = np.broadcast_to(rows, (1280, 720, 3)).copy()
        up = d(img, n / 25)
        covered = int((img[:, 0, 0] != img[:, 0, 1]).sum())
        down = 8 * (int(rows[960, 0, 0]) - int(img[960, 0, 0]))
        # the caption goes with the picture
        assert np.isclose(up, overlays.SEAM) == (down == 320), n
        return covered, down

    # one goes at once as the next begins: that one is in place on its first frame, and the picture
    # stays down
    assert {seen(n, dur=1.0) for n in range(15, 45)} == {(640, 320)}
    # after a gap, or one that fades away and lets the picture
    for first in (dict(dur=0.8), dict(dur=1.0, exit_dur=0.2)):
        # back up, the second comes in as any other
        covered, down = seen(25, **first)
        assert 0 < covered < 640 and 0 < down < 320, first
