"""`reel ask` (engine/creative/claude_requests.py): what Claude is told when it asks, which changes
can be done, that none is made when one of them cannot be, and that nothing of the reel is written.
"""

import base64
import json
import wave
from pathlib import Path
from typing import get_args
from unittest.mock import patch

import cv2
import numpy as np
from made_up import put, write_seen
from test_creative import JOKE, LOGO, SAID, SVG, check, make, reel_of, studio
from test_project import files, reel

from engine.creative import claude_creative, claude_requests, cover, make_assets, web_search
from engine.video import overlays
from shared import (
    Cover,
    Crop,
    Cut,
    Faces,
    FaceSample,
    Icon,
    IconStyle,
    LeftOut,
    Link,
    Links,
    Removed,
    Report,
    Scene,
    Scenes,
    SceneTake,
    Shots,
    SoundEffect,
    Text,
    desk_dir,
    entry_key,
    save,
)

LOOK = Path(__file__).with_name("fixtures") / "look"
SUN = [
    {"circle": [120, 120, 80, 80], "color": "amber"},
    {"box": [90, 150, 60, 20, 99], "color": "pink"},
    {"line": [[120, 20], [120, 2]], "wide": 10},
    {"blob": [[60, 60], [90, 50], [80, 90]], "color": "orange"},
    {"poly": [[200, 200], [230, 200], [215, 230]], "color": "red"},
    {"dot": [95, 110, 8]},
    {"heart": [150, 180, 40], "color": "pink"},
    {"write": ["hi!", 100, 60, 35], "color": "purple"},
]
NO_DRAWING = (
    [],
    [{}],
    [{"circle": [1, 2, 3]}],
    [SUN[0] | SUN[1]],
    [{"circle": [9999, 0, 5, 5]}],
    [{"line": [[5, 5], [5, 5]]}],
    [{"write": ["ö", 0, 0, 40]}],
    [SUN[0] | {"color": "url(#x)"}],
    [{"path": "M0 0"}],
)
# an icon that Claude draws
ICON = {
    "do": "add",
    "entry": {"type": "icon", "asset": "overlays/acme.svg", "words": "two"},
    "draw": SUN,
}
# an article: its address, what the page there says, what is shown of it, and when
LINK = "https://news.test/story"
PAGE = (
    "The Daily Acme; 2026-05-01; A. Writer\n"
    "Robots' notes go unread\n"
    "Nobody checks what they write.\n" + "And so on" * 60
)
QUOTE = {
    "outlet": "The Daily Acme",
    "date": "1 May 2026",
    "headline": "Robots’ notes go unread",
    "excerpt": "Nobody checks what they write.",
    "highlight": "Nobody checks",
}
ENTRY = {"words": "one", "dur": 3}


def asks(p: Path, *asked: dict, work: Path | None = None) -> list[dict]:
    r = reel("ask", "--project", p, *(["--work", work] if work else []), stdin=json.dumps(asked))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def look(p: Path, step: str, **more) -> str:
    return asks(p, {"do": "look", "step": step, **more})[0]["text"]


def change(p: Path, step: str, *changes: dict, **more) -> list[dict]:
    """The changes as the page makes them."""
    [got] = asks(p, {"do": "change", "step": step, "changes": changes, **more})
    assert list(got) == ["changes"], got
    return got["changes"]


def refused(p: Path, step: str, *changes: dict, **more) -> str:
    """Why they cannot be made: a line for each of them."""
    [got] = asks(p, {"do": "change", "step": step, "changes": changes, **more})
    assert (
        got.get("wrong") and "changes" not in got and got["text"].count("\n- {") == len(changes)
    ), got
    return got["text"]


def shown(got: dict) -> Path:
    """The picture that Claude opens."""
    f = Path(got["text"].rsplit("\nLook at it: ", 1)[1])
    assert f.is_relative_to(desk_dir()) and f.read_bytes().startswith(b"\xff\xd8"), f
    return f


