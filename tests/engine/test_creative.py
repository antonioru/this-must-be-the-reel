"""The creative analysis (engine/creative/brief.py, ideas.py): what the brief tells, what
the check says of an edit and which frames it draws, and the run, with a stand-in for the helper of
the conversation that does what a scenario says: what comes back, what does not, what happens when
nobody comes, and that it leaves nothing behind. Its recording is a test picture made here; it
needs ffmpeg.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import textwrap
import time
from contextlib import contextmanager
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np
import pytest
from made_up import film, put, scene, shot, write_edit
from test_project import REEL, clip, files, new, reel, scratch
from test_sfx import tone, wav

from engine import ffmpeg
from engine.creative import ideas, news_article
from engine.creative.check import fetch
from shared import (
    Cut,
    Icon,
    Link,
    Links,
    Meme,
    Project,
    Reel,
    Removed,
    SoundEffect,
    Text,
    desk_dir,
    entry_key,
    os_differences,
    paths,
    save,
)

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" '
    'r="45" fill="{}"/></svg>'
)
SAID = "one two three four five six seven eight".split()  # a word each half second, from 0.05 s on


def reel_of(p: Path) -> Reel:
    """Where the files of the project `p` are."""
    return Reel(p, p / "edit", p / "analysis")


@contextmanager
def studio():
    """A scratch folder with a library of its own, and a reel in it that says SAID in two scenes of
    1.96 s.
    """
    with scratch() as d:
        library = d / "library"
        for f, colour in (("logos/acme.svg", "red"), ("memes/old-joke.png", "")):
            (library / f).parent.mkdir(parents=True, exist_ok=True)
            (library / f).write_text(SVG.format(colour)) if colour else cv2.imwrite(
                str(library / f), np.full((90, 90, 3), 200, np.uint8)
            )
        os.environ["REEL_LIBRARY_DIR"] = str(library)
        try:
            yield d, make(d, "clip")
        finally:
            del os.environ["REEL_LIBRARY_DIR"]


def make(d: Path, name: str) -> Path:
    p = Path(new("--video", clip(d / f"{name}.mov", 4))["folder"])
    # cut from a copy, as the reel of a phone's recording is
    src = ffmpeg.probe(Path(shutil.copy2(Project.load(p).recording.path, p / "recording.mp4")))
    words = [(w, 0.05 + i / 2, 0.45 + i / 2) for i, w in enumerate(SAID)]
    halves = scene("G0", [shot(0, 1.96)], words[:4]), scene("G1", [shot(2, 3.96)], words[4:])
    faces = [(t / 5, 0.5, 0.5, 0.3, 0.2) for t in range(20)]
    write_edit(p, film(*halves, source=src, saved_at="then"), faces)
    for folder in ("overlays", "sfx"):
        (p / "edit" / folder).mkdir()
    return p


def check(p: Path, *args) -> dict:
    r = reel("creative", "check", "--project", p, "--json", *args)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def frames(p: Path) -> dict[str, int]:
    return {f.stem: f.stat().st_mtime_ns for f in (p / "creative/check").glob("*.jpg")}


def moving(n: int = 6) -> cv2.Animation:
    """A picture that moves: a bar that crosses it in n tenths of a second."""
    out = cv2.Animation()
    out.frames = [
        cv2.rectangle(
            np.full((60, 90, 3), 230, np.uint8),
            (i * 90 // n, 0),
            (i * 90 // n + 12, 60),
            (0, 0, 200),
            -1,
        )
        for i in range(n)
    ]
    out.durations = [100] * n
    return out


A = Text(type="text", text="A", words="one", dur=0.8)
B = Text(type="text", text="B", words="five", dur=0.8)
LOGO = Icon(type="icon", asset="overlays/acme.svg", words="three", dur=0.8, by="auto")
JOKE = Meme(type="meme", asset="overlays/old-joke.png", words="seven", dur=1, layout="top-half")
NEVER = Text(type="text", text="N", words="nobody said it")
GONE = Icon(type="icon", asset="overlays/gone.svg", words="two")


def test_check() -> None:
    with studio() as (d, p):
        other = make(d, "other")
        put(other, JOKE)
        boom = SoundEffect(asset="sfx/boom.wav", words="two")
        (p / "edit/sfx/boom.wav").write_text("no sound")
        web = Meme(type="meme", asset="overlays/web.gif", words="six", dur=0.5, layout="centred")
        (p / "edit/overlays/web.gif").write_text("<html>")
        out = Icon(type="icon", asset="overlays/../cut.svg", words="two")
        torn = Icon(type="icon", asset="overlays/torn.svg", words="two")
        (p / "edit/overlays/torn.svg").write_text("<svg")
        put(p, A, LOGO, NEVER, GONE, JOKE, web, out, torn, boom)
        if os_differences.MAC:
            os.chflags(d / "library/logos/acme.svg", stat.UF_IMMUTABLE)  # "Locked" in the Finder
        got = check(p)
        assert (
            got == json.loads((p / "creative/check.json").read_text())
            and not got["ok"]
            and got["cut_saved_at"] == "then"
        )
        assert [(r["key"], r["error"]) for r in got["refused"]] == [
            (entry_key(GONE), "there is no file overlays/gone.svg in this reel"),
            (entry_key(web), "it is not a GIF, whatever its name says"),
            (entry_key(out), "its file goes in overlays/"),
            (entry_key(torn), "it is not a picture that can be drawn"),
            (entry_key(boom), "it is not a sound that ffmpeg can read"),
        ], got["refused"]
        assert got["left_out"] == [
            {
                "key": entry_key(NEVER),
                "name": "N",
                "why": "'nobody said it' is not said in the reel, or only as it ends",
            }
        ], got["left_out"]
        assert got["warnings"] == [{"key": entry_key(JOKE), "text": "Already used in other."}], (
            got["warnings"]
        )
        assert [x["key"] for x in got["overlays"]] == [entry_key(e) for e in (A, LOGO, JOKE)]
        assert (p / "edit/overlays/acme.svg").exists(), "the library's logo was not copied"
        assert (
            " ".join(x["text"] for x in got["lines"]) == " ".join(SAID)
            and got["lines"][0]["scene"] == "G0"
        )
        assert (
            got["amount"]["overlays"] == 3
            and got["amount"]["seconds"] == 3.92
            and got["amount"]["alone"] == []
        )
        assert set(frames(p)) == {
            x[f][6:-4] for x in got["overlays"] for f in ("frame", "frame_end") if x[f]
        }
        # what the page's live preview draws: where each one is, and an icon or a text as a picture
        # of its own
        assert [bool(x["media"]) for x in got["overlays"]] == [True, True, False] and all(
            x["track"] for x in got["overlays"]
        ), got["overlays"]
        assert all(
            (p / "creative" / x["media"]).stat().st_size for x in got["overlays"] if x["media"]
        )
        said = reel("creative", "check", "--project", p)
        assert (
            said.returncode == 0
            and "overlays.3 (overlays/gone.svg): there is no file" in said.stdout
        ), said.stdout
        # an edit alone: as it always did
        assert reel("creative", "check", "--edit", p / "edit", "--frames", "none").returncode == 1


def test_not_converted(tmp_path) -> None:
    """A picture of the library that ffmpeg cannot convert, or not in time: its file is named."""
    wanted = Icon(type="icon", asset="overlays/cat.png", words="two")
    cat = tmp_path / "library/logos/cat.jpg"
    cat.parent.mkdir(parents=True)
    cv2.imwrite(str(cat), np.zeros((9, 9, 3), np.uint8))
    named = pytest.raises(ValueError, match="has it as cat.jpg, which cannot be made a .png")
    with patch("shared.library.CONVERT_S", 0.001), named:
        fetch(wanted, tmp_path / "library", tmp_path)
    cat.write_text("no picture")
    with named:
        fetch(wanted, tmp_path / "library", tmp_path)
    assert not [*(tmp_path / "overlays").iterdir()]


def test_check_brings_the_pattern() -> None:
    """The pattern behind a meme comes into the reel as its picture does, from the library; one
    that is nowhere is said.
    """
    with studio() as (d, p):
        (d / "library/patterns").mkdir()
        cv2.imwrite(str(tile := d / "library/patterns/dots.png"), np.full((8, 8, 3), 90, np.uint8))
        on = JOKE.model_copy(update={"pattern": "overlays/pattern-dots.png"})
        none = JOKE.model_copy(update={"words": "two", "pattern": "overlays/pattern-none.png"})
        put(p, on, none)
        got = check(p, "--frames", "none")
        assert [(r["key"], r["error"]) for r in got["refused"]] == [
            (entry_key(none), "there is no file overlays/pattern-none.png in this reel")
        ], got["refused"]
        assert [x["key"] for x in got["overlays"]] == [entry_key(on)]
        assert (p / "edit/overlays/pattern-dots.png").read_bytes() == tile.read_bytes()


def test_check_in_words() -> None:
    """The lines that a person and Claude read, in the order of the edit."""
    late = Text(type="text", text="L", words="six", until="one")
    with studio() as (_, p):
        wav(p / "edit/sfx/tick.wav", tone(1000, 0.2))
        tick = SoundEffect(asset="sfx/tick.wav", words="two", volume=-14)
        put(p, A, NEVER, late, GONE, tick, tick.model_copy(update={"nth": 2}))
        said = reel("creative", "check", "--project", p, "--frames", "none").stdout.splitlines()
        odd = "until 'one', which is not said after it comes in: it goes with the next cut"
        assert said[:-3] == [
            "INFO overlays.0 (A): 0.00-0.80 s of the reel, above, slide-in",
            "WARNING overlays.1 (N): 'nobody said it' is not said in the reel, or only as it "
            "ends: left out",
            f"WARNING overlays.2 (L): {odd}",
            "INFO overlays.2 (L): 2.52-3.92 s of the reel, above, slide-in",
            "INFO effects.0 (sfx/tick.wav): 0.55-0.75 s of the reel, -14 dB against the voice",
            "WARNING effects.1 (sfx/tick.wav): words 'two' is not in the reel 2 times: left out",
        ]
        assert said[-3].startswith("HOW MUCH: 2 overlays in 4 s")
        assert said[-2:] == [
            "REFUSED: the render would stop on each of these",
            "overlays.3 (overlays/gone.svg): there is no file overlays/gone.svg in this reel",
        ]
        found = json.loads((p / "creative/check.json").read_text())
        assert found["warnings"] == [{"key": entry_key(late), "text": odd}]


def test_frames() -> None:
    with studio() as (_, p):
        put(p, A, LOGO)
        check(p)
        first = frames(p)
        put(p, A, LOGO, B)
        assert check(p)["ok"]
        then = frames(p)
        assert (
            set(then) == {entry_key(e) for e in (A, LOGO, B)} and first.items() <= then.items()
        ), "more than the missing ones"
        # on screen together with A: A's frame shows it too
        beside = Text(type="text", text="C", words="one", dur=0.9)
        put(p, A, LOGO, B, beside)
        found = check(p, "--frames", "none")
        assert [bool(x["frame"]) for x in found["overlays"]] == [False, True, True, False], found[
            "overlays"
        ]
        now = (check(p), frames(p))[1]
        assert {k for k in now if now[k] != then.get(k)} == {entry_key(A), entry_key(beside)}, (
            "a neighbour is not in the frame"
        )
        # the same entry, another picture
        (p / "edit/overlays/acme.svg").write_text(SVG.format("blue"))
        again = (check(p), frames(p))[1]
        assert {k for k in again if again[k] != now[k]} == {entry_key(LOGO)}
        cut = Cut.model_validate_json((p / "edit/cut.json").read_text())
        save(p / "edit/cut.json", cut.model_copy(update={"saved_at": "later"}))
        put(p, A)
        [x] = check(p)["overlays"]
        assert (
            set(frames(p)) == {entry_key(A)} and frames(p)[entry_key(A)] != again[entry_key(A)]
        ), "frames of the old cut"
        assert {f"check/{f.name}" for f in (p / "creative/check").iterdir()} == {
            x["frame"],
            x["media"],
        }, "pictures that nothing names"


def test_candidate() -> None:
    with studio() as (d, p):
        put(p, A)
        check(p)
        was, ask = files(p), d / "candidate.json"

        def candidate(*entries) -> dict:
            ask.write_text(
                json.dumps({"overlays": [e.model_dump() for e in entries], "effects": []})
            )
            return check(p, "--candidate", ask, "--frames", "none")

        good, bad = candidate(A, LOGO), candidate(A, GONE)
        assert good["ok"] and [x["frame"] for x in good["overlays"]] == [
            f"check/{entry_key(A)}.jpg",
            None,
        ], good
        assert [r["name"] for r in bad["refused"]] == ["overlays/gone.svg"] and files(p) == was, (
            "a candidate wrote something"
        )
        assert reel("creative", "check", "--project", p, "--candidate", ask).returncode == 2
        ask.write_text('{"overlays": [{"type": "text"}]}')
        r = reel(
            "creative", "check", "--project", p, "--candidate", ask, "--json", "--frames", "none"
        )
        assert r.returncode == 1 and "text" in r.stderr and not r.stdout and files(p) == was, r


def test_brief() -> None:
    with studio() as (d, p):
        put(make(d, "other"), JOKE)
        put(p, A.model_copy(update={"note": "mine"}), LOGO)
        save(p / "creative/removed.json", Removed(overlays=[B]))
        (d / "library/logos/thin.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 9999"/>'
        )
        (d / "library/logos/page.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="20mm"><path d="M0 '
            '0h9v9z"/></svg>'
        )
        (d / "library/logos/empty.png").touch()
        assert reel("creative", "brief", "--project", p).returncode == 0
        md = (p / "creative/brief.md").read_text()
        for want in (
            "0.05-1.95 s: one two three four\n    (one 0.05, two ",
            " px above the head)\n",
            "- old-joke\n",
            "`overlays/acme.svg` | 1.00",
            "| thin.svg | not a picture that can be used |",
            "| empty.png | not a picture that can be used |",
            "`overlays/page.svg` | 0.50",
            '- `A`, words "one": mine',
            "None was found (no script.generated.md)",
        ):
            assert want in md, (want, md)
        assert (
            '"five"' in md.split("do not propose these again")[1]
            and LOGO.asset not in md.split("## The edit as it stands")[1]
        )
        for f in ("memes/logo-acme.png", "storyboard/G0.jpg", "storyboard/G1.jpg"):
            assert cv2.imread(str(p / "creative" / f)) is not None, f
        (p / "analysis").mkdir(exist_ok=True)
        (p / "analysis/script.generated.md").write_text(
            "One two three.\n\n[Left out at 0:56: Okay.]\n\nFour. [a cat]"
        )
        reel("creative", "brief", "--project", p)
        md = (p / "creative/brief.md").read_text()
        # a direction asks for a picture, and what was left out is none
        assert "One two three.\n\nFour. [a cat]" in md and "made from the recording" in md, md


# ---------- the run, with a stand-in for the helper of a conversation ----------

# It waits for begin.md, does what the scenario says for the nth time it is told something, and
# hands in, until it hears that it is done
STAND_IN = """import json, os, shutil, sys, time, traceback
from pathlib import Path
desk, seen = Path({desk!r}), Path({seen!r})
print(flush=True)
while not (begun := list(desk.glob("work-*/begin.md"))):
    time.sleep(0.05)
