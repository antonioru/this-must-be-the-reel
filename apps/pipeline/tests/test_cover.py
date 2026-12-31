"""Checks of the cover: where the face comes, the headline's place, the cut-out, and a whole one
through the command, on a made-up recording with nobody in it (so macOS's own part, which finds the
person, has nobody to find).
"""

import contextlib
import io
import json
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from pydantic import ValidationError
from reel_ir import Cover, CoverItem, Cut, Faces, Icon, Source, house_look, save
from reel_pipeline import cover
from reel_pipeline.__main__ import main
from test_creative import put, studio

GRID = (240, 1680)  # what a profile shows of 1920


def test_place() -> None:
    """The face comes out at one size in one place, however it was filmed, and the photo always
    fills the cover.
    """
    for size, face, zoom in (
        ((1080, 1920), (0.6, 0.45, 0.3), 1),
        ((1080, 1920), (0.5, 0.5, 0.2), 1),
        ((3840, 2160), (0.5, 0.4, 0.08), 1),
        ((1080, 1920), None, 1),
        ((1080, 1920), (0.1, 0.1, 0.5), 0.6),
        ((1080, 1920), (0.9, 0.9, 0.3), 2),
    ):
        k, _, left = (m := cover._place(size, face, zoom))[0]
        top = m[1, 2]
        assert (
            left <= 0.01
            and top <= 0.01
            and left + k * size[0] >= 1079.9
            and top + k * size[1] >= 1919.9
        ), (size, face, m)
        if face and zoom == 1:
            assert (
                abs(k * face[2] * size[0] - 0.4 * 1080) < 1
                and abs(face[0] * size[0] * k + left - 0.53 * 1080) < 1
            ), m
            assert abs(face[1] * size[1] * k + top - 0.508 * 1920) < 1, m


def test_headline() -> None:
    assert cover._headline(" \n") == []
    for text in (
        "NO",
        "THE AIs HAD\nA BABY",
        "one\ntwo\nthree\nfour",
        "A very long line that goes on for a good while\nyes",
    ):
        lines = cover._headline(text)
        assert len(lines) == len(text.splitlines())
        for pic, _, y in lines:
            assert (
                pic.shape[1] <= 0.89 * 1080
                and y - pic.shape[0] / 2 >= GRID[0] - 2
                and y + pic.shape[0] / 2 <= cover.HEAD[1] + 2
            ), text
        assert all(a[2] < b[2] for a, b in zip(lines, lines[1:]))