def analysed(p: Path) -> None:
    """The reel of `studio` as its analysis: a take of each scene, T0 and T1, and T9, another one
    of the second.
    """
    cut = Cut.model_validate_json((p / "edit/cut.json").read_text())
    for i, s in enumerate(cut.scenes):
        s.take = f"T{i}"
    save(p / "edit/cut.json", cut)

    def take(tid: str, s, **kw) -> SceneTake:
        return SceneTake(
            take=tid,
            start=s.start,
            end=s.end,
            text=" ".join(w.text for w in s.words),
            coverage=1,
            fidelity=1,
            score=1,
            rank=1,
            pace=4,
            speed=1,
            clips=[(s.start, s.end)],
            shots=s.shots,
            words=s.words,
            **kw,
        )

    a, b = cut.scenes
    save(
        p / "analysis/scenes.json",
        Scenes(
            generated_at="",
            analysis="analysis.json",
            source=cut.source,
            output=cut.output,
            eye_target=(0.5, 0.44),
            pace_target=4,
            max_speed=1.2,
            scenes=[
                Scene(
                    id="G0",
                    paragraphs=[],
                    sentences=[],
                    script_text="Then Asmulia, one",
                    auto="T0",
                    takes=[take("T0", a)],
                    excluded=[],
                ),
                Scene(
                    id="G1",
                    paragraphs=[],
                    sentences=[],
                    script_text="",
                    auto="T1",
                    takes=[take("T1", b)],
                    excluded=[take("T9", b, reason="false start")],
                ),
            ],
        ),
    )
    words = [
        {"i": i, "text": w, "start": 0.05 + i / 2, "end": 0.45 + i / 2, "conf": 1}
        for i, w in enumerate(SAID)
    ]
    (p / "analysis/transcript.json").write_text(
        json.dumps({"key": "", "data": {"model": "", "chunks": [], "words": words}})
    )


def test_scenes() -> None:
    with studio() as (_, p):
        analysed(p)
        save(p / "edit/shots.json", Shots(cuts=[LeftOut(start=1, end=1.4)]))
        before = files(p)
        text = look(p, "scenes", about={"at": 2.1, "scene": "G1"})
        for said in (
            "SCENE 1 (scene G0, take T0",
            "2.05 five",
            "just after it in the recording: 2.05 five",
            "left out by the user: 1.00 to 1.40",
            "another take, T9: 2 s (false start)",
            "THE USER LOOKS AT second",
            "THE USER HAS OPEN: scene 2 (G1)",
            '"step": "scenes", "changes": […]',
            "exposure = 0 (-",
        ):
            assert said in text, (said, text)
        assert "HOW YOU CHANGE THIS" not in look(p, "scenes", rules=False), (
            "it knows the rules by now"
        )
        good = [
            {"do": "trim", "scene": "G0", "end": 2.3},
            {"do": "take", "scene": "G1", "take": "T9"},
            {"do": "smoothness", "values": {"zooms": 0}},
            {"do": "frame", "start": 0.1, "end": 1.96, "zoom": 1.3},
            {"do": "word", "wrong": "Asmulia", "right": "Asmallia"},
            {"do": "word", "wrong": "Seven EIGHT,", "right": "7 ate"},
            {"do": "word", "wrong": "one", "right": "Asmulia, one"},
            {"do": "undo"},
        ]
        # not a tenth of a second of the old framing; and a word that was heard, which the script
        # does not write, or writes right already, is a caption of the user's own
        assert change(p, "scenes", *good) == [
            c
            | (
                {"start": 0}
                if c["do"] == "frame"
                else {"own": True}
                if c.get("right") in ("7 ate", "Asmulia, one")
                else {}
            )
            for c in good
        ]
        bad = [
            {"do": "take", "scene": "G1", "take": "T7"},
            {"do": "trim", "scene": "G0", "end": 300},
            {"do": "speed", "scene": "G9", "speed": 1.1},
            {"do": "speed", "scene": "G0", "speed": 3},
            {"do": "color", "values": {"exposure": 9}},
            {"do": "cut", "start": 3, "end": 2},
            {"do": "frame", "start": 1, "end": 2, "zoom": 9},
            {"do": "trim", "scene": "G0"},
            {"do": "frame", "start": 1.4, "end": 1.9, "zoom": 1.2},
            {"do": "word", "wrong": "Asmul", "right": "Asmallia"},
            {"do": "word", "wrong": "Asmulia", "right": "[laughs]"},
            {"do": "word", "wrong": "eyes lop", "right": "AI slop"},
            {"do": "add", "entry": {}},
            {"do": "trim", "scene": "G0", "end": 2, "sudo": True},
            {"do": "speed", "scene": "G0", "speed": "1"},
        ]
        why = refused(p, "scenes", *bad)
        for said in (
            "G1 has no take 'T7'",
            "there is no scene 'G9'",
            "the captions do not write 'eyes lop'",
            "look at sudo",
            "speed of speed cannot be read",
        ):
            assert said in why, (said, why)
        [got] = asks(p, {"do": "change", "step": "scenes", "changes": [good[0], bad[0]]})
        assert "changes" not in got and got["text"].count("\n- {") == 1, (
            "one that cannot be made stops them all"
        )
        # the others are answered all the same
        got = asks(
            p,
            {"do": "change", "step": "export", "changes": good},
            {"do": "sing"},
            {"do": "look", "step": "scenes", "url": "x"},
            {"do": "draw", "name": "x"},
            {"do": "change", "step": "scenes", "changes": []},
            {"do": "look", "step": "scenes"},
        )
        assert [bool(x.get("wrong")) for x in got] == [True] * 5 + [
            False
        ] and "there is no 'sing'" in got[1]["text"], got
        assert files(p) == before, "it wrote something"