os.chdir(begun[0].parent)
edit, creative = Path("output/edit"), Path("output/creative")

def add(name, field, *entries):
    f = edit / name
    d = json.loads(f.read_text())
    d[field] += entries
    f.write_text(json.dumps(d))

def overlay(**e):
    add("overlays.json", "overlays", dict(type="text", dur=0.8) | e)

def sound(**e):
    add("sfx.json", "effects", e)

def scenario(turn, told):
{code}

told, turn = Path("begin.md").read_text(), 0
while told:
    (seen / str(turn)).write_text(told)
    Path("sign").write_text(f"at turn {{turn}}")
    try:
        scenario(turn, told)
        said = "All done."
    except Exception as e:
        said = "".join(traceback.format_exception(e))
    Path(".in").write_text(json.dumps(dict(summary=said)))
    os.replace(".in", f"in-{{turn}}.json")
    while not (back := Path(f"back-{{turn}}.json")).exists():
        time.sleep(0.05)
    said, turn = json.loads(back.read_text()), turn + 1
    told = "" if said.get("done") else said["text"]
"""


@contextmanager
def helper(d: Path, code: str = "pass"):
    """The helper that Claude starts does what `code` says. Gives what it was told, each time."""
    seen, f = d / "seen", d / "helper.py"
    shutil.rmtree(seen, ignore_errors=True)
    seen.mkdir()
    f.write_text(
        STAND_IN.format(
            desk=str(desk_dir()), seen=str(seen), code=textwrap.indent(code.strip("\n"), "    ")
        )
    )
    with subprocess.Popen([sys.executable, str(f)], cwd=d, stdout=subprocess.PIPE) as at_work:
        try:
            at_work.stdout.readline()  # on a busy computer, its start alone can take seconds
            yield lambda: [x.read_text() for x in sorted(seen.iterdir())]
        finally:
            at_work.kill()


def run(p: Path, *args) -> str:
    r = reel("creative", "run", "--project", p, *args)
    assert r.returncode == 0, r.stderr
    assert report(p)["summary"] == "All done.", report(p)["summary"]
    # there a program that is in it keeps it
    assert os_differences.WINDOWS or not list(desk_dir().glob("work-*")), (
        "the folder where Claude worked stayed"
    )
    return r.stderr


def report(p: Path) -> dict:
    return json.loads((p / "creative/report.json").read_text())


def edited(p: Path) -> tuple[list[dict], list[dict]]:
    return (
        json.loads((p / "edit/overlays.json").read_text())["overlays"],
        json.loads((p / "edit/sfx.json").read_text())["effects"],
    )


def can_link(d: Path) -> bool:
    """Whether this user can make a link: on Windows not everyone can, and then Claude cannot plant
    one.
    """
    try:
        (d / "a-link").symlink_to(d)
        return True
    except OSError:
        return False


def settled(p: Path) -> dict[str, bytes]:
    return {n: (p / "edit" / n).read_bytes() for n in ideas.SETTLED}


def test_run() -> None:
    with studio() as (d, p):
        mine = Icon(type="icon", asset="overlays/mine.svg", words="one", dur=0.8, note="mine")
        (p / "edit/overlays/mine.svg").write_text(SVG.format("green"))
        put(p, mine, A, B, Text(type="text", text="old", words="two", dur=0.8, by="auto"))
        # nobody can read it, but for an administrator and on Windows
        (d / "library/logos/mute.svg").touch(0)
        # the reel went to another disk after its analysis, and a link is in its old place
        if can_link(d):
            cut = Cut.model_validate_json((p / "edit/cut.json").read_text())
            cut.source.path = str(d / "a-link" / Path(cut.source.path).relative_to(d))
            save(p / "edit/cut.json", cut)
            # and a logo is a link that leads nowhere
            (d / "library/logos/gone.svg").symlink_to(d / "not-there.svg")
        # a read-only logo in a read-only folder: the copy of the folder is too, and the second run
        # below takes it away
        for f in ("acme.svg", ""):
            (d / "library/logos" / f).chmod(0o555)
        was, video = settled(p), (d / "clip.mov").read_bytes()
        with helper(
            d,
            f"""
