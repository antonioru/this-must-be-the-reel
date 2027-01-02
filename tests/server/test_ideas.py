"""Checks of the creative review, its media, the library, the exports and the credits, on scratch
projects and a scratch library, with a stand-in for the engine's check and render. The Finder is
never opened, and the real library is never touched.
"""

import json
import os
import stat
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from contextlib import contextmanager, suppress
from pathlib import Path
from unittest import mock

from made_up import film, put, recording
from test_fixtures import fixture, same_shape
from test_jobs import ended, make, stand_in, until
from test_routes import like, refused, running, scratch

from server import cover, library, projects, routes
from server.errors import TEXT
from server.projects import single
from shared import (
    Added,
    Amount,
    CaptionWord,
    Check,
    Cover,
    CoverItem,
    Icon,
    LeftOutEntry,
    Meme,
    Overlays,
    Project,
    Refused,
    Removed,
    Report,
    Shots,
    ShownEntry,
    SoundEffect,
    SoundEffects,
    Text,
    Transcript,
    Word,
    entry_key,
    house_look,
    os_differences,
    save,
)

# the engine: `creative check --candidate` refuses a picture that is nowhere and leaves out words
# that say "never"; `render` writes a video, its subtitles and what the captions' check said.
# STAND: "long" runs on, "slow" gives time to change the files
ENGINE = """
import json, os, signal, sys, time
from pathlib import Path
from shared import Amount, Check, LeftOutEntry, Overlays, Refused, ShownEntry, SoundEffects, Cut, entry_key, library_dir
args, here = sys.argv[1:], Path(os.environ["STAND_DIR"])
with open(here / "runs", "a") as f: f.write(json.dumps(args) + "\\n")
how = os.environ.get("STAND", "ok")
if args[:2] == ["creative", "check"] and "--candidate" in args:
    if how == "broken": print("12:00:00 ERROR   reel: it broke", file=sys.stderr); sys.exit(1)
    if how == "slow": (here / "checking").touch(); time.sleep(1)
    p, both = Path(args[args.index("--project") + 1]), json.loads(Path(args[args.index("--candidate") + 1]).read_text())
    ovl, sfx = Overlays(overlays=both["overlays"]).overlays, SoundEffects(effects=both["effects"]).effects
    bad, out, shown = [], [], {"overlays": [], "effects": []}
    for kind, entries in (("overlays", ovl), ("effects", sfx)):
        for e in entries:
            key, name = entry_key(e), getattr(e, "text", None) or e.asset
            stems = {f.stem for f in library_dir().glob("*/*")}
            if hasattr(e, "asset") and not (p / "edit" / e.asset).exists() and Path(e.asset).stem not in stems:
                bad.append(Refused(key=key, name=name, error=f"there is no file {e.asset} in this reel"))
            elif e.words and "never" in e.words: out.append(LeftOutEntry(key=key, name=name, why=f"{e.words!r} is not said in the reel"))
            else: shown[kind].append(ShownEntry(key=key, start=0, end=1))
    print(Check(made_at="now", cut_saved_at=Cut.model_validate_json((p / "edit/cut.json").read_text()).saved_at, ok=not bad, refused=bad,
                left_out=out, warnings=[], overlays=shown["overlays"], sounds=shown["effects"], lines=[],
                amount=Amount(overlays=len(ovl), seconds=9.5, every_s=None, on_screen=0, alone=[])).model_dump_json())
elif args[0] == "ask":  # a request says which answer the check wants
    asked = json.load(sys.stdin)
    with open(here / "asked", "a") as f: f.write(json.dumps([args[1:], asked]) + "\\n")
    if any(q["do"] == "find" and q.get("words") == "break" for q in asked): print("12:00:00 ERROR   reel: it broke", file=sys.stderr); sys.exit(1)
    print(json.dumps([q.get("answer") or {"text": f"This is {q['do']}."} for q in asked]))
elif args[:2] == ["creative", "run"] and how == "ideas":  # it waits for them, and refuses the first ones
    work = Path(os.environ["REEL_DESK"]) / "work-abc123"
    from shared import os_differences
    work.mkdir(parents=True), os_differences.take(work / "in-use"), (work / "begin.md").write_text("Begin like this.")
    for n, back in enumerate(({"text": "Mend it."}, {"done": True, "text": "It is in."})):
        while not (work / f"in-{n}.json").exists(): time.sleep(0.05)
        if "quick" in (work / f"in-{n}.json").read_text(): sys.exit(0)  # over before anybody has read its answer
        (work / ".back").write_text(json.dumps(back)), os.replace(work / ".back", work / f"back-{n}.json")
    time.sleep(1)
elif args[:2] == ["cover", "--auto"]:
    print(json.dumps({"covers": [{"at": n, "headline": f"IDEA {n}"} for n in (1, 2)]}))
elif args[0] == "cover":
    from shared import Cover
    c = Cover.model_validate_json(Path(args[args.index("--from") + 1]).read_text())
    if c.headline == "bad" or c.headline == "IDEA 2" and c.cutout: print("12:00:00 ERROR   reel: the cover: there is nobody", file=sys.stderr); sys.exit(1)
    if c.headline == "gone": sys.exit(9)
    Path(args[args.index("--out") + 1]).write_bytes(b"\\xff\\xd8\\xff" + c.headline.encode())
    print(json.dumps({"heights": [0.1] * len(c.items)}))
elif args[0] == "render":
    out = Path(args[args.index("--out") + 1])
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(bytes(range(256)))
    out.with_suffix(".srt").write_text("1")
    out.with_suffix(".jpg").write_text("still")
    out.with_name(out.stem + ".captions.md").write_text(os.environ["STAND_CAPTIONS"])
else:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    time.sleep(30)
"""  # noqa: E501
SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><script>alert(1)</script><rect '
    'width="9" height="9"/></svg>'
)
API = "/api/projects/a-reel"