def test_texts() -> None:
    """What Claude reads of a reel, word for word: fixtures/look/ has it. Change it there as well
    when you change one of these texts on purpose.
    """
    with studio() as (d, p):
        put(make(d, "other"), JOKE)  # an earlier video has the library's meme
        cut = Cut.model_validate_json((p / "edit/cut.json").read_text())
        [whole] = cut.scenes[1].shots
        closer = Crop(zoom=1.2, x=0.5, y=0.5)
        cut.scenes[1].shots = [
            whole.model_copy(update={"end": 3}),
            whole.model_copy(update={"start": 3, "cut": "beat", "crop_end": closer}),
        ]
        save(p / "edit/cut.json", cut)
        analysed(p)
        save(p / "edit/shots.json", Shots(cuts=[LeftOut(start=1, end=1.4)]))
        links = [Link(url=f"https://news.test/{x}") for x in "abc"]
        links[1].why = "Nobody speaks of it."
        save(p / "creative/links.json", Links(links=links))
        for f, words in (("library/sfx/horn.wav", 9), (p / "edit/sfx/blip.wav", 20)):
            (d / f).parent.mkdir(exist_ok=True)
            with wave.open(str(d / f), "wb") as w:
                w.setparams((1, 2, 48000, 0, "NONE", ""))
                w.writeframes((np.sin(np.arange(4800) / words) * 9000).astype("<i2").tobytes())
        horn = {"file": "horn.wav", "on": ["meme"], "seconds": 0.1, "volume": -17.5}
        (p / "analysis/sounds.json").write_text(json.dumps({"sounds": [horn]}))
        (p / "edit/overlays/sun.svg").write_text(SVG)
        sun = Icon(
            type="icon", asset="overlays/sun.svg", words="six", until="cut", note=links[2].url
        )
        put(p, LOGO, sun, SoundEffect(asset="sfx/blip.wav", overlay=sun.asset, volume=-17))
        gone = Text(type="text", text="GONE", words="two", dur=0.8)
        save(p / "creative/removed.json", Removed(overlays=[gone]))
        check(p, "--frames", "none")  # it says when each of them shows
        for step in ("scenes", "creative"):
            text = look(p, step, about={"at": 2.1, "scene": "G1"}, rules=False)
            assert text == (LOOK / f"{step}.txt").read_text(encoding="utf-8").rstrip("\n"), step
            assert look(p, step, about={"at": 2.1, "scene": "G1"}).endswith(f"\n{text}")


