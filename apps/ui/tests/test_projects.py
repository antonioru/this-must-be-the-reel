"""Checks of the reels: a recording that the page sends, a new reel (with a stand-in for `reel
new`), how each stage stands, the script, and a reel's edit on scratch folders.
"""

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote

from reel_ir import Project, speech_model
from reel_ui import projects
from reel_ui.base import TEXT, RequestError
from reel_ui.projects import place, single
from test_jobs import make, runs, stand_in
from test_server import check_edit, like, refused, running, scratch

# the app leaves 2 GB free beside a recording: its tests must run on a computer that has less
projects.ROOM = 0

# `reel new`: a video whose bytes are a code of C4 has that problem; a script whose text is one,
# too
NEW = """
import json, os, sys
from pathlib import Path
from reel_ir import Project, Recording, projects_dir
here, args = os.environ["STAND_DIR"], sys.argv[2:]
with open(here + "/runs", "a") as f: f.write(json.dumps(sys.argv[1:]) + "\\n")
video = Path(args[args.index("--video") + 1])
said = [video.read_text()] + ([Path(args[args.index("--script") + 1]).read_text()] if "--script" in args else [])
if "crash" in said: print("12:00:00 ERROR   reel: it broke", file=sys.stderr); sys.exit(1)
problems = [{"code": c, "text": f"{c} of {args[-1]}"} for c in said if c.isidentifier() and "_" in c]
if "--check" in args:
    print(json.dumps(dict(ok=not problems, path=str(video), name=video.name, problems=problems, duration_s=9.5, width=1080, height=1920,
                          fps=25.0, size_bytes=4, models=True, free_bytes=1, needed_bytes=1)))
elif problems: print(json.dumps({"ok": False, "problems": problems}))
else:
    folder = projects_dir() / "a-reel"; folder.mkdir(parents=True)
    if len(said) > 1: (folder / "script.md").write_text(said[1])
    Project(slug="a-reel", name="A reel", made_at="2026-01-01T00:00:00+00:00", script="script.md" if len(said) > 1 else None,
            recording=Recording(path=str(video), size_bytes=video.stat().st_size, mtime=0, duration_s=9.5, width=1080, height=1920,
                                fps=25)).save(folder)
    print(json.dumps({"slug": "a-reel", "folder": str(folder)}))
"""  # noqa: E501


def test_texts() -> None:
    """The sentences are ux.md's, word for word."""
    ux = (Path(__file__).parents[3] / "docs" / "ux.md").read_text()
    theirs = dict(re.findall(r"^\| `(\w+)` \| (.*?) \|$", ux, re.M))
    assert TEXT.items() <= theirs.items(), {k: v for k, v in TEXT.items() if theirs.get(k) != v}


def test_upload() -> None:
    """A recording goes into input/, in a folder of its own and under a name without surprises; one
    that is no good leaves nothing.
    """
    with stand_in() as d, running(None) as call:
        (d / "stand.py").write_text(NEW)
        top, was = d / "input", projects.ROOM

        def send(name: str, data: bytes = b"fine", **headers: str) -> tuple[int, bytes]:
            return call(f"/api/uploads?name={quote(name)}", "POST", data, **headers)

        # the second time beside the first, never over it
        for n, folder in enumerate(("My-clip-e", "My-clip-e-2"), 1):
            got = like("recording-check", send("../My $(clip) é.MOV"))
            kept = top / folder / "My-clip-e.mov"
            assert got["ok"] and got["path"] == str(kept) and kept.read_text() == "fine", got
            assert runs(d)[-1] == ["new", "--video", str(kept), "--check"] and len(runs(d)) == n
        before = sorted(top.rglob("*"))
        for code in ("not_video", "no_picture", "no_sound", "no_ffmpeg", "no_room"):
            got = like("recording-check-bad", send("a.mov", code.encode()))
            assert not got["ok"] and [p["code"] for p in got["problems"]] == [code]
        assert refused(send("a.mov", b"crash"), 500, "invalid") == "it broke"
        n = len(runs(d))
        for name in ("notes.txt", "", "..", "a.mov/", "a.mov\0.txt"):
            refused(send(name), 400, "not_video")
        refused(send("a.mov", b""), 400, "invalid")
        refused(send("a.mov", Origin="http://evil.example"), 403, "invalid")

        def half():  # the page is closed halfway. If the app ends there, nobody clears up
            yield b"123"
            assert all(f.name.startswith(".making-") for f in {*top.iterdir()} - {*before}), (
                "it would stay, and the next one would be a-2"
            )

        # `making` takes away what an app that ended has left: before that, its room is not free
        def usage(_):
            return SimpleNamespace(free=10**9 if [*top.glob(".making-*")] else 0)

        try:
            projects.ROOM = 10**18
            assert "Not enough room" in refused(send("a.mov"), 400, "no_room")
            projects.ROOM = 0
            with mock.patch.object(shutil, "disk_usage", usage):
                projects.upload("a.mov", 10, half())
            raise AssertionError("half a video was kept")
        except RequestError as e:
            assert "whole" in str(e), e
        finally:
            projects.ROOM = was
        assert sorted(top.rglob("*")) == before and len(runs(d)) == n


