"""An ordinary copy of a phone's recording (engine/analysis/phone_video.py): when one is needed,
what comes out of it, the table for HDR, and that an analysis makes it once and leaves nothing half
made (a small clip that ffmpeg draws; no recording, no models).
"""

import shutil
import subprocess
import tempfile
from contextlib import suppress
from pathlib import Path
from unittest import mock

import numpy as np

from engine import ffmpeg
from engine.analysis import phone_video
from engine.analysis.stages import StageRunner, start_edit
from engine.config import Inputs, load_settings
from shared import Reel

GOOD = {
    "codec_name": "h264",
    "pix_fmt": "yuv420p",
    "r_frame_rate": "30/1",
    "avg_frame_rate": "30/1",
}


def clip(to: Path, marks: str = "null") -> Path:
    """2 s of a test picture, red at the left and blue at the right, with a tone.

    marks: a filter that sets what the file says of its colours.
    """
    picture = (
        "color=red:s=320x180:r=30:d=2,drawbox=x=iw/2:w=iw/2:h=ih:color=blue:t=fill,"
        f"format=yuv420p,{marks}"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            picture,
            "-f",
            "lavfi",
            "-i",
            "sine=d=2",
            "-c:v",
            "libx264",
            "-fps_mode",
            "vfr",
            "-c:a",
            "aac",
            "-shortest",
            str(to),
        ],
        check=True,
    )
    return to


def turned(video: Path, to: Path) -> Path:
    """The same file with a phone's mark: turn it when you show it."""
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-display_rotation:v:0",
            "-90",
            "-i",
            str(video),
            "-c",
            "copy",
            str(to),
        ],
        check=True,
    )
    return to


def test_needed() -> None:
    assert (
        phone_video.needs_copy(GOOD)
        == []
        == phone_video.needs_copy(GOOD | {"r_frame_rate": "0/0", "pix_fmt": "yuvj420p"})
    )
    assert phone_video.needs_copy(GOOD | {"avg_frame_rate": "30000/1001"}) == [], (
        "the same, written another way"
    )
    assert phone_video.needs_copy(GOOD | {"codec_name": "hevc"}) == ["format"], (
        "a phone that has HDR switched off: not every browser plays it"
    )
    assert phone_video.needs_copy(
        {
            "codec_name": "hevc",
            "pix_fmt": "yuv420p10le",
            "r_frame_rate": "120/1",
            "avg_frame_rate": "2997/100",
            "color_transfer": "arib-std-b67",
            "side_data_list": [{"rotation": -90}],
        }
    ) == ["turned", "hdr", "format", "rate"]


def test_table() -> None:
    # where each has its white paper (BT.2408)
    for transfer, white in (("arib-std-b67", 0.75), ("smpte2084", 0.58)):
        rows = np.array(
            [line.split() for line in phone_video.table(transfer).splitlines()[1:]], float
        ).reshape(33, 33, 33, 3)
        grey = np.array([rows[i, i, i] for i in range(33)])
        assert np.ptp(grey, 1).max() < 0.01 and (np.diff(grey[:, 0]) >= 0).all(), (
            "grey stays grey, and darker stays darker"
        )
        assert (
            grey[0].max() == 0
            and grey[-1].min() > 0.97
            and abs(np.interp(white, np.linspace(0, 1, 33), grey[:, 0]) - 0.86) < 0.03
        ), grey