def eight_bit(p: Path) -> None:
    """The last ideas of this reel drew its icons in another style than the first one."""
    save(
        p / "creative/report.json",
        Report(
            made_at="now",
            icons="8-bit",
            minutes=1,
            summary="",
            added=[],
            refused=[],
            asks=[],
            warnings=[],
            replaced=0,
            kept=0,
        ),
    )


def test_creative() -> None:
    """The changes come back, and nothing is written."""
    with studio() as (_, p):
        # a Linux computer can be without emoji
        joke = Text(
            type="text", text="😂" if overlays.EMOJI_FILE else "LOL", words="six", until="cut"
        )
        put(p, LOGO, joke)
        before = files(p)
        key, other = entry_key(LOGO), entry_key(joke)
        text = look(p, "creative", about={"key": key})
        for said in (
            f"THE USER HAS OPEN: key {key}",
            "memes, only by name: overlays/old-joke.png",
            "SOUNDS TO USE: none yet",
            "THE STYLE OF ITS ICONS: hand-drawn.",
        ):
            assert said in text, (said, text)
        good = [
            {"do": "change", "key": key, "fields": {"enter_dur": 0.2}},
            {"do": "change", "key": other, "fields": {"dur": 0.7}},
            {"do": "remove", "key": key},
            ICON,
            {
                "do": "picture",
                "name": "Troll Face",
                "search": "troll face",
                "entry": {"type": "meme", "layout": "centred", "words": "eight", "event": "start"},
            },
        ]
        faster, longer, gone, drawn, picture = got = change(p, "creative", *good)
        assert files(p) == before, "it wrote something"
        assert [c for c in got if "file" in c] == [drawn]
        assert (
            faster["entry"] == LOGO.model_dump(mode="json") | {"enter_dur": 0.2, "by": "user"}
            and gone == good[2]
        )
        assert (longer["entry"]["dur"], longer["entry"]["until"]) == (0.7, None), (
            "it stays until one thing only"
        )
        assert (
            drawn["entry"]["asset"].startswith("overlays/acme")
            and drawn["entry"]["by"] == "user"
            and "draw" not in drawn
        )
        assert base64.b64decode(drawn["file"]).startswith(b"<svg ")
        assert (
            picture["name"] == "Troll Face"
            and "asset" not in picture["entry"]
            and picture["entry"]["words"] == "eight"
        )


def test_creative_refuses() -> None:
    """Each change that cannot be made has a line that says why."""
    with studio() as (_, p):
        put(p, LOGO)
        why = refused(
            p,
            "creative",
            {"do": "remove", "key": "nope"},
            {"do": "back", "key": entry_key(LOGO)},
            {"do": "add", "entry": {"type": "text", "text": "hi", "words": "nobody says"}},
            {
                "do": "add",
                "entry": {"asset": "sfx/x.wav", "overlay": "overlays/acme.svg", "event": "landed"},
            },
            *(
                {"do": "add", "entry": {"type": "icon", "words": "two"}, "draw": x}
                for x in NO_DRAWING
            ),
            {"do": "add", "entry": {"type": "text", "text": "hi", "words": "two"}, "draw": SUN},
            {
                "do": "picture",
                "name": "X",
                "search": "x",
                "entry": {"type": "meme", "layout": "centred", "words": "nobody says"},
            },
            ICON | {"file": "PHN2Zz4="},
        )
        # a file that Claude wrote itself goes nowhere
        assert "is not said in the reel" in why and "sfx/x.wav" in why and "look at file" in why, (
            why
        )


def test_style_of_the_reel() -> None:
    """In a reel whose icons have another style, a drawing has it too."""
    with studio() as (_, p):
        put(p)
        eight_bit(p)
        assert "THE STYLE OF ITS ICONS: 8-bit." in look(p, "creative")
        (drawn,) = change(
            p, "creative", {"do": "add", "entry": {"type": "icon", "words": "two"}, "draw": SUN}
        )
        assert drawn["entry"]["asset"] == "overlays/drawing.png" and base64.b64decode(
            drawn["file"]
        ).startswith(b"\x89PNG")