def test_new() -> None:
    with stand_in() as d, running(None) as call:
        (d / "stand.py").write_text(NEW)
        video = Path(
            like("recording-check", call("/api/uploads?name=clip.mov", "POST", b"fine"))["path"]
        )
        for code in ("not_video", "no_picture", "no_sound", "no_ffmpeg", "no_room"):
            video.write_text(code)
            refused(call("/api/projects", "POST", {"video": str(video)}), 400, code)
        n = len(runs(d))
        (d / "notes.txt").write_text("x")
        (d / "dir.mov").mkdir()
        for path, code in (
            (d / "none.mov", "no_file"),
            ("video.mov", "no_file"),
            ("--help", "no_file"),
            ("", "no_file"),
            (d / "dir.mov", "no_file"),
            ("a\0.mov", "no_file"),
            (d / "notes.txt", "not_video"),
        ):
            refused(call("/api/projects", "POST", {"video": str(path)}), 400, code)
        video.write_text("fine")
        new = {
            "video": str(video),
            "name": " --name  of\nmine ",
            "script": {"name": "../../My words.TXT", "text": "Hello there."},
        }
        for bad in (
            new | {"more": 1},
            new | {"name": "x" * 81},
            new | {"video": 1},
            new | {"script": {"text": "x"}},
            [],
            {},
        ):
            refused(call("/api/projects", "POST", bad), 400, "invalid")
        assert "x.docx is not a .md" in refused(
            call("/api/projects", "POST", new | {"script": {"name": "x.docx", "text": "x"}}),
            400,
            "script_type",
        )
        refused(call("/api/projects", "POST", new, Origin="http://evil.example"), 403, "invalid")
        assert len(runs(d)) == n  # none of these got as far as a command
        empty = {"name": "My words.txt", "text": "bad_script"}
        assert (
            refused(call("/api/projects", "POST", new | {"script": empty}), 400, "bad_script")
            == "There are no spoken words in My words.txt."
        )
        got = json.loads(call("/api/projects")[1])
        assert (got["projects"], got["running"]) == ([], None)
        card = like("project-new", call("/api/projects", "POST", new))
        assert (card["slug"], card["name"], card["duration_s"]) == (
            "a-reel",
            "--name of mine",
            9.5,
        ) and card["stages"]["analysis"]["state"] == "ready"
        cmd = runs(d)[-1]
        # no word of the user's
        assert (
            cmd[:5] == ["new", "--video", str(video), "--language", "en"]
            and Path(cmd[6]).name == "script.txt"
            and len(cmd) == 7
        ), cmd
        # beside its video, too
        assert (video.parent / "My-words.txt").read_text() == "Hello there."
        assert not Path(cmd[6]).exists() and like(
            "script", call("/api/projects/a-reel/script")
        ) == {"text": "Hello there.", "source": "given"}
        # it starts nothing
        assert json.loads(call("/api/projects/a-reel/jobs")[1])["running"] is None