def test_low() -> None:
    """A head that would hide the headline gets it in front, below the chin: in most wide
    recordings, and with little room above the head. All of it can be read there, also on a
    profile. With room above the head, the cover is what it always was, to the byte.
    """
    # much room above, and little
    for (w, h), x, y, wide, zoom, low in (
        ((1080, 1920), 0.5, 0.46, 0.33, 1, False),
        ((1080, 1920), 0.5, 0.33, 0.33, 1, True),
        # close, by hand; a webcam
        ((1080, 1920), 0.5, 0.46, 0.33, 2, True),
        ((1280, 720), 0.33, 0.36, 0.17, 1, True),
        # near, and far
        ((1280, 720), 0.5, 0.5, 0.3, 1, True),
        ((1280, 720), 0.6, 0.4, 0.08, 1, False),
    ):
        high, mask, cx = 1.35 * wide * w / h, np.zeros((h, w), np.uint8), round(x * w)
        # the head with its hair
        cv2.ellipse(
            mask,
            (cx, round((y - high / 8) * h)),
            (round(0.6 * wide * w), round(0.62 * high * h)),
            0,
            0,
            360,
            255,
            -1,
        )
        cv2.rectangle(
            mask,
            (cx - round(wide * w), round((y + high / 2) * h)),
            (cx + round(wide * w), h),
            255,
            -1,
        )
        photo = np.dstack([np.linspace(60, 120, w * h).reshape(h, w)] * 3).astype(np.uint8)
        cut = SimpleNamespace(source=SimpleNamespace(width=w, height=h))
        faces = Faces(faces=[(0, 0.5, 0.9, 0.1, 0.1), (9, x, y, wide, high)])

        def drawn(
            headline: str, cutout: bool = True, items: Sequence[CoverItem] = ()
        ) -> np.ndarray:
            with (
                patch.object(cover, "_photo", return_value=photo),
                patch.object(cover, "_person", return_value=mask),
            ):
                return cover.draw(
                    Cover(at=9, zoom=zoom, headline=headline, items=[*items], cutout=cutout),
                    cut,
                    None,
                    faces,
                    None,
                    None,
                )[0].astype(int)

        whole = drawn("STOP\nTHIS", cutout=False)
        letters = np.abs(whole - drawn("", cutout=False)).max(2) > 125
        hidden = (np.abs(drawn("STOP\nTHIS") - whole).max(2)[letters] > 40).mean()
        rows = np.flatnonzero(letters.any(1))
        assert hidden < (0.01 if low else 0.1), (
            f"{(w, y, wide)}: the presenter hides {hidden:.0%} of the headline"
        )
        m, chin = cover._place((w, h), (x, y, wide), zoom), (y + high / 2) * h
        assert (
            GRID[0] <= rows[0]
            and rows[-1] <= GRID[1]
            and (rows[0] > min(chin * m[1, 1] + m[1, 2], 1300)) == low
        ), (w, y, wide, rows[0], rows[-1])
        if not low:  # the photo, the headline, the presenter
            was, lies = (
                cv2.warpAffine(
                    i, m, (1080, 1920), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
                )
                for i in (photo, mask)
            )
            img = was.astype(np.float32)
            for pic, *at in (
                *cover._headline("STOP\nTHIS"),
                (cover._cut_out(was, lies), 540, 960),
            ):
                cover._over(img, pic, *at)
            assert np.array_equal(
                drawn("STOP\nTHIS"), np.clip(img, 0, 255).round().astype(np.uint8)
            ), "not the cover of before"

    def rows() -> np.ndarray:
        return np.flatnonzero((np.abs(drawn("STOP\nTHIS") - drawn("")).max(2) > 125).any(1))

    def lying(*spots: dict) -> np.ndarray:
        return drawn("STOP\nTHIS", items=[CoverItem(kind="tag", text="HI", **at) for at in spots])

    alone = mask.copy()
    # not in the face
    for left, right, what, low in (
        (-45, 45, "a hat", True),
        (40, 130, "somebody taller beside them", True),
        (60, 85, "a finger", False),
    ):
        cv2.rectangle(mask, (cx + left, 100), (cx + right, h), 255, -1)
        r = rows()
        assert GRID[0] <= r[0] and r[-1] <= GRID[1] and (r[0] > 1200) == low, (what, r[0], r[-1])
        assert np.array_equal(lying(*cover.SPOTS), lying(*cover.LOW)) == low, (
            f"{what}: the stickers go out of the way of a low headline, and only then"
        )
        own = cover.SPOTS[0] | {"x": 0.18}
        assert not np.array_equal(lying(own), lying(cover.LOW[0])), (
            f"{what}: a sticker that somebody moved stays there"
        )
        mask[:] = alone
    faces = Faces(faces=[(9, x, 0.1, wide, high)])
    assert rows()[0] > cover.HEAD[1], (
        "by the face it goes down, and the stickers lie where it was: a cut-out without its hair "
        "changes nothing"
    )
    words = drawn("STOP\nTHIS")
    over = drawn(
        "STOP\nTHIS", items=[CoverItem(kind="bubble", text="HI", x=0.5, y=0.43, width=0.9)]
    )
    letters = np.abs(words - drawn("")).max(2) > 125
    assert (np.abs(words - over).max(2)[letters] > 40).mean() < 0.02, (
        "a low headline lies over the stickers: those of an older cover are where it goes"
    )
    assert cover._lies(cut, Faces(faces=[]), 9)[1:] == (cover.H, 0), "nobody in the whole video"


def test_stickers() -> None:
    """The stickers of a cover that makes itself lie in SPOTS, also once the page has saved it:
    `draw` knows them by that.
    """
    with studio() as (_, p):
        put(p, Icon(type="icon", asset="overlays/acme.svg", words="three", dur=0.8))
        (p / "analysis").mkdir(exist_ok=True)
        (p / "analysis/visual.json").write_text(
            json.dumps({"data": {"faces": [{"t": 0.2, "found": True, "sharpness": 1, "yaw": 0}]}})
        )
        item = Cover.model_validate_json(cover.plain(p)[0].model_dump_json()).items[0]
        assert item == item.model_copy(update=cover.SPOTS[0]), item


def test_cut_out() -> None:
    photo, mask = np.full((1920, 1080, 3), 90, np.uint8), np.zeros((1920, 1080), np.uint8)
    cv2.ellipse(mask, (540, 1000), (300, 500), 0, 0, 360, 255, -1)
    cv2.rectangle(mask, (840, 900), (1000, 920), 255, -1)  # a chair's arm, thin
    cv2.rectangle(mask, (40, 1400), (160, 1500), 255, -1)  # something else
    cv2.rectangle(mask, (0, 0), (1080, 200), 150, -1)  # hardly anybody
    cv2.circle(mask, (540, 750), 90, 0, -1)  # between two hands, as large as a real one
    cv2.circle(mask, (540, 1250), 130, 0, -1)  # the space below an arm
    out = cover._cut_out(photo, mask)
    assert out[750, 540].tolist() == [90, 90, 90, 255] and not out[1250, 540, 3], (
        "a small hole is closed, a big one stays"
    )
    assert (
        out[1000, 540].tolist() == [90, 90, 90, 255]
        and not out[910, 950, 3]
        and not out[1450, 100, 3]
        and not out[100, 540, 3]
    )
    # the paper round them
    assert out[1000, 540 - 306, 3] == 255 and min(out[1000, 540 - 306, :3]) > 200
    lamp, head = np.zeros_like(mask), np.zeros_like(mask)
    cv2.circle(lamp, (540, 400), 105, 255, -1)  # what the model finds in an empty room
    # all that it finds of somebody in the clothes of the wall, at the smallest zoom
    cv2.ellipse(head, (570, 975), (150, 200), 0, 0, 360, 255, -1)
    assert cover._cut_out(photo, head)[975, 570, 3] == 255
    for nobody in (np.zeros_like(mask), lamp):
        try:
            cover._cut_out(photo, nobody)
        except ValueError as e:
            assert "nobody" in str(e)
        else:
            raise AssertionError("cut out nobody")