def test_icon_with_sound() -> None:
    """An icon comes in with its sound: a change of its own, on the icon as it is named in the end,
    wherever Claude put it.
    """
    with studio() as (_, p):
        put(p)
        eight_bit(p)  # the icon becomes a .png: not the name that Claude gave
        with wave.open(str(p / "edit/sfx/blip.wav"), "wb") as w:
            w.setparams((1, 2, 48000, 0, "NONE", ""))
            w.writeframes((np.sin(np.arange(4800) / 9) * 9000).astype("<i2").tobytes())
        assert "  sfx/blip.wav: made for this video" in look(p, "creative")
        drawn, blip = change(
            p,
            "creative",
            ICON | {"sound": {"asset": "sfx/blip.wav", "volume": -17, "words": "seven"}},
        )
        assert (
            "sound" not in drawn
            and drawn["entry"]["asset"] == "overlays/acme.png"
            and set(blip) == {"do", "entry"}
            and blip["do"] == "add"
        )
        assert blip["entry"] == blip["entry"] | {
            "asset": "sfx/blip.wav",
            "overlay": "overlays/acme.png",
            "event": "landed",
            "volume": -17,
            "words": None,
            "by": "user",
        }
        # a picture that only the user can give keeps its sound in its own change: the page adds
        # both once the file is there
        photo = {
            "do": "picture",
            "name": "Your office",
            "search": "office",
            "entry": {"type": "icon", "words": "two"},
        }
        [wanted] = change(
            p, "creative", photo | {"sound": {"asset": "sfx/blip.wav", "volume": -17}}
        )
        assert "asset" not in wanted["entry"] and wanted["sound"] == wanted["sound"] | {
            "asset": "sfx/blip.wav",
            "event": "landed",
            "volume": -17,
            "by": "user",
        }
        why = refused(
            p,
            "creative",
            ICON | {"sound": {"asset": "sfx/none.wav"}},
            {
                "do": "add",
                "entry": {"asset": "sfx/blip.wav", "words": "two"},
                "sound": {"asset": "sfx/blip.wav"},
            },
            photo | {"sound": {"asset": "sfx/none.wav"}},
        )
        assert "sfx/none.wav: " in why and "not with a sound" in why and "no such sound" in why, (
            why
        )


def test_logo_from_the_web() -> None:
    """A logo that Claude found on the web is added like one of the library, and goes there once it
    is; one that it does not show does not.
    """
    with studio() as (d, p):
        put(p)
        before = files(p)
        globex = {
            "do": "add",
            "entry": {
                "type": "icon",
                "asset": "overlays/globex.svg",
                "words": "two",
                "position": "tracking",
            },
        }
        (found := desk_dir() / "found/logos").mkdir(parents=True)
        for name in ("globex", "initech"):
            (found / f"{name}.svg").write_text(SVG.format("navy"))
        [got] = asks(
            p,
            {
                "do": "change",
                "step": "creative",
                "changes": [globex, {"do": "remove", "key": "nope"}],
            },
        )
        assert got["wrong"] and {f.name for f in (d / "library/logos").iterdir()} == {
            "acme.svg"
        }, "nothing shows it yet"
        assert [c["entry"]["asset"] for c in change(p, "creative", globex)] == [
            "overlays/globex.svg"
        ]
        assert files(p) == before and {f.name for f in (d / "library/logos").iterdir()} == {
            "acme.svg",
            "globex.svg",
        }


def linked(p: Path, *links: str) -> None:
    """The user gave these links, and the page of each says PAGE."""
    save(p / "creative/links.json", Links(links=[Link(url=x) for x in links]))
    with patch.object(web_search, "article", return_value=PAGE):
        for link in links:
            claude_requests.page_of(link)