def text(t: str, by: str = "user", **kw) -> Text:
    return Text(type="text", text=t, by=by, **({"words": "one"} | kw))


SUN = Icon(type="icon", asset="overlays/sun.svg", words="two", by="auto", note="a sun")
CAT = Meme(type="meme", asset="overlays/cat.gif", words="three", layout="top-half", by="auto")
HI = text("Hi")
POP = SoundEffect(asset="sfx/pop.wav", overlay="overlays/sun.svg", by="auto")


@contextmanager
def studio():
    """A server on a reel with SUN, CAT, HI and POP, checked, and a library with a file of each
    kind: (folder, reel, call).
    """
    with stand_in() as d:
        os.environ["REEL_LIBRARY_DIR"] = str(d / "library")
        os.environ["STAND_CAPTIONS"] = ""
        (d / "stand.py").write_text(ENGINE)
        for kind, f, data in (
            ("logos", "acme.svg", SVG),
            ("memes", "cat.gif", "GIF89a"),
            ("sfx", "pop.wav", "RIFF"),
            ("sfx", "ding.wav", "x"),
        ):
            (d / "library" / kind).mkdir(parents=True, exist_ok=True)
            (d / "library" / kind / f).write_text(data)
        p = make(d / "projects", "a-reel", scenes_saved_at="2026-01-01T00:00:00+00:00")
        save(p / "edit/cut.json", film(source=recording(10), saved_at="then"))
        for f, data in (
            ("overlays/sun.svg", SVG),
            ("overlays/cat.gif", "GIF89a"),
            ("sfx/pop.wav", "0123456789"),
        ):
            (p / "edit" / f).parent.mkdir(exist_ok=True)
            (p / "edit" / f).write_text(data)
        put(p, SUN, CAT, HI, POP)
        (p / "creative/check").mkdir(parents=True)
        for e in (SUN, CAT, HI):
            (p / f"creative/check/{entry_key(e)}.jpg").write_bytes(b"\xff\xd8\xff")
        checked(p, SUN, CAT, HI, POP)
        try:
            with running(None) as call:
                yield d, p, call
        finally:
            for k in ("REEL_LIBRARY_DIR", "STAND_CAPTIONS"):
                del os.environ[k]


def checked(p: Path, *entries, left_out=(), broken=(), cut: str = "then") -> None:
    def shown(sound: bool) -> list[ShownEntry]:
        return [
            ShownEntry(
                key=entry_key(e),
                start=0,
                end=1,
                frame=None if sound else f"check/{entry_key(e)}.jpg",
            )
            for e in entries
            if isinstance(e, SoundEffect) == sound
        ]

    save(
        p / "creative/check.json",
        Check(
            made_at="",
            cut_saved_at=cut,
            ok=not broken,
            refused=[Refused(key=entry_key(e), name="x", error="no") for e in broken],
            warnings=[],
            overlays=shown(False),
            sounds=shown(True),
            lines=[],
            left_out=[LeftOutEntry(key=entry_key(e), name="x", why="gone") for e in left_out],
            amount=Amount(overlays=3, seconds=9.5, every_s=3, on_screen=0.5, alone=[(0, 5)]),
        ),
    )


def doc(call) -> dict:
    """What the page would send back unchanged."""
    c = json.loads(call(f"{API}/creative")[1])
    bare = lambda part: {k: [x["entry"] for x in part[k]] for k in ("overlays", "effects")}
    return {"rev": c["rev"], **bare(c), "removed": bare(c["removed"])}


def contents(folder: Path) -> dict[str, bytes]:
    return {
        f.relative_to(folder).as_posix(): f.read_bytes()
        for f in sorted(folder.rglob("*"))
        if f.is_file() and "jobs" not in f.parts
    }


def checks(d: Path) -> int:
    return (d / "runs").read_text().count("--candidate") if (d / "runs").exists() else 0


def test_decide() -> None:
    with studio() as (d, p, call):
        got = like("creative", call(f"{API}/creative"))
        assert [x["key"] for x in got["overlays"]] == [
            entry_key(e) for e in (SUN, CAT, HI)
        ] and got["seconds"] == 9.5
        assert (
            not got["check_stale"]
            and got["report"] is None
            and got["removed"] == {"overlays": [], "effects": []}
        )
        cat, new = (p / "edit/overlays/cat.gif").read_bytes(), doc(call)
        new["overlays"][1]["by"] = "user"  # the cat is kept; the sun goes, and its sound with it
        new["removed"] = {"overlays": [new["overlays"].pop(0)], "effects": [new["effects"].pop()]}
        saved = like("creative", call(f"{API}/creative", "PUT", new))
        assert (
            saved == json.loads(call(f"{API}/creative")[1])
            and saved["rev"] != new["rev"]
            and not saved["check_stale"]
        )
        assert checks(d) == 0, "keeping and removing need no check"
        assert Overlays.model_validate_json((p / "edit/overlays.json").read_text()).overlays == [
            CAT.model_copy(update={"by": "user"}),
            HI,
        ]
        assert SoundEffects.model_validate_json((p / "edit/sfx.json").read_text()).effects == []
        assert Removed.model_validate_json((p / "creative/removed.json").read_text()) == Removed(
            overlays=[SUN], effects=[POP]
        )
        # the second with the same rev
        refused(call(f"{API}/creative", "PUT", new), 409, "changed_elsewhere")
        new = doc(call)
        new["overlays"].insert(0, new["removed"]["overlays"].pop() | {"by": "user"})
        new["effects"], new["removed"]["effects"] = new["removed"]["effects"], []
        saved = like("creative", call(f"{API}/creative", "PUT", new))
        assert [x["key"] for x in saved["overlays"]] == [
            entry_key(e) for e in (SUN, CAT, HI)
        ] and saved["effects"][0]["key"] == entry_key(POP)
        assert (
            saved["removed"] == {"overlays": [], "effects": []}
            and (p / "edit/overlays/cat.gif").read_bytes() == cat
        )
        stamps = {n: (p / "edit" / n).stat().st_mtime_ns for n in ("overlays.json", "sfx.json")}
        # nothing new: no file is written, so no export grows old
        assert call(f"{API}/creative", "PUT", doc(call))[0] == 200
        assert stamps == {n: (p / "edit" / n).stat().st_mtime_ns for n in stamps}
        checked(p, SUN, CAT, HI, POP, cut="another")
        assert json.loads(call(f"{API}/creative")[1])["check_stale"]
        checked(p, SUN, CAT, POP)
        assert json.loads(call(f"{API}/creative")[1])["check_stale"]
        checked(p, SUN, CAT, HI, POP)
        assert not json.loads(call(f"{API}/creative")[1])["check_stale"]
        save(p / "edit/shots.json", Shots())  # another framing: the frames show the old one
        assert json.loads(call(f"{API}/creative")[1])["check_stale"]
        (p / "creative/check.json").write_text("{")
        got = json.loads(call(f"{API}/creative")[1])
        assert got["check"] is None and got["check_stale"] and got["seconds"] == 0


