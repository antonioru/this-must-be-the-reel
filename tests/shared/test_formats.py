"""Checks of shared's projects and creative files: where things are, a project and what is wrong
with its recording, an entry's key and its `by`, and the memes that other reels use (scratch
folders, no media, no app needed).
"""

import json
import os
import tempfile
import time
from pathlib import Path
from unittest import mock

import pytest

import shared
from shared import (
    Icon,
    Meme,
    Overlays,
    Project,
    Recording,
    Removed,
    SoundEffect,
    Text,
    entry_key,
    input_dir,
    library_dir,
    memes_used,
    os_differences,
    projects_dir,
    put,
    save,
    writing,
)


def project(slug: str, video: Path, **kw) -> Project:
    return Project(
        slug=slug,
        name=slug.title(),
        made_at="2026-01-01T00:00:00+00:00",
        recording=Recording(
            path=str(video), size_bytes=4, mtime=0, duration_s=10, width=1080, height=1920, fps=25
        ),
        **kw,
    )


def test_places() -> None:
    was = {
        k: os.environ.pop(k, None)
        for k in ("REEL_HOME", "REEL_PROJECTS_DIR", "REEL_LIBRARY_DIR", "REEL_INPUT_DIR")
    }
    try:
        root = Path(__file__).resolve().parents[2]
        assert (shared.ROOT, projects_dir(), library_dir(), input_dir()) == (
            root,
            root / "projects",
            root / "library",
            root / "input",
        )
        # as the plugin has it: nothing of the user's is in the repository
        home = Path("/x/Movies/Reels").absolute()
        os.environ.update(REEL_HOME=str(home))
        assert (projects_dir(), library_dir(), input_dir()) == (
            home / "projects",
            home / "library",
            home / "input",
        )
        os.environ.update(REEL_PROJECTS_DIR="/x/p", REEL_LIBRARY_DIR="here")  # one of its own wins
        assert (
            projects_dir() == Path("/x/p").absolute()
            and library_dir() == Path.cwd() / "here"
            and input_dir() == home / "input"
        )
    finally:
        for k, v in was.items():
            os.environ.pop(k, None) if v is None else os.environ.update({k: v})


def test_project() -> None:
    with tempfile.TemporaryDirectory() as d:
        video, folder = Path(d) / "Ünïted 'x'.mov", Path(d) / "a-reel"
        with pytest.raises(ValueError, match="project.json") as e:
            Project.load(folder)
        assert str(folder) in str(e.value)
        p = project("a-reel", video)
        p.save(folder)  # makes the folder
        assert Project.load(folder) == p and p.script is None and p.scenes_saved_at is None
        assert p.problem() == (
            "recording_moved",
            f"The recording is not where it was: {video}. Put it back there to go on.",
        )
        video.write_bytes(b"1234")  # another time than project.json's: a copy that was put back
        assert p.problem() is None
        video.write_bytes(b"12345")
        assert p.problem() == (
            "recording_changed",
            f"The recording at {video} is not the one this video was made from. Put the "
            "original back, or start again with this one.",
        )
        (folder / "project.json").write_text(json.dumps(p.model_dump() | {"more": 1}))
        with pytest.raises(ValueError, match="more") as e:
            Project.load(folder)
        assert str(folder) in str(e.value)
        for bad in ("../x", "A", "a--b", "-a", "a-", "", "a\n", "a" * 61):
            with pytest.raises(ValueError, match="slug"):
                project(bad, video)
        with pytest.raises(ValueError, match="script"):
            project("a", video, script="other.md")


def test_put() -> None:
    """A folder that the computer does not let go now goes some moments later: on Windows a virus
    scanner can have a new file in it open.
    """
    with tempfile.TemporaryDirectory() as d:
        new, home, waits, sleep = Path(d) / "new", Path(d) / "home", [], time.sleep
        new.mkdir()
        scanner = (new / "model").open("w")  # on Windows this holds the folder, ...
        os.chmod(d, 0o500)  # ... and elsewhere this

        def wait(seconds: float) -> None:
            waits.append(seconds)
            if len(waits) == 3:
                scanner.close()
                os.chmod(d, 0o700)

        time.sleep = wait
        try:
            put(new, home)
        finally:
            time.sleep = sleep
        assert len(waits) == 3 and (home / "model").exists() and not new.exists(), waits


def test_writing(tmp_path) -> None:
    """A file is whole, or as it was. What was written of it stays nowhere."""
    to = tmp_path / "cover.jpg"
    to.write_text("old")
    with pytest.raises(ValueError, match="stopped"), writing(to) as part:
        part.write_text("half")
        raise ValueError("stopped")
    assert [f.name for f in tmp_path.iterdir()] == ["cover.jpg"] and to.read_text() == "old"
    with writing(to) as part:
        assert part.suffix == ".jpg"  # ffmpeg goes by it
        part.write_text("new")
        assert to.read_text() == "old"
    assert [f.name for f in tmp_path.iterdir()] == ["cover.jpg"] and to.read_text() == "new"