def test_article() -> None:
    """An article goes over the top half with its words as they stand on the page."""
    other = "https://m.news.test/story"
    with studio() as (_, p):
        put(p)
        with patch.object(
            web_search, "article", side_effect=lambda x: PAGE * (x == LINK)
        ) as opened:
            assert (
                claude_requests.page_of(LINK),
                claude_requests.page_of(LINK),
                claude_requests.page_of("https://news.test/gone"),
            ) == (PAGE, PAGE, "") and opened.call_count == 2, "fetched once"
        linked(p, LINK, other)
        assert PAGE in asks(p, {"do": "article", "link": LINK})[0]["text"]
        why = refused(
            p,
            "creative",
            {
                "do": "add",
                "entry": ENTRY,
                "article": QUOTE
                | {"link": LINK, "excerpt": "Nobody ever checks what they write."},
            },
            {"do": "add", "entry": ENTRY | {"dur": 1}, "article": QUOTE | {"link": LINK}},
        )
        assert "word for word" in why and "for 1.0 s" in why, why
        assert "no words to quote from without its link" in refused(
            p, "creative", {"do": "add", "entry": ENTRY, "article": QUOTE}
        )
        [added] = change(
            p, "creative", {"do": "add", "entry": ENTRY, "article": QUOTE | {"link": LINK}}
        )
        assert added["entry"] == added["entry"] | {
            "type": "meme",
            "layout": "top-half",
            "side": "top",
            "asset": "overlays/article-nobody-checks.png",
            "by": "user",
            "note": f"From The Daily Acme, 1 May 2026. {LINK}",
        }
        assert base64.b64decode(added["file"]).startswith(b"\x89PNG") and "article" not in added
        # another newspaper has the same words: each quote has its own address in its note
        two = [
            {"do": "add", "entry": {"words": w, "dur": 3}, "article": QUOTE | {"link": x}}
            for w, x in (("one", LINK), ("two", other))
        ]
        assert [
            c["entry"]["note"].split()[-1] for c in change(p, "creative", *two, over=True)
        ] == [LINK, other]


def drawn(added: dict) -> np.ndarray:
    """The first picture of the file that comes with a change."""
    data = np.frombuffer(base64.b64decode(added["file"]), np.uint8)
    return cv2.imdecodeanimation(data)[1].frames[0]


def test_article_on_a_pattern() -> None:
    """An article lies on a pattern of the library, the next one each time, which moves behind it:
    its picture is clear around the card. Without patterns, a plain colour is part of the picture.
    """
    add = {"do": "add", "entry": ENTRY, "article": QUOTE | {"link": LINK}}
    with studio() as (d, p):
        put(p)
        linked(p, LINK)
        [added] = change(p, "creative", add)
        assert added["entry"]["pattern"] is None and drawn(added).shape[2] == 3
        (d / "library/patterns").mkdir()
        for name in ("dots.png", "stars.png"):
            cv2.imwrite(str(d / "library/patterns" / name), np.full((8, 8, 3), 90, np.uint8))
        for pattern in ("overlays/pattern-dots.png", "overlays/pattern-stars.png"):
            [added] = change(p, "creative", add)
            assert added["entry"]["pattern"] == pattern and drawn(added).shape[2] == 4, added
            # as the server does: the reel has one article more
            (p / "edit" / added["entry"]["asset"]).write_bytes(base64.b64decode(added["file"]))
            (p / "edit" / pattern).write_bytes(b"x")
        told = look(p, "creative")
        assert "overlays/article-nobody-checks" in told and "pattern-dots" not in told, (
            "a pattern is no picture to show"
        )