def test_change() -> None:
    with studio() as (d, p, call):
        new = doc(call)
        new["overlays"][0] |= {"width": 0.5, "by": "user"}
        logo = Icon(type="icon", asset="overlays/acme.svg", words="four")
        ding = SoundEffect(asset="sfx/ding.wav", words="four")
        new["overlays"].append(logo.model_dump())
        new["effects"].append(ding.model_dump())
        if os_differences.MAC:
            os.chflags(d / "library/logos/acme.svg", stat.UF_IMMUTABLE)  # "Locked" in the Finder
        saved = like("creative", call(f"{API}/creative", "PUT", new))
        assert (
            checks(d) == 1 and saved["check"]["made_at"] == "now" and not saved["check_stale"]
        ), saved
        assert (p / "edit/overlays/acme.svg").read_text() == SVG and (
            p / "edit/sfx/ding.wav"
        ).read_text() == "x"
        assert (p / "edit/sfx/pop.wav").read_text() == "0123456789", (
            "a file of the edit was written over"
        )
        # this check names no frame: those of entries it shows are out of date, and the next check
        # must not take them for good
        assert (
            not list((p / "creative/check").glob(f"{entry_key(HI)}*"))
            and (p / f"creative/check/{entry_key(SUN)}.jpg").exists()
        )
        os.environ["STAND"] = "broken"
        new = doc(call)
        new["overlays"][0]["width"] = 0.6
        was = contents(p)
        assert (
            "it broke" in refused(call(f"{API}/creative", "PUT", new), 500, "invalid")
            and contents(p) == was
        )
        os.environ["STAND"] = "slow"  # a hand edit while the check runs is not written over
        answer: list = []
        t = threading.Thread(target=lambda: answer.append(call(f"{API}/creative", "PUT", new)))
        t.start()
        until((d / "checking").exists)
        put(p, SUN)
        was = contents(p)
        t.join()
        refused(answer[0], 409, "changed_elsewhere")
        assert contents(p) == was


def test_refused() -> None:
    with studio() as (d, p, call):
        (d / "secret.svg").write_text(SVG)
        was = contents(d / "projects")

        def no(change, name: str, why: str, code: str = "refused") -> None:
            new = doc(call)
            change(new)
            answer = call(f"{API}/creative", "PUT", new)
            said = refused(answer, 400, code)
            assert why in said and name in said, said
            if code == "refused":
                e = json.loads(answer[1])
                assert e["entries"][0]["name"] == name and e["error"].startswith(
                    f"Not saved. {name}: "
                )
                same_shape(e, fixture("error-refused"))
            assert contents(d / "projects") == was, "something was written"

        icon = SUN.model_dump()
        no(
            lambda x: x["overlays"].append(icon | {"asset": "overlays/none.svg"}),
            "overlays/none.svg",
            "there is no file",
        )
        no(lambda x: x["overlays"][0].update(colour="red"), "overlays/sun.svg", "colour")
        no(lambda x: x["overlays"][2].update(width=3), "Hi", "width: ")
        no(lambda x: x["removed"]["overlays"].append({"type": "icon"}), "An entry", "")
        no(lambda x: x["overlays"][2].update(words="never said"), "Hi", "is not said in the reel")
        ran = checks(d)
        for asset in (
            "overlays/../../../../secret.svg",
            "overlays/../cut.svg",
            "/etc/x.svg",
            "sfx/sun.svg",
            "overlays/.x.svg",
            "overlays/a/b.svg",
            "overlays\\x.svg",
            "overlays/",
            "overlays/a\nb.svg",
            "sun.svg",
            str(d / "secret.svg"),
        ):
            if asset != "overlays/":
                no(
                    lambda x: x["overlays"].append(icon | {"asset": asset}),
                    asset,
                    "its file goes in overlays/",
                )
                no(
                    lambda x: x["removed"]["overlays"].append(icon | {"asset": asset}),
                    asset,
                    "its file goes in overlays/",
                )
        no(
            lambda x: x["effects"].append(POP.model_dump() | {"asset": "sfx/../pop.wav"}),
            "sfx/../pop.wav",
            "its file goes in sfx/",
        )
        assert checks(d) == ran, "a path of the page's reached the command"
        no(lambda x: x["overlays"].pop(1), "overlays/cat.gif", "would be lost", "invalid")
        no(lambda x: x["effects"].clear(), "sfx/pop.wav", "would be lost", "invalid")
        for bad in (
            b"",
            b"[]",
            b"{}",
            b'{"rev": "x"}',
            json.dumps(doc(call) | {"more": 1}).encode(),
        ):
            refused(call(f"{API}/creative", "PUT", bad), 400, "invalid")
        refused(call(f"{API}/creative", "PUT", b" " * 1_000_001), 413, "too_large")
        # words that the cut has left out since: such an entry stays, and can be changed in other
        # ways
        put(p, never := text("Gone", words="never said"))
        new = doc(call)
        new["overlays"][0]["width"] = 0.5
        assert call(f"{API}/creative", "PUT", new)[0] == 200
        # a mistake by hand: said, and not written over
        (p / "edit/overlays.json").write_text('{"overlays": [{"type": "icon"}]}')
        assert "overlays.json" in refused(call(f"{API}/creative"), 500, "invalid") and never
        refused(call(f"{API}/creative", "PUT", new), 500, "invalid")


