"""Projects (engine/project.py, `--project`): making one, what is wrong with a recording,
that one project's commands touch nothing of another, stopping a render, and that the commands
without a project are what they were. Its clips are made here; it needs ffmpeg.
"""

import atexit
import hashlib
import http.server
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import unicodedata
from contextlib import contextmanager, suppress
from functools import partial
from pathlib import Path
from unittest.mock import patch

import pytest

from engine import __main__, ffmpeg, project
from engine import download_models as fetch
from engine.__main__ import fill_in, parser
from engine.analysis import transcribe, visual
from engine.video import render
from shared import (
    CaptionWord,
    Color,
    Cover,
    Crop,
    Cut,
    CutScene,
    Faces,
    Icon,
    Overlays,
    PlannedShot,
    Project,
    Shots,
    Sound,
    SoundEffects,
    Transcript,
    os_differences,
    save,
    speech_model,
)

REEL = [sys.executable, "-m", "engine"]
CLIPS = Path(tempfile.mkdtemp())  # made once
atexit.register(shutil.rmtree, CLIPS, True)


@contextmanager
def scratch():
    """A scratch folder with projects in it and the desk where Claude works, and away from any
    output/.
    """
    # there a program that has just ended can still hold its folder
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=os_differences.WINDOWS) as d:
        # Windows names it in short (RUNNER~1), and macOS by a link
        d, cwd = Path(d).resolve(), Path.cwd()
        os.chdir(d)
        try:
            with patch.dict(
                os.environ, REEL_PROJECTS_DIR=str(d / "projects"), REEL_DESK=str(d / "desk")
            ):
                yield d
        finally:
            os.chdir(cwd)


def clip(to: Path, seconds: float = 2, picture: bool = True, sound: bool = True) -> Path:
    """A clip of a test picture and a tone."""
    made = CLIPS / f"{seconds}-{picture}-{sound}.mov"
    if not made.exists():
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                *(["-f", "lavfi", "-i", "testsrc=s=270x480:r=25"] if picture else []),
                *(["-f", "lavfi", "-i", "sine=r=48000"] if sound else []),
                "-t",
                str(seconds),
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "ultrafast",
                str(made),
            ],
            check=True,
        )
    shutil.copy(made, to)
    return to