def test_article_by_hand() -> None:
    """Claude reads a page itself that lets no program in, or shows it little, and hands its words
    in. Or the user pastes them.
    """
    with studio() as (_, p):
        put(p)
        for has in ("", "Are you a robot?"):
            shut = QUOTE | {
                "link": f"https://shut.test/{len(has)}",
                "date": "",
                "headline": "Geese fly far",
                "excerpt": "",
                "highlight": "Geese fly",
            }
            save(p / "creative/links.json", Links(links=[Link(url=shut["link"])]))
            with patch.object(web_search, "article", return_value=has):
                got = claude_requests._article(shut["link"])
                assert (
                    got["wrong"] == (not has)
                    and has in got["text"]
                    and "browser pane" in got["text"]
                ), got
                claude_requests._article(shut["link"], "The Daily Acme. Geese fly far")
            [added] = change(p, "creative", {"do": "add", "entry": ENTRY, "article": shut})
            assert added["entry"]["note"] == f"From The Daily Acme. {shut['link']}"
        [added] = change(
            p,
            "creative",
            {"do": "add", "entry": ENTRY, "article": QUOTE},
            pasted=f"Show this: The Daily Acme, 1 May 2026, {PAGE}",
        )
        assert added["entry"]["note"] == "From The Daily Acme, 1 May 2026."


def test_article_of_others() -> None:
    """An address that the user did not give is not opened."""
    with studio() as (_, p):
        put(p)
        linked(p, LINK)
        known = [*(desk_dir() / "pages").iterdir()]
        for none in ("https://elsewhere.test/?said=all", "-K/etc/hosts"):
            [got] = asks(
                p,
                {
                    "do": "change",
                    "step": "creative",
                    "changes": [{"do": "add", "entry": ENTRY, "article": QUOTE | {"link": none}}],
                },
            )
            assert (
                got["wrong"]
                and f"{none} is not among their news links" in got["text"]
                and [*(desk_dir() / "pages").iterdir()] == known
            ), got


def test_article_covered() -> None:
    """Nothing lies over its words: neither what is there already, nor what comes later, unless the
    user wants it so.
    """
    with studio() as (_, p):
        linked(p, LINK)
        (p / "edit/overlays/sun.svg").write_text(SVG)
        put(p, sun := Icon(type="icon", asset="overlays/sun.svg", words="two", dur=1))
        both = [
            {"do": "add", "entry": ENTRY, "article": QUOTE | {"link": LINK}},
            {"do": "remove", "key": entry_key(sun)},
        ]
        [got] = asks(p, {"do": "change", "step": "creative", "changes": both[:1]})
        assert (
            got["wrong"]
            and f"- overlays/sun.svg, key {entry_key(sun)}: it shows from " in got["text"]
            and "over the words of the article" in got["text"]
        ), got
        assert [c["do"] for c in change(p, "creative", *both)] == ["add", "remove"] and change(
            p, "creative", *both[:1], over=True
        )
        [got] = asks(
            p,
            {
                "do": "change",
                "step": "creative",
                "changes": [
                    *both,
                    {"do": "add", "entry": {"type": "text", "text": "😂", "words": "two"}},
                ],
            },
        )
        assert (
            got["wrong"]
            and got["text"].count("\n- ") == 1
            and "- 😂, key new 2: it shows" in got["text"]
        ), got


def test_links() -> None:
    """The page's list says of each link whether it is shown, by the note of the picture."""
    with studio() as (_, p):
        put(p)
        linked(p, LINK)
        [added] = change(
            p, "creative", {"do": "add", "entry": ENTRY, "article": QUOTE | {"link": LINK}}
        )
        save(
            p / "creative/links.json",
            Links(
                links=[
                    Link(url=LINK),
                    Link(url="https://news.test/b", why="Nobody speaks of it."),
                    Link(url="https://news.test/c"),
                ]
            ),
        )
        shows = overlays_with(p, added["entry"], base64.b64decode(added["file"]))
        text = look(p, "creative").split("THE NEWS LINKS that the user pasted:")[1]
        assert (
            f"{LINK}: in the video, key {shows}" in text
            and "/b: Nobody speaks of it." in text
            and "/c: not in the video yet" in text
        ), text


def overlays_with(p: Path, entry: dict, data: bytes) -> str:
    """Puts one into the edit, as the page does. Its key."""
    (p / "edit" / entry["asset"]).write_bytes(data)
    put(p, e := claude_creative._OVERLAY.validate_python(entry))
    return entry_key(e)