def test_language() -> None:
    """Which ones this computer understands, and the one that the user says a video is in when the
    analysis asks.
    """
    with stand_in() as d, running(None) as call:
        os.environ["REEL_MODELS_DIR"] = str(d / "models")
        try:
            (d / "models" / speech_model("it")).mkdir(parents=True)
            assert not any(like("projects", call("/api/projects"))["languages"].values())
            (d / "models" / speech_model("it") / "encoder.int8.onnx").touch()
            here = like("projects", call("/api/projects"))["languages"]
            assert len(here) == 25 and [x for x in here if not here[x]] == ["en"], (
                "one download is for all but English"
            )
        finally:
            del os.environ["REEL_MODELS_DIR"]
        folder = make(d / "projects", "a-reel")

        def of(p: dict) -> tuple:
            return p["language"], p["language_sure"]

        assert of(like("project", call("/api/projects/a-reel"))) == ("en", False)
        for bad in ({"language": "xx"}, {}, {"language": "it", "more": 1}):
            refused(call("/api/projects/a-reel/language", "PUT", bad), 400, "invalid")
        assert (
            of(like("project", call("/api/projects/a-reel/language", "PUT", {"language": "it"})))
            == ("it", True)
            == of(Project.load(folder).model_dump())
        )


def test_stages() -> None:
    """Every row of C11."""
    with stand_in() as d, running(None) as call:
        folder = make(d / "projects", "a-reel")
        (folder / "edit" / "cut.json").unlink()

        def stage(name: str) -> tuple[str, str]:
            s = like("project", call("/api/projects/a-reel"))["stages"][name]
            return s["state"], s["note"]

        def job(kind: str, state: str, ended: str = "2026-01-01T10:00:00+00:00") -> None:
            (folder / "jobs").mkdir(exist_ok=True)
            (folder / "jobs" / f"{kind}.json").write_text(
                json.dumps({"kind": kind, "state": state, "started": ended, "ended": ended})
            )

        def edit(name: str, body: object, at: float = 1000) -> None:
            (folder / "edit" / name).write_text(
                json.dumps(body) if not isinstance(body, str) else body
            )
            os.utime(folder / "edit" / name, (at, at))

        def save(**kw: object) -> None:
            Project.load(folder).model_copy(update=kw).save(folder)

        assert stage("analysis") == ("ready", "Not analysed yet") and stage("scenes") == (
            "blocked",
            TEXT["not_analysed"],
        )
        assert stage("creative") == stage("export") == ("blocked", TEXT["scenes_first"])
        for state, note in (
            ("failed", "The analysis failed"),
            ("stopped", "The analysis was stopped"),
            ("interrupted", "The analysis was cut off"),
        ):
            job("analyze", state)
            assert stage("analysis") == ("attention", note)
        (d / "one").mkdir()
        analysis, _ = scratch(str(d / "one"))
        analysis.rename(folder / "analysis")
        scenes = folder / "analysis" / "scenes.json"
        # analysed since it failed
        assert stage("analysis") == ("done", "") and stage("scenes") == (
            "ready",
            "Choose the takes",
        )
        os.utime(scenes, (1000, 1000))
        assert stage("analysis")[0] == "attention"  # it failed since it was analysed
        job("analyze", "done")
        (folder / "analysis" / "script.generated.md").write_text("Hi.")
        assert stage("analysis") == ("attention", "Script not confirmed")
        save(script="script.md", scenes_saved_at="2026-01-01T00:00:00+00:00")
        assert stage("analysis") == stage("scenes") == ("done", "")
        assert stage("creative") == ("ready", "Not run yet") and stage("export") == (
            "ready",
            "Not exported yet",
        )
        job("creative", "failed")
        assert stage("creative") == ("attention", "The creative analysis failed")
        edit("overlays.json", {"overlays": [{"by": "auto"}, {"by": "user"}, {}]})
        edit("sfx.json", {"effects": [{"by": "auto"}]})
        assert stage("creative") == ("attention", "2 to review")
        job("creative", "done")
        edit("sfx.json", "{ not json")
        edit("overlays.json", {"overlays": [{}]})
        assert stage("creative") == ("done", "")
        edit("overlays.json", {"overlays": []})
        assert stage("creative")[0] == "ready"
        (folder / "creative").mkdir()
        (folder / "creative" / "report.json").write_text("{}")
        assert stage("creative") == ("done", "")
        (folder / "exports").mkdir()
        # the preview, and what is no export
        for name in ("reel.mp4", "reel-4k-draft.mp4", "reel-4k-20260101-120000.srt"):
            (folder / "exports" / name).write_bytes(b"x")
        assert stage("export")[0] == "ready"
        video = folder / "exports" / "reel-4k-20260101-120000.mp4"
        video.write_bytes(b"x")
        assert stage("export") == ("done", "")
        edit("color.json", {}, video.stat().st_mtime - 5)  # changed while it was being made
        assert stage("export") == ("attention", "Changed since the last export")
        edit("color.json", {})
        job("export", "failed")
        assert stage("export") == ("attention", "The export failed")
        job("export", "stopped")
        assert stage("export") == ("done", "")
        edit("cut.json", {})
        os.environ.update(STAND="long")
        for kind, name, note in (
            ("analyze", "analysis", "Analysing"),
            ("creative", "creative", "Claude is at work"),
            ("export", "export", "Exporting"),
        ):
            assert call(f"/api/projects/a-reel/jobs/{kind}", "POST")[0] == 202
            assert stage(name) == ("running", note)
            assert json.loads(call("/api/projects")[1])["running"]["kind"] == kind
            call(f"/api/projects/a-reel/jobs/{kind}", "DELETE")