overlays = json.loads((edit / "overlays.json").read_text())["overlays"]
assert [o.get("text") for o in overlays] == [None, "A", "B"], "not the user's alone"
assert (edit / "overlays/mine.svg").exists() and Path("library/logos/acme.svg").exists() and not list(Path("library/memes").iterdir())
assert Path("skill/SKILL.md").exists() and Path("engine/video/OVERLAYS.md").exists() and Path("output/creative/brief.md").exists()
assert os.access("library/logos/acme.svg", os.W_OK), "read-only: on Windows it stays after a Stop"
overlays[1]["dur"] = 1.5  # one of the user's changed, one taken out
(edit / "overlays.json").write_text(json.dumps(dict(overlays=overlays[:2])))
(edit / "overlays/mine.svg").write_text({SVG.format("red")!r})  # and a picture of theirs painted over
(edit / "overlays/sun.svg").write_text({SVG.format("gold")!r})
(creative / "make/icons.py").write_text('draw("sun")')
overlay(type="icon", asset="overlays/mine.svg", words="five", note="another picture of that name")
overlay(type="icon", asset="overlays/sun.svg", words="six", by="user", note="a sun")
overlay(type="icon", asset="overlays/acme.svg", words="three")
import wave
with wave.open(str(edit / "sfx/beep.wav"), "wb") as w:
    w.setparams((1, 2, 48000, 0, "NONE", "")); w.writeframes(b"\\0\\x40\\0\\xc0" * 4000)