def test_nobody() -> None:
    """The part of this system that finds the person runs, and says in words that there is nobody:
    the page then leaves the photo whole.
    """
    try:
        assert cover._person(np.full((640, 360, 3), 128, np.uint8)).shape == (640, 360)
    except ValueError as e:
        assert "cuts you out" in str(e) or "cut you out" in str(e), e


def test_model() -> None:
    """Elsewhere than on macOS a model finds the person.

    While it is not there, or damaged, a sentence says what helps.
    """
    with tempfile.TemporaryDirectory() as d:
        model = Path(d) / cover.MODNET_FILE
        for damaged in (False, True):
            if damaged:
                model.write_bytes(bytes(1000))
            try:
                cover._matte(np.zeros((640, 360, 3), np.uint8), model)
            except ValueError as e:
                assert "was not fetched" in str(e) and "switch the cut-out off" in str(e)
            else:
                raise AssertionError("no model, and it found somebody")


def test_format() -> None:
    for bad in (
        {"kind": "sticker"},
        {"kind": "tag", "text": " "},
        {"kind": "sticker", "asset": "overlays/../x.svg"},
        {"kind": "sticker", "asset": "sfx/x.svg"},
        {"kind": "sticker", "asset": "cover/x.gif"},
        {"kind": "tag", "text": "a", "x": 2},
    ):
        try:
            CoverItem.model_validate({"x": 0.5, "y": 0.5} | bad)
        except ValidationError:
            continue
        raise AssertionError(f"accepted {bad}")


def test_command() -> None:
    with tempfile.TemporaryDirectory() as d:
        edit, own = Path(d) / "edit", Path(d) / "cover"
        (edit / "overlays").mkdir(parents=True)
        own.mkdir()
        video = Path(d) / "rec.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=gray:s=270x480:r=25:d=2",
                "-pix_fmt",
                "yuv420p",
                str(video),
            ],
            check=True,
        )
        save(
            edit / "cut.json",
            Cut(
                source=Source(
                    path=str(video),
                    size_bytes=1,
                    mtime=0,
                    duration_s=2,
                    fps=25,
                    frame_count=50,
                    width=270,
                    height=480,
                    video_codec="h264",
                ),
                output=(720, 1280),
                analysed_at="",
                saved_at="",
                scenes=[],
            ),
        )
        save(edit / "color.json", house_look())
        save(edit / "faces.json", Faces(faces=[(0, 0.5, 0.5, 0.4, 0.3)]))
        (edit / "overlays/red.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" '
            'height="10" fill="#f00"/></svg>'
        )
        red = CoverItem(kind="sticker", asset="overlays/red.svg", x=0.25, y=0.6, width=0.2)
        said = [
            CoverItem(kind="bubble", text="IT\u2019S 1,000\nno?", x=0.8, y=0.6),
            CoverItem(kind="tag", text="HELLO I AM\nBOB", x=0.5, y=0.8, turn=9),
        ]
        out = Path(d) / "x/out.jpg"

        def run(c: Cover) -> tuple[int, str]:
            save(own / "cover.json", c)
            with contextlib.redirect_stdout(io.StringIO()) as o:
                return main(["cover", "--edit", str(edit), "--out", str(out)]), o.getvalue()

        # past the end: its last moment
        code, answer = run(Cover(at=99, cutout=False, headline="HI\nTHERE", items=[red, *said]))
        assert code == 0
        heights, img = json.loads(answer)["heights"], cv2.imread(str(out))
        assert (
            img.shape == (1920, 1080, 3)
            and len(heights) == 3
            and abs(heights[0] - 0.2 * 1080 / 1920) < 0.002
        ), heights
        b, g, r = img[1152, 270].astype(int)
        assert r > 230 and g < 40 and b < 40  # the sticker, where it was put
        was = out.read_bytes()
        for bad in (
            Cover(at=0, cutout=False, items=[red.model_copy(update={"asset": "cover/red.svg"})]),
            Cover(at=0, cutout=False, items=[CoverItem(kind="bubble", text="œuf", x=0, y=0)]),
        ):
            assert run(bad)[0] == 1 and out.read_bytes() == was
        assert not (own / "cover.jpg").exists()