def test_list() -> None:
    with stand_in() as d, running(None) as call:
        # nothing has to be there
        assert (
            json.loads(call("/api/projects")[1])["projects"] == []
            and not (d / "projects").exists()
        )
        make(d / "projects", "older")
        make(d / "projects", "newer")
        make(d / "projects", "moved")
        for t, slug in enumerate(("older", "moved", "newer"), 1000):
            for f in (d / "projects" / slug).rglob("*"):
                os.utime(f, (t, t))
        (d / "moved.mov").unlink()
        for name in ("Not a slug", ".jobs", "empty"):
            (d / "projects" / name).mkdir()
        (d / "projects" / "a-file").write_text("x")
        make(d / "projects", "broken")
        (d / "projects" / "broken" / "project.json").write_text("{")
        cards = like("projects", call("/api/projects"))["projects"]
        # the broken one does not hide the others
        assert [c["slug"] for c in cards] == ["newer", "moved", "older"], cards
        assert [c["problem"] and c["problem"]["code"] for c in cards] == [
            None,
            "recording_moved",
            None,
        ]
        assert cards[0]["changed_at"] == "1970-01-01T00:16:42+00:00"
        one = like("project", call("/api/projects/moved"))
        assert (one["single"], one["script"], one["summary"]) == (False, "none", None) and {
            k: one[k] for k in cards[1]
        } == cards[1]
        refused(call("/api/projects/moved/video"), 409, "recording_moved")
        refused(call("/api/projects/newer/thumb.jpg"), 404, "invalid")
        (d / "projects/newer/thumb.jpg").write_bytes(b"jpg")
        assert call("/api/projects/newer/thumb.jpg") == (200, b"jpg")
        # the ordinary copy of a phone's video, which the user has deleted
        copy = d / "projects/older/analysis/recording.mp4"
        copy.parent.mkdir()
        copy.with_suffix(".json").write_text("{}")
        copy.write_bytes(b"the copy")
        assert call("/api/projects/older/video") == (200, b"the copy"), (
            "not every browser plays the phone's own file"
        )
        copy.unlink()
        told = {
            like("project", call("/api/projects/older"))["problem"]["text"],
            refused(call("/api/projects/older/video"), 409, "recording_moved"),
            refused(call("/api/projects/older/jobs/render", "POST"), 409, "recording_moved"),
        }
        assert told == {TEXT["recording_moved"].format(path=copy)}, told
        projects.ready_for(place("older"), "analyze")  # this one makes the copy again
        for slug in (
            "..",
            "../older",
            "%2e%2e",
            "older%2f..",
            "older/..",
            "Not%20a%20slug",
            ".jobs",
            "empty",
            "a-file",
            "nobody",
            "a" * 61,
            "older%0a",
        ):
            for rest in (
                "",
                "/thumb.jpg",
                "/jobs",
                "/script",
                "/scenes",
                "/cut",
                "/color",
                "/sound",
                "/sound-level",
                "/video",
                "/creative",
                "/media/sfx/a.wav",
                "/exports",
                "/exports/reel.mp4",
            ):
                refused(call(f"/api/projects/{slug}{rest}"), 404, "invalid")