sound(asset="sfx/beep.wav", overlay="overlays/mine.svg", nth=2)
(creative / "asks.json").write_text(json.dumps([dict(kind="logo", name="Acme", why="It is named."), dict(kind="song")]))
for f in ("cut.json", "color.json"):
    (edit / f).write_text("{{}}")
""",  # noqa: E501
        ) as seen:
            log = run(p)
        assert (
            '"ask": […]' in seen()[0]
            and '{"do": "draw", "name": "coffee mug"' in seen()[0]
            and "THE NEWS" not in seen()[0]
        ), seen()[0]
        assert settled(p) == was and (d / "clip.mov").read_bytes() == video, (
            "a settled file or the recording was changed"
        )
        overlays, sounds = edited(p)
        assert [(o.get("text") or o["asset"], o["by"], o["dur"]) for o in overlays] == [
            ("overlays/mine.svg", "user", 0.8),
            ("A", "user", 0.8),
            ("B", "user", 0.8),
            ("overlays/mine-2.svg", "auto", 0.8),
            ("overlays/sun.svg", "auto", 0.8),
            ("overlays/acme.svg", "auto", 0.8),
        ], overlays
        assert [(e["overlay"], e["nth"], e["by"]) for e in sounds] == [
            ("overlays/mine-2.svg", 1, "auto")
        ], sounds
        assert (
            "green" in (p / "edit/overlays/mine.svg").read_text()
            and "red" in (p / "edit/overlays/mine-2.svg").read_text()
        )
        r = report(p)
        assert (r["replaced"], r["kept"]) == (1, 3), r
        assert {a["name"]: a["made_by"] for a in r["added"]} == {
            "overlays/mine-2.svg": None,
            "overlays/sun.svg": "make/icons.py",
            "overlays/acme.svg": None,
            "sfx/beep.wav": None,
        }, r["added"]
        assert (
            [a["name"] for a in r["asks"]] == ["Acme"]
            and len(r["warnings"]) == 3
            and not r["refused"]
        ), r
        brief = (p / "creative/brief.md").read_text()
        assert (
            "| mute.svg | not a picture that can be used |" in brief and "gone.svg" not in brief
        ), brief
        checked = json.loads((p / "creative/check.json").read_text())
        assert (
            checked["ok"]
            and all(x["frame"] for x in checked["overlays"])
            and len(checked["overlays"]) == 6
        )
        assert [x for x in log.splitlines() if ": step " in x][-1].endswith(
            "step finish 4/4"
        ) and "now waiting for Claude" in log
        assert r["icons"] == "hand" and "chose the style" not in seen()[0]
        # the second run replaces what the first proposed and nothing else, and the first is kept.
        # Its icons have another style
        with helper(d, 'overlay(text="new", words="six")') as seen:
            run(p, "--icons", "8-bit")
        assert 'chose the style "8-bit"' in seen()[0] and report(p)["icons"] == "8-bit"
        again = edited(p)
        assert [o.get("text") or o["asset"] for o in again[0]] == [
            "overlays/mine.svg",
            "A",
            "B",
            "new",
        ] and not again[1], again
        assert again[0][:3] == overlays[:3] and (report(p)["replaced"], report(p)["kept"]) == (
            4,
            3,
        ), report(p)
        kept = sorted((p / "creative/history").iterdir())[-1]
        assert (
            json.loads((kept / "overlays.json").read_text())["overlays"] == overlays
            and (kept / "report.json").exists()
        )


def test_refused_goes_back() -> None:
    with studio() as (d, p):
        with helper(
            d,
            """