def test_flush() -> None:
    """The content is on the disk before the name, for a computer that loses its power.

    No test can try that, but it can try the order. A file that we may not write moves too, and
    only Windows does not flush it.
    """
    did, flush, replace = [], os.fsync, os.replace

    def flushed(fd: int) -> None:
        flush(fd)  # on Windows this is an error when the file is not open for writing
        did.append(("flushed", os.fstat(fd).st_ino))

    def moved(part: Path, to: Path) -> None:
        did.append(("moved", part.stat().st_ino))
        replace(part, to)

    with (
        tempfile.TemporaryDirectory() as d,
        mock.patch("os.fsync", flushed),
        mock.patch("os.replace", moved),
    ):
        saved, locked, kept = (Path(d) / name for name in ("edit.json", "locked", "kept"))
        locked.write_text("mine")
        locked.chmod(0o400)
        save(saved, Overlays(overlays=[]))
        put(locked, kept)
        one, two = saved.stat().st_ino, kept.stat().st_ino
        assert did == [
            ("flushed", one),
            ("moved", one),
            *([] if os_differences.WINDOWS else [("flushed", two)]),
            ("moved", two),
        ], did


def test_by_and_key() -> None:
    old = {
        "schema_version": "3.0",
        "overlays": [
            {
                "type": "icon",
                "asset": "overlays/bell.svg",
                "words": "the bell",
                "until": "cut",
                "note": "a bell",
            },
            {"type": "text", "text": "7:00", "at": 3.5, "position": "tracking"},
            {
                "type": "meme",
                "asset": "overlays/cat.gif",
                "words": "late",
                "layout": "top-half",
                "exit_dur": 0,
            },
        ],
    }
    # a file from before `by`: loads as the user's, and saves with the same meaning
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "overlays.json"
        f.write_text(json.dumps(old))
        was = Overlays.model_validate_json(f.read_text())
        save(f, was)
        assert (
            Overlays.model_validate_json(f.read_text()) == was
            and [o.by for o in was.overlays] == ["user"] * 3
        )
        now = json.loads(f.read_text())["overlays"]
        assert all(new[k] == v for o, new in zip(old["overlays"], now) for k, v in o.items()), now
    with pytest.raises(ValueError, match="by"):
        Icon(type="icon", asset="a.svg", at=1, by="claude")

    icon, sound = was.overlays[0], SoundEffect(asset="sfx/bell.wav", words="the bell")
    for e, other in ((icon, dict(width=0.4)), (sound, dict(volume=-10))):
        k = entry_key(e)
        assert len(k) == 12 and int(k, 16) >= 0
        # who decided, and why, do not rename it
        assert entry_key(e.model_copy(update=dict(by="auto", note="another"))) == k
        # nor how it was written
        assert entry_key(type(e).model_validate_json(e.model_dump_json(exclude_none=True))) == k
        for change in (
            other,
            dict(nth=2),
            dict(asset=e.asset.replace("bell", "gong")),
            dict(words="bell"),
        ):
            assert entry_key(e.model_copy(update=change)) != k, change
    # the same from one version to the next: files on disk hold it
    assert entry_key(icon) == "639b6fdbbd2d"

    # Removed holds any overlay, told apart by its type
    r = Removed(overlays=was.overlays, effects=[sound])
    assert Removed.model_validate_json(r.model_dump_json()) == r and [
        type(o) for o in r.overlays
    ] == [Icon, Text, Meme]


def test_memes_used(monkeypatch, tmp_path, caplog) -> None:
    d = tmp_path
    monkeypatch.setenv("REEL_PROJECTS_DIR", str(d / "projects"))
    monkeypatch.setenv("REEL_LIBRARY_DIR", str(d / "library"))
    monkeypatch.setattr(shared.paths, "ROOT", d)  # the folder that output/ is in

    def edit(folder: Path, *assets: str) -> None:
        folder.mkdir(parents=True)
        (folder / "overlays.json").write_text(
            json.dumps(
                {
                    "overlays": [
                        {"type": "text", "text": "disaster-girl", "at": 1},
                        *({"type": "icon", "asset": a, "at": 1} for a in assets),
                    ]
                }
            )
        )

    assert memes_used(d) == {}  # no projects, no library
    (d / "library/memes").mkdir(parents=True)
    for name in ("disaster-girl.jpg", "cat.gif", "dog.gif", ".DS_Store"):
        (d / "library/memes" / name).touch()
    one, two = d / "projects/one", d / "projects/two"
    edit(
        one / "edit",
        "overlays/disaster-girl-cut.png",
        "overlays/disaster-girl.png",
        "overlays/catalogue.png",
    )
    project("one", d / "rec.mov").save(one)
    # it has no project.json: counted by its folder
    edit(two / "edit", "overlays/disaster-girl.png", "sfx/dog.gif")
    edit(d / "projects/.creative/edit", "overlays/dog.gif")  # no slug, no reel
    edit(d / "output/edit", "overlays/cat.gif")
    edit(d / "output/edit-2", "overlays/cat-crop.gif")
    assert memes_used(d) == {
        "disaster-girl.jpg": ["One", "two"],
        "cat.gif": ["output/edit", "output/edit-2"],
    }
    assert memes_used(one) == {
        "disaster-girl.jpg": ["two"],
        "cat.gif": ["output/edit", "output/edit-2"],
    }
    assert memes_used(d / "output/edit") == {
        "disaster-girl.jpg": ["One", "two"],
        "cat.gif": ["output/edit-2"],
    }
    assert not caplog.messages
    # half a file: the others still count, and the log says so
    (two / "edit/overlays.json").write_text("{")
    assert memes_used(d)["disaster-girl.jpg"] == ["One"] and str(two) in caplog.messages[0], (
        caplog.text
    )