def test_script() -> None:
    with stand_in() as d, running(None) as call:
        folder = make(d / "projects", "a-reel")
        path = "/api/projects/a-reel/script"
        assert like("script", call(path)) == {"text": "", "source": "none"}
        (folder / "analysis").mkdir()
        (folder / "analysis" / "script.generated.md").write_text("<!-- Generated -->\n\nHello.")
        assert like("script", call(path)) == {
            "text": "<!-- Generated -->\n\nHello.",
            "source": "generated",
        }
        for text in ("", " \n", "<!-- Generated -->", "# Title\n\n[music] ... !"):
            assert (
                refused(call(path, "PUT", {"text": text}), 400, "bad_script")
                == "There are no spoken words in the script."
            )
        refused(call(path, "PUT", {"text": "x" * 1_000_000}), 413, "too_large")
        refused(call(path, "PUT", {"text": "Hi", "more": 1}), 400, "invalid")
        assert Project.load(folder).script is None and not (folder / "script.md").exists()
        assert like("script", call(path, "PUT", {"text": "Héllo."})) == {
            "text": "Héllo.",
            "source": "given",
        }
        assert (folder / "script.md").read_text() == "Héllo." and Project.load(
            folder
        ).script == "script.md"
        assert json.loads(call("/api/projects/a-reel")[1])["script"] == "given"


def test_edit() -> None:
    """What test_server checks on one edit, on a reel; and its cut opens Creative and Export."""
    with stand_in() as d, running(None) as call:
        folder = make(d / "projects", "a-reel")
        reel = "/api/projects/a-reel"
        (folder / "edit" / "cut.json").unlink()
        refused(call(f"{reel}/scenes"), 409, "not_analysed")
        refused(call(f"{reel}/sound"), 409, "not_analysed")
        refused(call(f"{reel}/cut", "PUT", {"picks": {}}), 409, "not_analysed")
        (d / "one").mkdir()
        analysis, _ = scratch(str(d / "one"))
        analysis.rename(folder / "analysis")
        (d / "a-reel.mov").write_bytes(bytes(range(256)) * 4)
        refused(call(f"{reel}/video"), 409, "recording_changed")
        p = Project.load(folder)
        p.model_copy(
            update={"recording": p.recording.model_copy(update={"size_bytes": 1024})}
        ).save(folder)
        # kept as the user goes
        like("cut", call(f"{reel}/cut", "PUT", {"picks": {"G01": "T01"}, "draft": True}))
        assert not Project.load(folder).scenes_saved_at
        (folder / "edit" / "cut.json").unlink()
        check_edit(call, reel, folder / "analysis", folder / "edit")
        one = like("project", call(reel))
        assert one["summary"] == {
            "scenes": 1,
            "takes": 1,
            "left_out": 0,
            "analysed_at": "2026-01-01T00:00:00+00:00",
        }
        assert one["stages"]["scenes"]["state"] == "done" and Project.load(folder).scenes_saved_at
        assert (d / "a-reel.mov").read_bytes() == bytes(range(256)) * 4
        # scenes of another version of the app: the reel opens as one without them, and the page
        # then analyses it again
        scenes = folder / "analysis" / "scenes.json"
        scenes.write_text(json.dumps(json.loads(scenes.read_text()) | {"no_such_field": 1}))
        assert like("project", call(reel))["summary"] is None


def test_single() -> None:
    with tempfile.TemporaryDirectory() as d, running(single(*scratch(d))) as call:
        one = like("project", call("/api/projects/edit"))
        assert one["single"] and one["name"] == "rec" and one["recording"]["fps"] == 25
        assert {k: v["state"] for k, v in one["stages"].items()} == {
            "analysis": "blocked",
            "scenes": "ready",
            "creative": "blocked",
            "export": "ready",
        }
        assert one["stages"]["creative"]["note"] == "Only for reels made in this page."
        assert [c["slug"] for c in like("projects", call("/api/projects"))["projects"]] == ["edit"]
        for method, path, body in (
            ("POST", "projects", {"video": "/x.mov"}),
            ("POST", "uploads?name=x.mov", {}),
            ("PUT", "projects/edit/script", {"text": "Hi"}),
            ("GET", "projects/edit/links", None),
            ("POST", "page", {}),
            ("POST", "claude/look", {}),
            ("POST", "projects/edit/cover/auto", {}),
        ):
            refused(call(f"/api/{path}", method, body), 409, "invalid")
        (Path(d) / "reel-4k.mp4").write_bytes(b"4k")
        assert json.loads(call("/api/projects/edit")[1])["stages"]["export"]["state"] == "done"