if turn == 0:
    overlay(type="icon", asset="overlays/late.svg", words="one")
    overlay(text="no words")
    overlay(text="good", words="two")
    overlay(text="unseen", words="nobody said it")
elif turn == 1:
    assert "late.svg" in told and "no words" in told and "good" not in told and "'nobody said it' is not said" in told, told
    (edit / "overlays/late.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><rect width="9" height="9"/></svg>')
    d = json.loads((edit / "overlays.json").read_text())
    d["overlays"] = [o for o in d["overlays"] if o.get("text") not in ("no words", "unseen")]
    (edit / "overlays.json").write_text(json.dumps(d))
""",  # noqa: E501
        ) as seen:
            run(p)
        assert len(seen()) == 2 and not report(p)["refused"], report(p)
        assert [o.get("text") or o["asset"] for o in edited(p)[0]] == ["overlays/late.svg", "good"]
        with helper(
            d,
            """
if turn == 0:
    overlay(type="icon", asset="overlays/never.svg", words="one")
    overlay(text="good", words="two")
    sound(asset="sfx/x.wav", overlay="overlays/never.svg")
""",
        ) as seen:
            run(p)
        assert len(seen()) == 3, "sent back more, or less, than twice"
        assert [o.get("text") for o in edited(p)[0]] == ["good"] and not edited(p)[1]
        assert [r["name"] for r in report(p)["refused"]] == ["overlays/never.svg", "sfx/x.wav"], (
            report(p)["refused"]
        )


def test_found() -> None:
    """What web_search.py put into Claude's copy of the library: into the edit, and as it came into
    the library, when the reel shows it.
    """
    with studio() as (d, p):
        ok, gif = cv2.imencodeanimation(".gif", moving())
        (d / "raw.gif").write_bytes(gif.tobytes())
        with helper(
            d,
            f"""
for name in ("wave", "nod", "unused"):
    shutil.copy({str(d / "raw.gif")!r}, f"library/memes/{{name}}.gif")
Path("library/logos/globex.svg").write_text({SVG.format("navy")!r})
Path("library/logos/acme.svg").write_text("not the user's own any more")
(edit / "overlays/nod.gif").write_bytes(Path({str(d / "raw.gif")!r}).read_bytes() + b"trimmed")
overlay(type="meme", asset="overlays/wave.gif", words="one", layout="centred")
overlay(type="meme", asset="overlays/nod.gif", words="three", layout="centred")
overlay(type="icon", asset="overlays/globex.svg", words="five")
""",
        ):
            run(p)
        assert (
            not report(p)["refused"]
            and not report(p)["warnings"]
            and [a["made_by"] for a in report(p)["added"]] == [None] * 3
        ), report(p)
        assert {f.name for f in (p / "edit/overlays").iterdir()} == {
            "wave.gif",
            "nod.gif",
            "globex.svg",
        }
        library = d / "library"
        assert {f.relative_to(library).as_posix() for f in library.rglob("*.*")} == {
            "logos/acme.svg",
            "logos/globex.svg",
            "memes/old-joke.png",
            "memes/wave.gif",
            "memes/nod.gif",
        }
        assert (library / "memes/nod.gif").read_bytes() == gif.tobytes() and "red" in (
            library / "logos/acme.svg"
        ).read_text()
        # shown once, it is a meme of the library like the others
        with helper(
            d,
            'turn or overlay(type="meme", asset="overlays/wave.gif", words="one", '
            'layout="centred")',
        ):
            run(p)
        assert [r["name"] for r in report(p)["refused"]] == ["overlays/wave.gif"], report(p)
        if not can_link(d):
            return
        # a link that Claude planted is not followed: not into the edit, not into the library
        (d / "elsewhere").mkdir()
        for f in ("elsewhere/planted.svg", "secret.gif"):
            (d / f).write_bytes(
                gif.tobytes() if f.endswith("gif") else SVG.format("navy").encode()
            )
        with helper(
            d,
            f"""
if turn == 0:
    shutil.rmtree("library/logos"); Path("library/logos").symlink_to({str(d / "elsewhere")!r})
    for name in ("own", "planted"):
        Path(f"library/memes/{{name}}.gif").symlink_to({str(d / "secret.gif")!r})
    (edit / "overlays/own.gif").write_bytes(Path({str(d / "raw.gif")!r}).read_bytes())
    overlay(type="icon", asset="overlays/planted.svg", words="five")
    overlay(type="meme", asset="overlays/planted.gif", words="three", layout="centred")
    overlay(type="meme", asset="overlays/own.gif", words="one", layout="centred")
""",
        ):
            run(p)
        assert {r["name"] for r in report(p)["refused"]} == {
            "overlays/planted.svg",
            "overlays/planted.gif",
        }, report(p)["refused"]
        assert (
            not [f for f in library.rglob("*") if f.stem in ("own", "planted")]
            and (d / "elsewhere/planted.svg").exists()
        )
        (d / "s").mkdir()
        (d / "s/library").symlink_to(d / "elsewhere")
        ideas._only_plain(d / "s")
        assert not (d / "s/library").exists() and (d / "elsewhere/planted.svg").exists()


def test_no_meme_again() -> None:
    """A meme of the library: refused from Claude, even with its file still in the edit from a run
    before; kept when the user added it.
    """
    with studio() as (d, p):
        shutil.copy2(d / "library/memes/old-joke.png", p / "edit/overlays")
        joke = (
            'overlay(type="meme", asset="overlays/old-joke.png", words="{}", dur=1, '
            'layout="top-half")'
        )
        with helper(
            d,
            f"""
if turn == 0:
    {joke.format("three")}
    overlay(type="icon", asset="overlays/old-joke.png", words="one")
    overlay(type="icon", asset="overlays/acme.svg", words="two")
else:
    assert "not used again" in told, told
""",
        ) as seen:
            run(p)
        assert len(seen()) == 3 and [o["asset"] for o in edited(p)[0]] == ["overlays/acme.svg"], (
            edited(p)
        )
        assert [r["name"] for r in report(p)["refused"]] == ["overlays/old-joke.png"] * 2, report(
            p
        )["refused"]
        put(p, JOKE)  # the user's own
        with helper(d, 'overlay(text="fine", words="two")'):
            run(p)
        assert [o.get("text") or o["asset"] for o in edited(p)[0]] == [
            "overlays/old-joke.png",
            "fine",
        ] and not report(p)["refused"]


def test_untrusted() -> None:
    with studio() as (d, p):
        if not can_link(d):
            pytest.skip("this user can make no links, and so Claude can plant none")
        (d / "secret.svg").write_text(SVG.format("black"))
        with helper(
            d,
            f"""
if turn:
    return
(edit / "overlays/link.svg").symlink_to({str(d / "secret.svg")!r})
(edit / "overlays/run.sh").write_text("true")
(edit / "overlays/.hidden.svg").write_text("x")
with open(edit / "overlays/big.png", "wb") as f:
    f.truncate(60 * 10**6)
(creative / "make/tool.sh").write_text("true")
(edit / "sfx").rmdir()
(edit / "sfx").symlink_to({str(d)!r})
for asset in ("overlays/link.svg", "overlays/big.png", "overlays/../../../x.svg", "overlays/.hidden.svg"):
    overlay(type="icon", asset=asset, words="one")
overlay(text="fine", words="two")
""",  # noqa: E501
        ):
            run(p)
        assert [o.get("text") for o in edited(p)[0]] == ["fine"], edited(p)
        assert not [*(p / "edit/overlays").iterdir(), *(p / "creative").glob("make/*")]
        assert len(report(p)["refused"]) == 4 and len(report(p)["warnings"]) == 2, report(p)
        with helper(
            d,
            'turn or (edit / "overlays.json").unlink(); turn or (edit / '
            '"overlays.json").symlink_to(edit.resolve() / "cut.json")',
        ):
            run(p)
        assert edited(p)[0] == [] and report(p)["refused"][0]["name"] == "overlays.json", report(p)


def test_news() -> None:
    """The links that the user pasted: Claude is told of them, and an article that nobody has the
    time to read is refused, and what lies over it. The article comes into the reel with the
    pattern that it lies on, which Claude does not name.
    """
    with studio() as (d, p):
        save(
            p / "creative/links.json",
            Links(links=[Link(url=f"https://news.test/{x}") for x in "ab"]),
        )
        (d / "library/patterns").mkdir()
        for name, grey in (("dots.png", 90), ("stars.png", 160)):
            cv2.imwrite(str(d / "library/patterns" / name), np.full((8, 8, 3), grey, np.uint8))
        page = news_article.draw(
            news_article.Article(
                outlet="The Daily Acme", headline="Robots' notes go unread", highlight="go unread"
            ),
            clear=True,
        )
        (d / "page.png").write_bytes(page)
        with helper(
            d,
            f"""
if turn == 0:
    shutil.copy({str(d / "page.png")!r}, edit / "overlays/article-go-unread.png")
    overlay(type="meme", layout="top-half", asset="overlays/article-go-unread.png", words="one", dur=2, note="From The Daily Acme. https://news.test/a")
    overlay(text="on top", words="two")
else:
    assert "an article needs 3 s at least" in told and "- on top: it shows from" in told and "over the words of the article" in told, told
    f = edit / "overlays.json"
    d = json.loads(f.read_text())
    d["overlays"] = [o | {{"dur": 3}} for o in d["overlays"] if o.get("text") != "on top"]
    f.write_text(json.dumps(d))
""",  # noqa: E501
        ) as seen:
            run(p)
        assert (
            "  https://news.test/a\n  https://news.test/b\n" in seen()[0]
            and '{"do": "quote", "link"' in seen()[0]
            and "highlight: the 2 to 7 words" in seen()[0]
        ), seen()[0]
        (shown,), _ = edited(p)
        assert (
            shown["dur"] == 3
            and (p / "edit" / shown["asset"]).read_bytes() == page
            and not report(p)["refused"]
        )
        assert (
            shown["pattern"] == "overlays/pattern-dots.png"
            and (p / "edit" / shown["pattern"]).read_bytes()
            == (d / "library/patterns/dots.png").read_bytes()
        ), shown
        # one that the user kept is not wanted once more: Claude has it as it is, on its pattern
        d_ = json.loads((p / "edit/overlays.json").read_text())
        d_["overlays"][0]["by"] = "user"
        (p / "edit/overlays.json").write_text(json.dumps(d_))
        with helper(d, 'assert (edit / "overlays/pattern-dots.png").is_file()') as seen:
            run(p)
        assert "\n  https://news.test/b\n" in seen()[0] and "https://news.test/a" not in seen()[0]


def test_first_sign() -> None:
    """Claude can give it before the wait begins: it is told all the same. What is there when the
    next wait begins is not told again, as it is from before the answer.
    """
    with scratch() as s, patch.object(ideas, "QUIET_S", 0):
        for f in paths.SIGNS:
            (s / f).parent.mkdir(parents=True, exist_ok=True)
            (s / f).write_text("looking for memes")
        with TestCase().assertLogs("engine.creative.ideas", "INFO") as log:
            assert ideas._handed_in(s, 0) is ideas._handed_in(s, 1) is None
        told = [r.getMessage() for r in log.records]
        assert told == ["now waiting for Claude", "now looking for memes"], told


def test_nobody_comes() -> None:
    with studio() as (d, p), patch.multiple(ideas, SILENT_S=1, QUIET_S=3):

        def quiet(want: str) -> list[str]:
            """What the log says when the run ends for want of a sign."""
            with TestCase().assertLogs("engine.creative.ideas", "INFO") as log:
                try:
                    ideas.run(reel_of(p))
                except RuntimeError as e:
                    assert want and want in str(e), e
                else:
                    assert not want
            return [x.split("now ")[1] for x in log.output if "now " in x]

        was = files(p / "edit")
        assert (
            quiet("Claude did not answer. Your edit is as it was.") == ["waiting for Claude"]
            and files(p / "edit") == was
        )
        # it stopped on the way: what it had by then is in the reel
        with helper(d, 'overlay(text="ready", words="two"); time.sleep(300)'):
            assert quiet("")[-2:] == ["at turn 0", "quiet"]
        assert (
            [o["text"] for o in edited(p)[0]] == ["ready"]
            and "before it was done" in report(p)["warnings"][0]
            and not report(p)["summary"]
        ), report(p)
        # stopped from outside, as the page does it: nothing changes, and the folder goes. Windows
        # ends a program without asking it: there the next run takes it away
        was = files(p / "edit")
        with helper(d, 'overlay(text="x", words="two"); time.sleep(300)') as seen:
            job = os_differences.start(
                [*REEL, "creative", "run", "--project", str(p)], stderr=subprocess.DEVNULL
            )
            while not seen():
                time.sleep(0.05)
            os_differences.end(job.pid, hard=False)
            assert (os_differences.wait(job) == 143 or os_differences.WINDOWS) and files(
                p / "edit"
            ) == was
        left = [*desk_dir().glob("work-*")]
        # there also the one of the run before, empty: the helper was still in it
        assert bool(left) == os_differences.WINDOWS, left
        for making in (p / "creative").glob(".making-*"):  # a minute later
            os.utime(making, (0, 0))
        for f in left:  # the next helper would find it, as it looks for any
            shutil.rmtree(f)
        with helper(d):
            run(p)
        assert not [*(p / "creative").glob(".making-*")], "a temporary folder stayed"