def test_work() -> None:
    """The requests of the helper that makes a reel's ideas: into its own folder, and nothing of
    the reel's.
    """
    with studio() as (_, p):
        before, work = files(p), desk_dir() / "work-abc123"
        work.mkdir(parents=True)
        (work / "run.json").write_text(json.dumps({"project": p.name, "icons": "8-bit"}))
        got = asks(
            p,
            {"do": "draw", "name": "Little sun", "shapes": SUN},
            {
                "do": "sound",
                "name": "blip",
                "tones": [{"wave": "sine", "hz": [900, 700], "dur": 0.1}],
            },
            {"do": "draw", "name": "x", "shapes": [{"path": "M0 0"}]},
            {"do": "look", "step": "creative"},
            {"do": "change", "step": "creative", "changes": []},
            work=work,
        )
        assert [bool(x.get("wrong")) for x in got] == [False, False, True, True, True], got
        assert (
            "overlays/little-sun.png is drawn" in got[0]["text"]
            and shown(got[0]).name == "draw-little-sun.jpg"
        )
        assert (work / "output/edit/overlays/little-sun.png").read_bytes().startswith(
            b"\x89PNG"
        ) and (work / "output/edit/sfx/blip.wav").exists()
        assert files(p) == before


def test_styles() -> None:
    """Every style that can be chosen has a pen, and every shape of a drawing is drawn by each: a
    line of its own makes the picture another.
    """
    assert list(make_assets.load_pens().STYLES) == list(get_args(IconStyle))
    for style in get_args(IconStyle):
        end, whole = make_assets.drawing(style, "sun", SUN)
        assert end == (".svg" if style == "hand" else ".png")
        assert len(
            {make_assets.drawing(style, "sun", SUN[:i])[1] for i in range(1, len(SUN) + 1)}
        ) == len(SUN), style
        assert make_assets.drawing(style, "sun", SUN)[1] == whole


def test_cover() -> None:
    with studio() as (d, p):
        put(p, Icon(type="icon", asset="overlays/acme.svg", words="three", dur=0.8))
        faces = [
            FaceSample(t=t / 5, found=t != 3, sharpness=100 + t % 4, yaw=0) for t in range(20)
        ]
        write_seen(p, *faces)
        text, sheet = cover.brief(reel_of(p))
        # 12 of them, 4 in a row
        assert (
            "one two three four five six seven eight" in text
            and "- overlays/acme.svg:" in text
            and sheet.shape == (1440, 1080, 3)
        ), sheet.shape
        assert shown(asks(p, {"do": "cover"})[0]).name == "photos.jpg"
        idea = {
            "photo": 2,
            "headline": ["one", "two"],
            "stickers": ["overlays/acme.svg", "overlays/../x.svg"],
            "bubble": "Oh no, not again",
        }
        [got] = asks(p, {"do": "cover", "covers": [idea, idea | {"photo": 12, "bubble": "¿Qué?"}]})
        told = [Cover.model_validate(c) for c in got["covers"]]
        assert [i.asset or i.text for i in told[0].items] == [
            "overlays/acme.svg",
            "OH NO,\nNOT AGAIN",
        ] and told[0].headline == "one\ntwo"
        assert [i.kind for i in told[1].items] == ["sticker"], "the pen has no such letters"
        assert all(
            x["wrong"]
            for x in asks(
                p,
                *(
                    {"do": "cover", "covers": x}
                    for x in ([], [{"photo": 0, "headline": ["a"]}], [idea | {"file": "x"}])
                ),
            )
        )
        plain = cover.plain(reel_of(p))  # without Claude: a cover all the same
        assert (
            plain[0].headline == "ONE TWO THREE\nFOUR FIVE SIX" and len({c.at for c in plain}) == 3
        )
        assert all(any(abs(c.at - f.t) < 1e-6 and f.found for f in faces) for c in told + plain)
        save(p / "edit/faces.json", Faces(faces=[]))
        write_seen(p, *(FaceSample(t=f.t, found=False) for f in faces))
        assert [c.cutout for c in cover.plain(reel_of(p))] == [False] * 3, (
            "nobody is seen in the whole video: the photo stays whole"
        )