def test_copy() -> None:
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "disk").mkdir()
        # a Movies folder on another disk: the analysis is behind a link. Windows lets not everyone
        # make one
        with suppress(OSError):
            (d / "analysis").symlink_to(d / "disk", target_is_directory=True)
        plain = clip(d / "plain.mp4")
        # each fifth picture is missing
        marks = (
            "select=mod(n\\,5),"
            "setparams=color_trc=arib-std-b67:color_primaries=bt2020:colorspace=bt2020nc"
        )
        phone = turned(clip(d / "side.mp4", marks), d / "phone.mov")
        assert (ffmpeg.probe(phone).width, ffmpeg.probe(phone).height) == (180, 320), (
            "upright, as ffmpeg gives its pictures"
        )

        def project(video: Path, analysis: Path = d / "analysis") -> StageRunner:
            return StageRunner(
                Inputs(video=video, script=None),
                Reel(None, d / "edit", analysis),
                load_settings(None),
                set(),
            )

        src, why = project(plain).look()
        assert (
            why == [] and src.path == str(plain) and not (d / "analysis/recording.mp4").exists()
        ), "an ordinary one is used as it is"
        # the user's file, with the name of the copy, in the folder of the analysis
        for own in (plain, phone):
            shutil.copyfile(own, d / "analysis/recording.mp4")
            try:
                project(d / "analysis/recording.mp4").look()
            except ValueError as e:
                assert (
                    "rename the recording" in str(e)
                    and (d / "analysis/recording.mp4").read_bytes() == own.read_bytes()
                )
            else:
                raise AssertionError("the user's recording would be deleted")
            (d / "analysis/recording.mp4").unlink()
        src, why = project(phone).look()
        assert why == ["turned", "hdr", "rate"] and src.path == str(phone)
        src, real = project(phone).copy(src, why), (d / "analysis").resolve()
        assert (
            src.path == str(real / "recording.mp4")
            and (src.width, src.height, src.fps) == (180, 320, 30)
            and abs(src.duration_s - 2) < 0.1
        )
        assert phone_video.needs_copy(ffmpeg.streams(Path(src.path))["video"]) == [] and project(
            phone
        ).look() == (src, []), "made once"
        assert project(phone, real).look() == (src, []), "and also found without the link"
        assert project(phone).path("report") == real / "report", (
            "the whole analysis is in the real folder"
        )
        # with another ffmpeg, the next copy has another size: the edit would go aside
        own = ffmpeg.probe(phone)
        assert (src.size_bytes, src.mtime) == (own.size_bytes, own.mtime), (
            "it says whose copy it is"
        )
        picture = ffmpeg.grab_frame(Path(src.path), 1, 180)
        top, bottom = picture[40, 90], picture[280, 90]  # BGR: what was left is now on top
        assert top[2] > 120 > top[0] and bottom[0] > 120 > bottom[2], (top, bottom)

        start_edit(src, here := Reel(None, d / "edit", d / "analysis"))
        # the user's
        (d / "edit/color.json").write_text(
            (d / "edit/color.json").read_text().replace("\n", "\n ")
        )
        # it is made again: no other recording, so the edit stays
        (d / "analysis/recording.mp4").unlink()
        again = project(phone)
        src, why = again.look()
        assert why, "gone, so needed"
        start_edit(again.copy(src, why), here)
        assert [f.name for f in d.glob("edit*")] == ["edit"]

        table, phone_video.table = phone_video.table, lambda transfer: "no table"
        try:
            phone_video.make(phone, d / "never.mp4")
        except RuntimeError as e:
            first, _, rest = str(e).partition("\n")  # the page shows the first line
            assert rest.endswith(
                first.removeprefix("this video could not be prepared: ")
            ) and not list(d.glob("*never*")), e
        else:
            raise AssertionError("no table, and no error")
        finally:
            phone_video.table = table
        # stopped in the middle: a part is there
        count, phone_video.counter = phone_video.counter, lambda *_: lambda _: 1 / 0
        try:
            phone_video.make(phone, d / "never.mp4")
        except ZeroDivisionError:
            assert not list(d.glob("*never*")), "gigabytes that nobody sees"
        else:
            raise AssertionError("it was not stopped")
        finally:
            phone_video.counter = count

        room, phone_video.ROOM = phone_video.ROOM, 1e12
        (d / ".never.mp4").write_text("the part of a run that was ended hard")
        try:
            phone_video.make(phone, d / "never.mp4")
        except ValueError as e:
            assert "not enough room" in str(e) and "GB needed" in str(e)
            assert not (d / ".never.mp4").exists(), "it would take room for ever"
        else:
            raise AssertionError("it began without room")
        finally:
            phone_video.ROOM = room
        for number, kind, words in (
            (32, RuntimeError, "an earlier try still prepares"),
            (5, PermissionError, "denied"),
        ):
            kept = PermissionError(13, "Access is denied")
            # Windows deletes no file that a program has open (32), nor one where we may not write
            # (5)
            kept.winerror = number
            with mock.patch.object(Path, "unlink", side_effect=kept):
                try:
                    phone_video.make(phone, d / "never.mp4")
                except (RuntimeError, PermissionError) as e:
                    assert type(e) is kind and words in str(e), e
                else:
                    raise AssertionError("it began beside the part that stayed")