def test_waits() -> None:
    with studio() as (d, p, call):
        new = doc(call)
        for kind, status in (("creative", 409), ("sfx", 409), ("analyze", 409), ("check", 200)):
            assert call(f"{API}/jobs/{kind}", "POST", {})[0] == 202
            answer = call(f"{API}/creative", "PUT", new)
            assert answer[0] == status and (
                status == 200 or json.loads(answer[1])["code"] == "busy"
            ), (kind, answer)
            assert call(f"{API}/creative")[0] == 200
            call(f"{API}/jobs/{kind}", "DELETE")
        Project.load(p).model_copy(update={"scenes_saved_at": None}).save(p)
        for path in ("creative", "exports"):
            refused(call(f"{API}/{path}"), 409, "scenes_first")
        (p / "edit/cut.json").unlink()
        refused(call(f"{API}/creative"), 409, "not_analysed")


@contextmanager
def answer_of(call, path: str):
    """The answer with its headers: call() gives none."""
    url = next(c.cell_contents for c in call.__closure__ if isinstance(c.cell_contents, str))
    with urllib.request.urlopen(url + path) as r:
        yield r


def test_media() -> None:
    with studio() as (d, p, call):
        (d / "index.html").write_text("the page")  # a stand-in: git does not have the built one
        with mock.patch.object(routes, "DIST", d), answer_of(call, "/") as r:
            assert r.headers["X-Frame-Options"] == "DENY"
        key = entry_key(SUN)
        for path, kind in (
            (f"{API}/media/overlays/sun.svg", "image/svg+xml"),
            (f"{API}/media/check/{key}.jpg", "image/jpeg"),
            ("/api/library/logos/acme.svg", "image/svg+xml"),
            ("/api/library/memes/cat.gif", "image/gif"),
        ):
            with answer_of(call, path) as r:
                assert (
                    r.headers["Content-Type"] == kind
                    and r.headers["X-Content-Type-Options"] == "nosniff"
                ), path
                csp = r.headers["Content-Security-Policy"]
                # the script in it does not run
                assert csp == "default-src 'none'; style-src 'unsafe-inline'; sandbox", csp
        assert call(f"{API}/media/sfx/pop.wav", Range="bytes=2-4") == (206, b"234")
        for f in (f"{key}.png", f"{key}.wav"):  # an icon, text or sound as the video has it
            (p / "creative/check" / f).write_bytes(b"x")
            assert call(f"{API}/media/check/{f}") == (200, b"x"), f
        (d / "secret.svg").write_text("secret")
        link(p / "edit/overlays/link.svg", d / "secret.svg")
        link(d / "library/logos/link.svg", d / "secret.svg")
        (p / "edit/overlays/.hidden.svg").write_text("secret")
        (p / "edit/overlays/page.html").write_text("secret")
        (p / "edit/overlays/sub.svg").mkdir()
        for name in (
            "link.svg",
            ".hidden.svg",
            "page.html",
            "sub.svg",
            "none.svg",
            "",
            "..",
            "%2e%2e%2fcut.json",
            "..%2f..%2fproject.json",
            "../cut.json",
            "sun.svg%00",
            "sun.svg/",
            "%2fetc%2fhosts",
            "x" * 5000 + ".svg",
        ):
            for base in (f"{API}/media/overlays", "/api/library/logos"):
                refused(call(f"{base}/{name}"), 404, "invalid")
        for area in ("cut.json", "edit", "..", "%2e%2e", "make", ""):
            refused(call(f"{API}/media/{area}/sun.svg"), 404, "invalid")
            refused(call(f"/api/library/{area}/acme.svg"), 404, "invalid")
        (d / "away").mkdir()
        (d / "away/x.svg").write_text("secret")
        (p / "edit/overlays").rename(p / "edit/old")
        link(p / "edit/overlays", d / "away")  # the folder itself is a link
        refused(call(f"{API}/media/overlays/x.svg"), 404, "invalid")


def link(at: Path, to: Path) -> None:
    # Windows lets not everyone make one: there is nothing at that address then, which gets the
    # same answer
    with suppress(OSError):
        at.symlink_to(to, target_is_directory=to.is_dir())