def reel(*args, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run([*REEL, *map(str, args)], input=stdin, capture_output=True, text=True)


def new(*args) -> dict:
    r = reel("new", *args)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def files(folder: Path) -> dict[str, bytes]:
    return {
        str(f.relative_to(folder)): f.read_bytes()
        for f in sorted(folder.rglob("*"))
        if f.is_file()
    }


def edit(folder: Path, scenes: int = 1) -> None:
    """A small edit of the project's recording, made by hand: the whole clip, as many times as
    there are scenes.
    """
    src = ffmpeg.probe(Path(Project.load(folder).recording.path))
    save(
        folder / "edit/cut.json",
        Cut(
            source=src,
            output=(720, 1280),
            analysed_at="",
            saved_at="",
            scenes=[
                CutScene(
                    scene=f"G{i}",
                    take="T1",
                    start=0,
                    end=src.duration_s,
                    by="auto",
                    speed=1,
                    shots=[
                        PlannedShot(
                            start=0,
                            end=src.duration_s,
                            cut="start",
                            level="medium",
                            crop=Crop(zoom=1, x=0.5, y=0.5),
                        )
                    ],
                )
                for i in range(scenes)
            ],
        ),
    )
    for name, part in (
        ("color", Color()),
        ("sound", Sound()),
        ("shots", Shots()),
        ("overlays", Overlays()),
        ("sfx", SoundEffects()),
        ("faces", Faces(faces=[])),
    ):
        save(folder / f"edit/{name}.json", part)


def steps(log: str) -> list[str]:
    return re.findall(r"^\d\d:\d\d:\d\d INFO +[\w.]+: step (.+)$", log, re.M)


def test_slug() -> None:
    def slug(name: str, *taken: str) -> str:
        return project.slug_for(name, lambda s: s in taken)

    for name, want in {
        "First bread": "first-bread",
        "IMG_0042 (1)": "img-0042-1",
        "--": "reel",
        "": "reel",
        "日本": "reel",
        'Ünïted "x"': "united-x",
        unicodedata.normalize("NFD", 'Ünïted "x"'): "united-x",
        "a" * 49 + " b": "a" * 49,
    }.items():
        assert slug(name) == want, (name, slug(name))
    assert slug("clip", "clip") == "clip-2" and slug("clip", "clip", "clip-2") == "clip-3"


def test_new() -> None:
    with scratch() as d:
        video = clip(d / "clip.mov")
        (d / "said.srt").write_text(
            "1\n"
            "00:00:01,000 --> 00:00:02,000\n"
            "<i>One two</i>\n"
            "\n"
            "2\n"
            "00:00:02,000 --> 00:00:03,000\n"
            "three.\n"
        )
        a = new("--video", video)
        b = new("--video", video, "--script", d / "said.srt", "--name", " My reel ")
        assert (
            a == {"slug": "clip", "folder": str(d / "projects/clip")} and b["slug"] == "clip-2"
        ), (a, b)
        p, q = Project.load(Path(a["folder"])), Project.load(Path(b["folder"]))
        assert (p.slug, p.name, p.script, p.recording.path) == (
            "clip",
            "clip",
            None,
            str(video),
        ), p
        assert (
            p.recording.width,
            p.recording.height,
            p.recording.fps,
            p.recording.size_bytes,
        ) == (270, 480, 25, video.stat().st_size) and p.problem() is None, p
        assert (q.slug, q.name, q.script) == ("clip-2", "My reel", "script.md"), q
        assert set(files(Path(a["folder"]))) == {"project.json", "thumb.jpg"}
        assert (Path(b["folder"]) / "script.md").read_text() == "One two three.\n"
        assert (p.language, p.language_sure) == ("en", False), "nobody said another one"
        assert project.cv2.imread(str(Path(a["folder"]) / "thumb.jpg")).shape == (640, 360, 3)
        odd = clip(d / "Ünïted 'x'.mov")
        made = new("--video", odd)
        assert made["slug"] == "united-x" and Project.load(
            Path(made["folder"])
        ).recording.path == str(odd.resolve()), made
        assert project.find("clip") == project.find("projects/clip") == d / "projects/clip"
        for wrong in ("clip-9", "../clip", "projects"):
            try:
                project.find(wrong)
            except ValueError as e:
                assert str(d / wrong) in str(e) and str(d / "projects" / wrong) in str(e), e
            else:
                raise AssertionError(wrong)
        # at once
        jobs = [
            subprocess.Popen([*REEL, "new", "--video", str(video)], stdout=subprocess.PIPE)
            for _ in range(4)
        ]
        slugs = {json.loads(j.communicate()[0])["slug"] for j in jobs}
        assert slugs == {"clip-3", "clip-4", "clip-5", "clip-6"}, slugs
        assert all(Project.load(d / "projects" / s).slug == s for s in slugs)
        assert (
            Project.load(
                Path(new("--video", video, "--name", "ciao", "--language", "it")["folder"])
            ).language
            == "it"
        )
        assert reel("new", "--video", video, "--language", "tlh").returncode == 2, (
            "there is no speech model for it"
        )
        (d / "ru.md").write_text("Привет, это я.", encoding="utf-8")
        assert "slug" in new("--video", video, "--script", d / "ru.md"), (
            "English was left chosen: the analysis asks, and a script is no reason to refuse"
        )
        assert not list((d / "projects").glob(".*")), "a temporary folder stayed"


def test_check() -> None:
    with scratch() as d:
        good, text = clip(d / "good.mov"), d / "notes.mov"
        text.write_text("Only words.\n" * 50)
        (d / "empty.md").write_text("# A title\n\n[A direction]\n")
        (d / "said.pdf").write_text("One two three.\n")
        (d / "said.md").write_text("One two three.\n")
        cases = [
            ((good,), []),
            ((good, d / "said.md"), []),
            ((text,), ["not_video"]),
            ((d / "none.mov",), ["no_file"]),
            ((clip(d / "mute.mov", sound=False),), ["no_sound"]),
            ((clip(d / "voice.mov", picture=False),), ["no_picture"]),
            ((good, d / "empty.md"), ["bad_script"]),
            ((good, d / "said.pdf"), ["script_type"]),
            ((good, d / "none.md"), ["no_file"]),
            ((text, d / "empty.md"), ["not_video", "bad_script"]),
        ]
        for given, want in cases:
            args = ["--video", given[0], *(["--script", given[1]] if len(given) > 1 else [])]
            got = new(*args, "--check")
            assert [p["code"] for p in got["problems"]] == want and got["ok"] == (not want), (
                given,
                got,
            )
            if want:
                assert new(*args) == {"ok": False, "problems": got["problems"]}
        assert not (d / "projects").exists(), "a check wrote something"
        assert (
            new("--video", text, "--check")["problems"][0]["text"]
            == "notes.mov is not a video that can be opened here. A MOV or MP4 file works best."
        )
        got = new("--video", good, "--check")
        assert (
            got["path"],
            got["name"],
            got["width"],
            got["height"],
            got["fps"],
            got["duration_s"],
            got["size_bytes"],
        ) == (str(good), "good.mov", 270, 480, 25, 2, good.stat().st_size), got
        fixture = Path(__file__).parents[2] / "tests/server/fixtures/api/recording-check.json"
        assert list(got) == list(json.loads(fixture.read_text())), (
            "another shape than the contract's example"
        )
        was, project.NEEDED = project.NEEDED, 10**18
        try:
            got = project.check_recording(good)
        finally:
            project.NEEDED = was
        assert [p["code"] for p in got["problems"]] == ["no_room"] and got["duration_s"] == 2, got


def test_apart() -> None:
    """One project's commands touch nothing of another, nor the recordings, nor an output/ beside
    them.
    """
    with scratch() as d:
        one, two = clip(d / "one.mov"), clip(d / "two.mov")
        a, b = (Path(new("--video", v)["folder"]) for v in (one, two))
        edit(a)
        edit(b)
        save(
            a / "edit/overlays.json",
            Overlays(overlays=[Icon(type="icon", asset="overlays/pop.svg", at=0.5, dur=1)]),
        )
        before = files(b), one.read_bytes(), two.read_bytes()
        (d / "sfx").mkdir()
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.3", str(d / "sfx/pop.wav")],
            check=True,
        )
        # captions are not checked
        os.environ |= {"REEL_MODELS_DIR": str(d / "none"), "REEL_LIBRARY_DIR": str(d)}
        try:
            r = reel("sfx", "--project", "one")
            assert r.returncode == 0 and steps(r.stderr) == ["sfx 1/1"], r.stderr
            assert [
                e.asset
                for e in SoundEffects.model_validate_json(
                    (a / "edit/sfx.json").read_text()
                ).effects
            ] == ["sfx/pop.wav"]
            assert (a / "analysis/sounds.json").exists()
            save(a / "edit/overlays.json", Overlays())
            save(a / "edit/sfx.json", SoundEffects())
            for size, name, wide in (([], "reel", 720), (["--1080"], "reel-1080", 1080)):
                r = reel("render", "--project", a, *size)
                assert r.returncode == 0 and steps(r.stderr) == [
                    "draw 1/3",
                    "sound 2/3",
                    "captions 3/3",
                ], r.stderr
                assert "drawn 50 of 50 frames" in r.stderr
                made = ffmpeg.streams(a / f"exports/{name}.mp4")["video"]
                assert (made["width"], made["height"]) == (wide, wide * 16 // 9), made
            r = reel("analyze", "--project", "one", "--until", "audio")
            assert r.returncode == 0 and steps(r.stderr) == ["probe 1/7", "audio 2/7"], r.stderr
        finally:
            del os.environ["REEL_MODELS_DIR"], os.environ["REEL_LIBRARY_DIR"]
        assert {f.name for f in (a / "exports").iterdir()} == {
            "reel.mp4",
            "reel.srt",
            "reel-1080.mp4",
            "reel-1080.srt",
        }
        assert before == (files(b), one.read_bytes(), two.read_bytes())
        assert {f.name for f in d.iterdir()} == {"one.mov", "two.mov", "projects", "sfx"}, (
            "something was written elsewhere"
        )


def test_export() -> None:
    """What is wrong beside the video costs nobody the video: its cover, and the check of its
    captions.
    """
    with scratch() as d:
        p = Path(new("--video", clip(d / "clip.mov"))["folder"])
        model = d / "models" / speech_model("en")
        edit(p)
        for folder in (p / "cover", model):
            folder.mkdir(parents=True)
        for f in fetch.MODEL_FILES:
            (model / f).touch()  # the speech model is there, but damaged
        os.environ["REEL_MODELS_DIR"] = str(d / "models")
        try:
            for cutout, beside in ((True, []), (False, ["reel-1080.jpg"])):
                # nobody is in a test picture who could be cut out
                save(p / "cover/cover.json", Cover(at=1, cutout=cutout))
                r = reel("render", "--project", p, "--1080")
                assert r.returncode == 0 and "captions not checked" in r.stderr, r.stderr
                assert (
                    "made without its cover" in r.stderr
                ) == cutout and "Traceback" not in r.stderr, r.stderr
                assert sorted(f.name for f in (p / "exports").iterdir()) == [
                    *beside,
                    "reel-1080.mp4",
                    "reel-1080.srt",
                ]
            cut = Cut.model_validate_json((p / "edit/cut.json").read_text())
            cut.scenes[0].words = [CaptionWord(text="hi", start=0.5, end=1)]
            save(p / "edit/cut.json", cut)
            (p / "exports/reel-1080.mp4").unlink()
            # not one word is heard in the reel
            with patch.multiple(
                transcribe,
                load_recognizer=lambda _: None,
                transcribe=lambda *_, **__: Transcript(model="", chunks=[], words=[]),
            ):
                assert (
                    __main__.main(["render", "--project", str(p), "--1080"]) == 0
                    and (p / "exports/reel-1080.mp4").exists()
                )
        finally:
            del os.environ["REEL_MODELS_DIR"]


def test_moved() -> None:
    """A recording that is not there, or another one: said in words, and no ffmpeg starts."""
    with scratch() as d:
        video = clip(d / "clip.mov")
        folder = Path(new("--video", video)["folder"])
        edit(folder)
        (d / "bin").mkdir()
        for tool in ("ffmpeg", "ffprobe"):
            (d / "bin" / tool).write_text(f"#!/bin/sh\ntouch '{d}/started'\n")
            (d / "bin" / tool).chmod(0o755)
        path = os.environ["PATH"]
        os.environ["PATH"] = f"{d}/bin{os.pathsep}{path}"
        try:
            for code, change in (
                ("recording_moved", lambda: video.rename(d / "away.mov")),
                ("recording_changed", lambda: video.write_bytes(b"another")),
            ):
                change()
                was = Project.load(folder).problem()
                assert was and was[0] == code, was
                for cmd in ("render", "analyze"):
                    r = reel(cmd, "--project", "clip")
                    assert r.returncode == 1 and r.stderr.strip().endswith(
                        f"ERROR   reel: {was[1]}"
                    ), r.stderr
        finally:
            os.environ["PATH"] = path
        assert not (d / "started").exists() and not (folder / "exports").exists()


def test_put_back() -> None:
    """A copy of the recording put back has another time, and one that moved can have a link in its
    old place: a project keeps its edit. Without one, a new edit starts, as ever.
    """
    with scratch() as d:
        folder = Path(new("--video", clip(d / "clip.mov"))["folder"])
        edit(folder)
        shutil.copytree(folder / "edit", d / "edit")
        os.utime(d / "clip.mov", (1, 1))
        (d / "disk").mkdir()
        # Windows lets not everyone make a link: then the clip stays where it is
        with suppress(OSError):
            (d / "link").symlink_to(d / "disk/clip.mov")
            (d / "clip.mov").rename(d / "disk/clip.mov")
            (d / "link").rename(d / "clip.mov")
        os.environ["REEL_LIBRARY_DIR"] = str(d / "none")
        try:
            assert reel("analyze", "--project", "clip", "--until", "probe").returncode == 0
        finally:
            del os.environ["REEL_LIBRARY_DIR"]
        assert [f.name for f in folder.glob("edit*")] == ["edit"] and (
            folder / "edit/cut.json"
        ).exists()
        r = reel(
            "analyze",
            "--video",
            d / "clip.mov",
            "--no-script",
            "--analysis",
            d / "a",
            "--edit",
            d / "edit",
            "--until",
            "probe",
        )
        assert (
            r.returncode == 0
            and len(list(d.glob("edit.*"))) == 1
            and not (d / "edit/cut.json").exists()
        ), r.stderr


def test_stop() -> None:
    """SIGTERM in the middle of a render, to the whole group as the page's Stop does and to the
    command alone: exit code 143, and neither a temporary folder nor an ffmpeg stays.
    """
    if os_differences.WINDOWS:
        # what the program leaves goes at the next render (test_os_differences.py)
        pytest.skip("Windows ends a program without asking it")
    with scratch() as d:
        folder = Path(new("--video", clip(d / "clip.mov"))["folder"])
        edit(folder, scenes=30)
        for kill in (os.killpg, os.kill):
            job = subprocess.Popen(
                [*REEL, "render", "--project", str(folder), "--4k"],
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            assert any("drawn" in line for line in job.stderr), "it ended before it drew anything"
            left = [f.name for f in (folder / "exports").iterdir()]
            assert (
                len(left) == 1
                and subprocess.run(
                    ["pgrep", "-g", str(job.pid), "ffmpeg"], capture_output=True
                ).stdout
            ), left
            kill(job.pid, signal.SIGTERM)
            rest = job.communicate(timeout=10)[1]
            assert job.returncode == 143 and "Traceback" not in rest, (job.returncode, rest)
            assert not list((folder / "exports").iterdir()), "a file stayed"
            assert not subprocess.run(["pgrep", "-g", str(job.pid)], capture_output=True).stdout, (
                "a process stayed"
            )


def test_ended() -> None:
    """An ffmpeg that ends before its time.

    What it said is the reason, an ERROR. Without a word, or by a signal, something outside ended
    it: no ERROR, so the page says that the work was cut off (C6). Its status is there in any case:
    228 is a full disk.
    """
    for code, words, line in (
        (
            1,
            b"no\nsuch filter",
            (logging.ERROR, "ffmpeg ended with exit status 1. no such filter"),
        ),
        (1, b"", (logging.INFO, "ffmpeg ended with exit status 1. ")),
        (228, None, (logging.INFO, "ffmpeg ended with exit status 228. ")),
        (
            -9,
            "ffmpeg version 8",
            (logging.INFO, "ffmpeg ended with exit status -9. ffmpeg version 8"),
        ),
    ):
        with (
            patch.object(
                __main__,
                "fill_in",
                side_effect=subprocess.CalledProcessError(code, ["ffmpeg", "-v"], stderr=words),
            ),
            patch.object(logging.getLogger("reel"), "log") as log,
        ):
            assert __main__.main(["sfx"]) == 1
        level, text, *rest = log.call_args.args
        assert (level, text % tuple(rest)) == line, (level, text, rest)
    with scratch() as d:
        folder = Path(new("--video", clip(d / "clip.mov"))["folder"])
        edit(folder)
        cut = folder / "edit/cut.json"
        # the encoder takes no odd width: it ends at the first pictures
        cut.write_text(cut.read_text().replace("720", "721"))
        r = reel("render", "--project", folder)
        assert r.returncode == 1 and re.fullmatch(
            r"[\d:]+ INFO +reel: ffmpeg ended with exit status \d+\. ", r.stderr.splitlines()[-1]
        ), r.stderr[-900:]
        assert not list((folder / "exports").iterdir()), "a file stayed"
        # and the decoder: else the reel would hold its last picture to the next cut
        with suppress(subprocess.CalledProcessError):
            raise AssertionError(
                "nobody said that it failed: "
                f"{list(render.read_frames(str(d / 'not-there.mov'), 0, 5, 64, 64))}"
            )


def test_without_project() -> None:
    """What each command works on when no option says, as before there were projects; and what an
    option wins over.
    """

    def given(*argv: str) -> dict:
        args = parser().parse_args(argv)
        fill_in(args)
        return vars(args) | {k: getattr(args.reel, k) for k in ("analysis", "edit", "sounds")}

    out, truth = Path("output"), ("--truth", "t.json")
    for argv, want in {
        ("analyze",): dict(
            input_dir=Path("input"),
            video=None,
            script=None,
            analysis=out / "analysis",
            edit=out / "edit",
            config=None,
            until="report",
            force=frozenset(),
            library=Path("library/sfx"),
            sounds=out / "sounds.json",
        ),
        ("analyze", "in", "--edit", "e"): dict(
            input_dir=Path("in"), edit=Path("e"), analysis=out / "analysis"
        ),
        ("evaluate", *truth): dict(truth=Path("t.json"), analysis=out / "analysis", tolerance=0.5),
        ("sfx",): dict(edit=out / "edit", library=Path("library/sfx"), sounds=out / "sounds.json"),
        ("render",): dict(edit=out / "edit", out=out / "reel.mp4", short=None),
        ("render", "--4k"): dict(edit=out / "edit", out=out / "reel-4k.mp4", short=2160),
        ("render", "--1080"): dict(edit=out / "edit", out=out / "reel-1080.mp4", short=1080),
        ("render", "--edit", "e", "--out", "o.mp4"): dict(edit=Path("e"), out=Path("o.mp4")),
    }.items():
        got = given(*argv)
        assert {k: got[k] for k in want} == want and got["project"] is None, (argv, got)
    with scratch() as d:
        (d / "s.md").write_text("One two three.")
        p = Path(new("--video", clip(d / "clip.mov"), "--script", d / "s.md")["folder"])
        got = given("analyze", "--project", "clip")
        assert (
            got["video"],
            got["script"],
            got["no_script"],
            got["analysis"],
            got["edit"],
            got["sounds"],
        ) == (
            d / "clip.mov",
            p / "script.md",
            False,
            p / "analysis",
            p / "edit",
            p / "analysis/sounds.json",
        ), got
        assert given("analyze", "--project", "clip", "--no-script")["script"] is None
        got = given("render", "--project", str(p), "--4k", "--edit", "mine")
        assert (got["edit"], got["out"]) == (Path("mine"), p / "exports/reel-4k.mp4"), got
        assert given("evaluate", *truth, "--project", "clip")["analysis"] == p / "analysis"


def test_download() -> None:
    """The models from a server here: whole or not there, with their steps and counts, and again
    when they are damaged.
    """
    said: list[str] = []
    seen = logging.Handler()
    seen.emit = lambda r: said.append(r.getMessage())
    with scratch() as d:
        (d / "web/m").mkdir(parents=True)
        for f in fetch.MODEL_FILES:
            (d / "web/m" / f).write_bytes(
                os.urandom(21_000_000 if f == "encoder.int8.onnx" else 700_000)
            )
        (d / "web/small").write_bytes(b"0" * 200_000)
        # in the middle of these, another program fetches them all too, and is quicker
        also: set[str] = set()

        class Quiet(http.server.SimpleHTTPRequestHandler):
            log_message = lambda *_: None

            def copyfile(self, source, outputfile) -> None:
                if self.path in also:
                    also.remove(self.path)
                    outputfile.write(source.read(1000))
                    fetch.download_models(models, "m")
                super().copyfile(source, outputfile)

        web = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Quiet, directory=str(d / "web"))
        )
        threading.Thread(target=web.serve_forever, daemon=True).start()
        at = f"http://127.0.0.1:{web.server_port}"
        was = (fetch.MODEL_URLS, fetch.MODEL_FILES, fetch.SMALL)
        good = hashlib.sha256(b"0" * 200_000).hexdigest()
        fetch.MODEL_URLS, visual.YUNET_SUM = {"m": f"{at}/m/", "gone": f"{at}/gone/"}, good
        fetch.MODEL_FILES = {
            f: (hashlib.sha256((d / "web/m" / f).read_bytes()).hexdigest(), "")
            for f in fetch.MODEL_FILES
        }
        fetch.SMALL = [(name, file, f"{at}/small", good) for name, file, _, _ in fetch.SMALL]
        small, n = [file for _, file, _, _ in fetch.SMALL], 1 + len(fetch.SMALL)
        # the steps are told by download_models.py, the counts by progress.py
        log = logging.getLogger("engine")
        log.addHandler(seen)
        log.setLevel(logging.INFO)

        def refused(looks) -> bool:
            """Whether it stops for want of a model.

            The page knows that by these words, and fetches it.
            """
            try:
                looks()
            except FileNotFoundError as e:
                return str(e).startswith(fetch.NO_MODELS)
            except AttributeError:  # it has its model, and goes on to the recording: None here
                return False

        try:
            models = d / "models"
            (models / "m").mkdir(parents=True)
            # what a stopped run of the old way left
            (models / "m/tokens.txt").write_text("half of one")
            assert not fetch.models_present(models)
            hears = lambda: transcribe.load_recognizer(models / "m")
            sees = lambda: visual.analyse(None, None, models, None)
            assert refused(hears) and refused(sees), "a model that is not there, and it went on"
            fetch.download_models(models, "m")
            assert fetch.models_present(models) and files(models / "m") == files(d / "web/m")
            assert {f.name for f in models.iterdir()} == {"m", *small}, (
                "a part of a download stayed"
            )
            told = [m for m in said if m.startswith(("step", "downloaded"))]
            assert [told[0], *told[1 - n :]] == [
                f"step speech 1/{n}",
                *(f"step {name} {i}/{n}" for i, (name, *_) in enumerate(fetch.SMALL, 2)),
            ], said
            # a line each second: more on a slow computer
            counts = [
                int(re.fullmatch(r"downloaded (\d+) of 21 MB", m)[1]) for m in told[1 : 1 - n]
            ]
            assert counts == sorted(counts) and counts[-1:] == [21], said
            for file, needs in (
                ("m/encoder.int8.onnx", hears),
                ("m/tokens.txt", hears),
                (small[0], sees),
                *((f, None) for f in small[1:]),
            ):
                # as a power cut can leave it: as long as it was, but empty
                damaged = models / file
                damaged.write_bytes(bytes(damaged.stat().st_size))
                assert not needs or refused(needs), file
                assert fetch.models_present(models) == file.startswith("m/"), (
                    "a quick look sees only the small ones: the big one is the language's"
                )
                said.clear()
                fetch.download_models(models, "m")
                assert [m for m in said if m.startswith("downloading")] == [
                    f"downloading {at}/{file if needs is hears else 'small'}"
                ], said
                assert (
                    fetch.models_present(models)
                    and not fetch.missing(models / "m")
                    and not refused(sees)
                ), file
            (d / "own/n").mkdir(parents=True)
            for f in fetch.MODEL_FILES:
                (d / "own/n" / f).touch()
            assert not fetch.missing(d / "own/n"), (
                "somebody's own model, whose checksums we do not know, only has to be there"
            )
            # where Windows is only played, an open file can be deleted, and so the other's folder
            if not os_differences.WINDOWS or sys.platform == "win32":
                shutil.rmtree(models)
                also |= {"/m/encoder.int8.onnx", "/small"}
                fetch.download_models(models, "m")
                assert (
                    not also
                    and files(models / "m") == files(d / "web/m")
                    and {f.name for f in models.iterdir()} == {"m", *small}
                )
            (models / small[0]).unlink()
            fetch.SMALL = [(*fetch.SMALL[0][:3], "another checksum"), *fetch.SMALL[1:]]
            for model, why in (
                ("gone", "could not be fetched"),
                ("m", "is not the file it has to be"),
            ):
                try:
                    fetch.download_models(models, model)
                except RuntimeError as e:
                    assert why in str(e), e
                else:
                    raise AssertionError(f"{why}, and it said nothing")
                assert {f.name for f in models.iterdir()} == {"m", *small[1:]}
        finally:
            (fetch.MODEL_URLS, fetch.MODEL_FILES, fetch.SMALL) = was
            visual.YUNET_SUM = fetch.YUNET_SUM
            log.removeHandler(seen)
            log.setLevel(logging.NOTSET)
            web.shutdown()