def beep(f: Path) -> bytes:
    with wave.open(str(f), "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        w.writeframes(b"\0\x40\0\xc0" * 4000)
    return f.read_bytes()


def test_library_names() -> None:
    """What the library has, and the names that new files get there."""
    with studio() as (d, p, call):
        (p / "analysis").mkdir()
        (p / "analysis/sounds.json").write_text(
            json.dumps(
                {"sounds": [{"file": "pop.wav", "seconds": 0.2, "volume": -14.0, "credit": ""}]}
            )
        )
        got = {x["file"]: x for x in like("library", call("/api/library"))["files"]}
        assert got["pop.wav"] == {
            "kind": "sfx",
            "file": "pop.wav",
            "used_in": ["A reel"],
            "seconds": 0.2,
            "volume": -14.0,
        }
        assert (
            got["cat.gif"]["used_in"] == ["A reel"]
            and got["acme.svg"]["used_in"] == []
            and "seconds" not in got["ding.wav"]
        )
        lib, png = d / "library", b"\x89PNG\r\n\x1a\n rest"
        send = lambda kind, name, data: call(f"/api/library/{kind}?name={name}", "POST", data)
        new = like("library-file", send("logos", "Tide%20mark%C3%A9.SVG", SVG.encode()))
        assert new == {"kind": "logos", "file": "Tide-marke.svg", "used_in": []}, new
        assert (lib / "logos/Tide-marke.svg").read_text() == SVG
        for name, file in (
            ("..%2F..%2Fup.png", "up.png"),
            ("C%3A%5Cx%5Cwin.png", "win.png"),
            (".-dot.png", "dot.png"),
            ("a%00b.png", "a-b.png"),
        ):
            assert (
                like("library-file", send("memes", name, png))["file"] == file
                and (lib / "memes" / file).read_bytes() == png
            )
        assert like("library-file", send("sfx", "beep.wav", beep(d / "beep.wav")))["kind"] == "sfx"
        # what the web calls a picture is not what it is, and half of them are called "images"; an
        # edit finds one by its stem
        webp, jpg = b"RIFF\0\0\0\0WEBP rest", b"\xff\xd8\xff rest"
        for kind, name, data, file in (
            ("memes", "images.jpeg", jpg, "images.jpg"),
            ("memes", "images.jpg", webp, "images-2.webp"),
            ("memes", "images.jpeg", jpg, "images.jpg"),
            ("logos", "images.png", png, "images-3.png"),
            ("memes", "%E7%8C%AB.png", png, "file.png"),
            ("memes", "gif", b"GIF89a", "gif.gif"),
            ("sfx", "pop.wav", beep(d / "beep.wav"), "pop-2.wav"),
        ):
            assert (
                like("library-file", send(kind, name, data))["file"] == file
                and (lib / kind / file).read_bytes() == data
            ), (name, file)
        (lib / "logos/mine.svg").mkdir()
        link(lib / "logos/gone.svg", d / "nowhere")
        # a folder or a link is not in the page's list: nothing goes over it either (Windows goes
        # through a link that leads nowhere)
        for name in ("mine",) if os_differences.WINDOWS else ("mine", "gone"):
            assert (
                like("library-file", send("logos", f"{name}.svg", SVG.encode()))["file"]
                == f"{name}-2.svg"
            )


def test_library_refuses() -> None:
    """Nothing is left of a file that it does not take."""
    with studio() as (d, _, call):
        lib, png = d / "library", b"\x89PNG\r\n\x1a\n rest"
        send = lambda kind, name, data: call(f"/api/library/{kind}?name={name}", "POST", data)
        beep(d / "beep.wav")  # the playlists lead to it
        (lib / "logos/yours.svg").mkdir()
        locked = iter(())

        # on Windows, a new file is forbidden in a locked folder, and also where a folder has its
        # name
        def windows(f, mode="r", *more):
            if mode == "xb" and (next(locked, False) or Path(f).is_dir()):
                raise PermissionError(13, "Permission denied", str(f))
            return open(f, mode, *more)

        with mock.patch("io.open", windows):
            assert (
                like("library-file", send("logos", "yours.svg", SVG.encode()))["file"]
                == "yours-2.svg"
            )
            # it ends at the first name that is free, and does not count for ever
            was, locked = contents(d), iter([True] * 9)
            answer = send("logos", "yours.svg", SVG.encode() + b" ")
        assert refused(answer, 403, "not_readable") == TEXT["not_readable"].format(
            name=lib / "logos"
        )
        assert "a.gif does not work here. Use an MP3" in refused(
            send("sfx", "a.gif", b"GIF89a"), 400, "library_type"
        )
        page, playlist = (
            b"<html><svg xmlns='http://www.w3.org/2000/svg'/></html>",
            b"#EXTM3U\n#EXTINF:1,\n" + str(d / "beep.wav").encode(),
        )
        for kind, name, data in (
            ("memes", "page.gif", page),
            ("logos", "page.svg", page),
            ("logos", "x.png", page),
            ("sfx", "page.wav", page),
            ("sfx", "list.wav", playlist),
            ("sfx", "list.mp3", playlist),
            ("logos", "cat.gif", b"GIF89a"),
            ("memes", "x.html", page),
            ("memes", "x.svg", SVG.encode()),
            ("memes", "", b""),
        ):
            refused(send(kind, name, data), 400, "library_type")
        assert "at most 50 MB" in refused(
            send("memes", "big.gif", b"GIF89a" + b"x" * 50_000_000), 413, "too_large"
        )
        refused(send("make", "x.png", png), 404, "invalid")

        # on Windows, where a scanner of viruses does not let go of a new file. A full disk ends
        # here too
        def held(part: Path, to: Path) -> None:
            raise PermissionError(
                13, "The process cannot access the file", str(part), None, str(to)
            )

        put, library.put = library.put, held
        answer = send("logos", "late.svg", SVG.encode())
        library.put = put
        assert refused(answer, 403, "not_readable") == TEXT["not_readable"].format(
            name=lib / "logos"
        )
        assert contents(d) == was, "a refused file left something"


def test_licences() -> None:
    """What the user says of a sound, which is kept beside the reels."""
    with studio() as (d, p, call):

        def licence(file: str, **body) -> tuple[int, bytes]:
            return call(f"/api/library/sfx/{file}/credit", "PUT", body)

        like("library", licence("pop.wav", licence="credit", text=" Pop by\nX "))
        assert json.loads((d / "projects/credits.json").read_text()) == {
            "sfx/pop.wav": {"licence": "credit", "text": "Pop by X"}
        }
        for file, body, status in (
            ("none.wav", {"licence": "own", "text": ""}, 404),
            ("..%2Flogos%2Facme.svg", {"licence": "own", "text": ""}, 404),
            ("pop.wav", {"licence": "credit", "text": " "}, 400),
            ("pop.wav", {"licence": "free", "text": ""}, 400),
            ("pop.wav", {"licence": "own", "text": "x" * 301}, 400),
        ):
            refused(licence(file, **body), status, "invalid")
        like("library", licence("ding.wav", licence="own", text=""))
        # what a reel holds: the library's in another format, and one that the library has not
        for file in ("pop.mp3", "gone.wav"):
            refused(licence(file, licence="own", text=""), 404, "invalid")
            (p / "edit/sfx" / file).write_text("x")
            like("library", licence(file, licence="own", text=""))
        said = json.loads((d / "projects/credits.json").read_text())
        assert (
            said.pop("sfx/gone.wav") == said["sfx/pop.wav"] == {"licence": "own", "text": ""}
            and len(said) == 2
        )
        (d / "projects/credits.json").write_text("{broken")  # what was settled is not thrown away
        assert (
            licence("pop.wav", licence="own", text="")[0] == 500
            and (d / "projects/credits.json").read_text() == "{broken"
        )
        assert "credits.json" not in str(list((d / "library").rglob("*")))


def captions_md(d: Path) -> str:
    """What the engine itself writes of a reel whose second word is heard as another, and with
    one more word at its end.
    """
    from engine import ffmpeg
    from engine.analysis import transcribe
    from engine.video import check_captions
    from engine.video.captions import Page

    words = [
        CaptionWord(text=t, start=i, end=i + 0.5)
        for i, t in enumerate(("Hello", "harbour", "again"))
    ]
    heard = Transcript(
        model="",
        chunks=[],
        words=[
            Word(i=i, text=t, start=i, end=i + 0.5, conf=1)
            for i, t in enumerate(("Hello", "zebra", "again", "goodbye"))
        ],
    )
    with (
        mock.patch.object(transcribe, "load_recognizer", return_value="the model") as loads,
        mock.patch.object(transcribe, "transcribe", return_value=heard) as listens,
        mock.patch.object(check_captions, "models_dir", return_value=d),
        mock.patch.object(ffmpeg, "extract_audio", side_effect=lambda _, wav: beep(wav)),
    ):
        check_captions.check(
            d / "reel.mp4",
            [Page(text=w.text, start=w.start, end=w.end) for w in words],
            [(w, w.start, w.end, "G01") for w in words],
        )
    # loaded once, for the second listens too
    assert loads.call_count == 1 < listens.call_count
    assert all(listen.kwargs["loaded"] == "the model" for listen in listens.call_args_list)
    return (d / "reel.captions.md").read_text()


def test_exports() -> None:
    with studio() as (d, p, call):
        out = p / "exports"
        got = like("exports", call(f"{API}/exports"))
        assert (
            got["exports"] == []
            and got["preview"] is None
            and got["open"]
            == [{"code": "not_reviewed", "text": "2 proposals not reviewed", "stage": "creative"}]
            and got["pictures"] == ["cat.gif"]
        )
        os.environ["STAND_CAPTIONS"] = captions_md(d)
        for size in ("4k", "1080"):  # not reviewed, and it is exported all the same
            assert call(f"{API}/jobs/export", "POST", {"size": size})[0] == 202
            assert ended(call, f"{API}/jobs/export")["state"] == "done"
            time.sleep(0.02)
        (out / "reel.mp4").write_bytes(b"preview")
        (out / "reel.captions.md").write_text("of the preview before")
        os.utime(out / "reel.captions.md", (1, 1))
        (out / "reel-4k.mp4.txt").write_text("no")
        (out / "reel-4k-20260101-000000.mp4").write_text("old")
        os.utime(out / "reel-4k-20260101-000000.mp4", (1, 1))
        got = like("exports", call(f"{API}/exports"))
        assert [(x["size"], x["stale"], bool(x["srt"])) for x in got["exports"]] == [
            ("1080", False, True),
            ("4k", False, True),
            ("4k", True, False),
        ], got
        assert [x["cover"] for x in got["exports"]] == [
            got["exports"][0]["file"][:-4] + ".jpg",
            got["exports"][1]["file"][:-4] + ".jpg",
            None,
        ]
        assert call(f"{API}/exports/{got['exports'][0]['cover']}") == (200, b"still")
        assert (
            got["preview"]["file"] == "reel.mp4"
            and got["preview"]["size"] == "preview"
            and got["preview"]["captions"] is None
        )
        told = got["exports"][0]["captions"]
        assert (told["words"], told["heard"], [x["at"] for x in told["to_check"]]) == (
            3,
            2,
            [1.0, 3.0],
        ), told
        assert told["to_check"][0]["text"].startswith('"harbour": captioned') and told["to_check"][
            1
        ]["text"].startswith('heard "goodbye"')
        assert got["exports"][2]["captions"] is None
        name = got["exports"][0]["file"]
        assert call(f"{API}/exports/{name}", Range="bytes=3-5") == (206, b"\3\4\5") and call(
            f"{API}/exports/{name[:-4]}.srt"
        ) == (200, b"1")
        with answer_of(call, f"{API}/exports/{name}?download=1") as r:
            assert (
                r.headers["Content-Disposition"] == f'attachment; filename="{name}"'
                and r.headers["Content-Type"] == "video/mp4"
            )
        with answer_of(call, f"{API}/exports/{name}") as r:
            assert r.headers["Content-Disposition"] is None
        link(out / "reel-4k.mp4", d / "stand.py")
        assert not any(
            x["file"] == "reel-4k.mp4" for x in json.loads(call(f"{API}/exports")[1])["exports"]
        )
        files = contents(d)
        for bad in (
            "../x.mp4",
            "..%2Fx.mp4",
            "%2e%2e/edit/cut.json",
            "reel-4k.mp4.txt",
            "reel-4k.mp4",
            "reel-8k.mp4",
            f"{name}%0a",
            f"{name}%00",
            "reel-4k-20260101-000001.mp4",
            f"{name[:-4]}.captions.md",
            "",
        ):
            for method, more in (("GET", ""), ("DELETE", ""), ("POST", "/reveal")):
                if bad or method != "GET":  # without a name, GET is another address of the list's
                    refused(call(f"{API}/exports/{bad}{more}", method), 404, "invalid")
        assert contents(d) == files
        assert call(f"{API}/exports/{name}", "DELETE") == (204, b"")
        assert files.keys() - contents(d).keys() == {
            f"projects/a-reel/exports/{name[:-4]}{x}"
            for x in (".mp4", ".srt", ".jpg", ".captions.md")
        }


def test_cover() -> None:
    """A first one, a save, which draws, and one that cannot be drawn, which changes nothing."""
    with studio() as (d, p, call):
        at, own = f"{API}/cover", p / "cover"
        got = like("cover", call(at))
        assert (
            got["made_at"] is None
            and got["stickers"] == ["overlays/sun.svg"]
            and got["duration"] == 10
            and not own.exists()
        )
        refused(call(f"{at}/cover.jpg"), 404, "invalid")
        c = Cover(
            at=2,
            headline="HI",
            items=[CoverItem(kind="sticker", asset="overlays/sun.svg", x=0.5, y=0.5)],
        ).model_dump(mode="json")
        got = like("cover", call(at, "PUT", c))
        assert (
            got["cover"] == c and got["heights"] == [0.1] and got["made_at"] and not got["stale"]
        )
        assert (
            call(f"{at}/cover.jpg") == (200, b"\xff\xd8\xffHI")
            and like("cover", call(at))["cover"] == c
        )
        with answer_of(call, f"{at}/cover.jpg?download=1") as r:
            assert (
                r.headers["Content-Disposition"] == 'attachment; filename="a-reel-cover.jpg"'
                and r.headers["Content-Type"] == "image/jpeg"
            )
        (own / "own.svg").write_text(SVG)
        link(own / "link.svg", p / "edit/overlays/sun.svg")
        assert like("cover", call(at))["stickers"] == ["cover/own.svg", "overlays/sun.svg"]
        with answer_of(call, f"{at}/stickers/cover/own.svg") as r:
            assert "sandbox" in r.headers["Content-Security-Policy"]
        files = contents(p)
        for bad in (
            "cover/link.svg",
            "cover/cover.json",
            "cover/cover.jpg",
            "overlays/..%2Fcut.json",
            "edit/cut.json",
            "overlays/cat.gif",
        ):
            refused(call(f"{at}/stickers/{bad}"), 404, "invalid")
        assert (
            refused(call(at, "PUT", c | {"headline": "bad"}), 400, "invalid")
            == "Not saved. The cover: there is nobody."
        )
        assert (
            refused(call(at, "PUT", c | {"headline": "gone"}), 400, "invalid")
            == "Not saved. " + TEXT["cut_off"]
        )
        for bad in (
            c | {"zoom": 9},
            c | {"more": 1},
            c | {"items": [{"kind": "sticker", "asset": "../x.svg", "x": 0, "y": 0}]},
        ):
            refused(call(at, "PUT", bad), 400, "invalid")
        assert contents(p) == files
        os.utime(own / "cover.jpg", (1, 1))
        save(p / "edit/color.json", house_look())
        assert like("cover", call(at))["stale"]


def test_auto_cover() -> None:
    """Without a conversation, a plain one, each time another; with ideas of Claude's, the next of
    them. Without the cut-out where it cannot be made.
    """
    with studio() as (d, p, call):

        def auto() -> tuple[str, bool, bool]:
            got = json.loads(call(f"{API}/cover/auto", "POST")[1])
            plain = got.pop("plain")
            assert same_shape(got, fixture("cover"), "cover")
            return got["cover"]["headline"], got["cover"]["cutout"], plain

        assert [auto() for _ in range(3)] == [
            ("IDEA 1", True, True),
            ("IDEA 2", False, True),
            ("IDEA 1", True, True),
        ]
        assert (p / "cover/cover.jpg").read_bytes() == b"\xff\xd8\xffIDEA 1"
        ideas = [Cover(at=5, headline=f"CLAUDE {n}").model_dump(mode="json") for n in (1, 2)]
        # nobody waits for it: the first one is drawn at once
        cover.give(projects.place("a-reel"), ideas)
        assert (p / "cover/cover.jpg").read_bytes() == b"\xff\xd8\xffCLAUDE 1"
        assert [auto() for _ in range(2)] == [("CLAUDE 2", True, False), ("IDEA 1", True, True)]


def test_reveal() -> None:
    was = list(routes.REVEAL)
    with studio() as (d, p, call):
        (p / "exports").mkdir()
        (p / "exports/reel-4k.mp4").write_bytes(b"x")
        routes.REVEAL[:] = [
            sys.executable,
            "-c",
            f"import sys; open({str(d / 'shown')!r}, 'w').write(sys.argv[1])",
        ]
        try:
            with mock.patch.object(os_differences, "MAC", True):
                assert call(f"{API}/exports/reel-4k.mp4/reveal", "POST", b"") == (204, b"")
            assert (d / "shown").read_text() == str(p / "exports/reel-4k.mp4")
            with mock.patch.object(os_differences, "MAC", False):
                refused(call(f"{API}/exports/reel-4k.mp4/reveal", "POST", b""), 501, "invalid")
        finally:
            routes.REVEAL[:] = was


def test_open_items() -> None:
    with studio() as (d, p, call):

        def items() -> list[tuple[str, str]]:
            return [
                (x["code"], x["text"]) for x in like("exports", call(f"{API}/exports"))["open"]
            ]

        kept = [e.model_copy(update={"by": "user"}) for e in (SUN, CAT, POP)]
        put(p, *kept)
        assert items() == []
        checked(p, kept[1], left_out=[kept[0], kept[2]])
        assert items() == [
            ("left_out", '1 icon lost its moment: "sun.svg"'),
            ("left_out", '1 sound lost its moment: "pop.wav"'),
        ]
        checked(p, *kept[1:], broken=[kept[0]])
        assert items() == [("refused", 'The export will stop on "sun.svg": mend it, or remove it')]
        more = POP.model_copy(update={"event": "end"})
        # a card is one, whatever waits in it
        for entries, want in (
            ([kept[0], POP, more], "1 proposal"),
            ([SUN, SUN, POP, more], "2 proposals"),
            # the second sun is not in the edit
            ([kept[0], POP, more.model_copy(update={"nth": 2})], "2 proposals"),
        ):
            put(p, *entries)
            checked(p, *entries)
            assert items() == [("not_reviewed", f"{want} not reviewed")], items()
            assert like("project", call(API))["stages"]["creative"] == {
                "state": "attention",
                "note": f"{want[0]} to review",
            }
        checked(p, cut="another", left_out=[SUN])
        put(p, SUN, *kept[1:])
        (p / "analysis").mkdir()
        (p / "analysis/script.generated.md").write_text("Hi.")
        (d / "a-reel.mov").unlink()
        assert [c for c, _ in items()] == ["problem", "script", "not_reviewed", "check_stale"]
        assert items()[2][1] == "1 proposal not reviewed"
        put(p)  # nothing on screen: nothing to check
        assert [c for c, _ in items()] == ["problem", "script"]


def test_credits() -> None:
    with studio() as (d, p, call):
        lib = d / "library/sfx"
        for f in ("free.wav", "by.wav", "nc.wav", "mine.wav", "hum.wav"):
            (lib / f).write_text("x")
        credit = {
            "free.wav": "A by B, CC0",
            "by.wav": '"Wave" by C, CC BY 4.0',
            "nc.wav": "D by E, CC BY-NC 4.0",
            "mine.wav": "F, CC BY 3.0",
            "left.wav": "source not in the file, licence not in the file",
        }
        (p / "analysis").mkdir()
        (p / "analysis/sounds.json").write_text(
            json.dumps({"sounds": [{"file": f, "credit": c} for f, c in credit.items()]})
        )
        names = [
            "free.wav",
            "by.wav",
            "nc.wav",
            "mine.wav",
            "hum.wav",
            "bell.wav",
            "buzz.wav",
            "left.wav",
            "stray.wav",
            "by.mp3",
            "bell.wav",
        ]
        put(p, *(SoundEffect(asset=f"sfx/{n}", at=i) for i, n in enumerate(names)))
        old = p / "creative/history/20260101-000000"
        (old / "make").mkdir(parents=True)
        (old / "make/buzz.py").write_text('tone("buzz")')  # made by a run before the last
        report = Report(
            made_at="",
            minutes=1,
            summary="",
            refused=[],
            asks=[],
            warnings=[],
            replaced=0,
            kept=0,
            added=[
                Added(key="k", kind="sound", name=f"sfx/{n}", note="", made_by=None)
                for n in ("bell.wav", "hum.wav", "left.wav")
            ],
        )
        save(p / "creative/report.json", report)
        assert (
            call("/api/library/sfx/mine.wav/credit", "PUT", {"licence": "own", "text": ""})[0]
            == 200
        )
        got = [
            (c["file"], c["licence"], c["text"])
            for c in like("exports", call(f"{API}/exports"))["credits"]
        ]
        wave_by = '"Wave" by C, CC BY 4.0'
        assert got == [
            ("free.wav", "none", ""),
            ("by.wav", "credit", wave_by),
            ("nc.wav", "unknown", ""),
            ("mine.wav", "own", ""),
            ("hum.wav", "unknown", ""),
            ("bell.wav", "none", ""),
            ("buzz.wav", "none", ""),
            ("left.wav", "unknown", ""),
            ("stray.wav", "unknown", ""),
            ("by.mp3", "credit", wave_by),
        ], got
        (p / "edit/sfx").mkdir(exist_ok=True)
        # one made for the reel: the user can say otherwise
        (p / "edit/sfx/bell.wav").write_text("x")
        assert (
            call(
                "/api/library/sfx/bell.wav/credit",
                "PUT",
                {"licence": "credit", "text": "Bell by G"},
            )[0]
            == 200
        )
        assert ("bell.wav", "credit", "Bell by G") in [
            (c["file"], c["licence"], c["text"])
            for c in json.loads(call(f"{API}/exports")[1])["credits"]
        ]
        assert like("creative", call(f"{API}/creative"))["report"]["summary"] == ""


def test_single() -> None:
    """One edit in folders of its own: its 4K export and its preview, to play and to download; the
    rest is for projects.
    """
    with tempfile.TemporaryDirectory() as d, stand_in():
        d = Path(d).resolve()
        with running(single(*scratch(str(d)))) as call:
            for method, path in (
                ("GET", "creative"),
                ("PUT", "creative"),
                ("GET", "media/overlays/x.svg"),
            ):
                refused(
                    call(f"/api/projects/edit/{path}", method, b"" if method == "PUT" else None),
                    409,
                    "invalid",
                )
            assert like("exports", call("/api/projects/edit/exports"))["exports"] == []
            for f in ("reel-4k.mp4", "reel-4k.srt", "reel.mp4", "reel-1080.mp4"):
                (d / f).write_bytes(b"0123")
            got = like("exports", call("/api/projects/edit/exports"))
            assert (
                [x["file"] for x in got["exports"]] == ["reel-4k.mp4"]
                and got["preview"]["file"] == "reel.mp4"
                and got["open"] == []
            )
            with answer_of(call, "/api/projects/edit/exports/reel-4k.mp4?download=1") as r:
                assert r.read() == b"0123" and "attachment" in r.headers["Content-Disposition"]
            assert call("/api/projects/edit/exports/reel-4k.mp4", Range="bytes=1-2") == (
                206,
                b"12",
            )
            refused(call("/api/projects/edit/exports/reel-1080.mp4"), 404, "invalid")
            refused(call("/api/projects/edit/exports/reel-4k.mp4", "DELETE"), 409, "invalid")
            assert (d / "reel-4k.mp4").exists()
