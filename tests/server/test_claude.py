"""Checks of what goes between the page and the Claude of the conversation that opened it
(server/claude.py, tell.py), with stand-ins for the engine and for the page: who hears what,
that nothing is lost or done twice, and what Claude is told when nobody is there.
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, redirect_stdout, suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from pathlib import Path
from unittest import mock

from made_up import put
from test_ideas import API, SUN, contents, studio
from test_jobs import ended, stand_in, until
from test_projects import NEW
from test_routes import like, refused, running

from server import claude, cover
from server import tell as command
from server.errors import TEXT
from shared import ROOT, Cover, desk_dir, os_differences

NEWS = [f"https://news.test/{x}" for x in "abc"]


@contextmanager
def empty():
    """No reel yet, and an engine that makes one."""
    with stand_in() as d, running() as call:
        (d / "stand.py").write_text(NEW)
        yield d, None, call


@contextmanager
def desk(reels=studio):
    """The reel of test_ideas.studio, and what stands between it and Claude as it is when the
    editor opens, but quicker.
    """
    for kept in (
        claude._pages,
        claude._answers,
        claude._ears,
        claude._told,
        claude._news,
        cover.wanted,
    ):
        kept.clear()
    with (
        reels() as (d, p, call),
        mock.patch.multiple(
            claude, HOLD_S=0.6, AWAY_S=0.4, LOOK_S=1.5, MAKE_S=1.5, _spoke=float("-inf")
        ),
    ):
        claude.open_desk(call.port)
        yield d, p, call


class Tab:
    """A page that is open: it asks what to do, and says what came of it, as claude.ts does."""

    def __init__(self, call, name: str = "tab", used: float = 1, **said):
        self.told, self.here, self.name = [], True, name
        self.at = {
            "reel": "a-reel",
            "stage": "creative",
            "about": {"at": 2.5, "scene": None, "key": None},
        } | said

        def ask() -> None:
            said = None
            while self.here:
                told = json.loads(
                    call("/api/page", "POST", {"page": name, "used": used, "said": said})[1]
                )
                said = None
                if told:
                    self.told.append(told)
                    said = {"id": told["id"], **self.at}

        self.it = threading.Thread(target=ask, daemon=True)

    def __enter__(self) -> "Tab":
        self.it.start()
        until(lambda: (seat := claude._pages.get(self.name)) and seat.here)
        return self

    def __exit__(self, *_: object) -> None:
        self.here = False
        self.it.join()

    def did(self) -> list[str]:
        return [x["do"] for x in self.told]


def tell(call, word: str, asked: object = None, code: int = 200, **more) -> str:
    status, answer = call(f"/api/claude/{word}", "POST", {"asked": asked} | more)
    assert status == code, answer
    return json.loads(answer)["text" if code == 200 else "error"]


def beside(what):
    """Does it at the same time, and gives what waits for the answer."""
    got = []
    threading.Thread(target=lambda: got.append(what()), daemon=True).start()
    return lambda: until(lambda: got)[0]


def ear(call, since: float):
    """`tell wait` in a conversation: it asks anew until it hears something."""

    def hear() -> str:
        while not (text := tell(call, "wait", since=since)):
            pass
        return text

    got = beside(hear)
    until(lambda: since in claude._ears)
    return got


def engine(d: Path) -> list[list]:
    """What the engine was asked, each time."""
    return (
        [json.loads(x) for x in (d / "asked").read_text().splitlines()]
        if (d / "asked").exists()
        else []
    )


def test_look() -> None:
    with desk() as (d, p, call):
        url = f"http://127.0.0.1:{call.port}/"
        assert tell(call, "look", code=409) == TEXT["no_page_open"].format(url=url)
        with Tab(call) as tab:
            text = tell(call, "look")
            assert (
                text.startswith('The page shows their video "A reel", at the step Creative.\n')
                and "\n\nThis is look." in text
                and "Nobody hears the page now" in text
            ), text
            assert engine(d) == [
                [
                    ["--project", str(p)],
                    [{"do": "look", "step": "creative", "about": tab.at["about"], "rules": True}],
                ]
            ] and tab.did() == ["look"]
            # of two, the one that the user touched last
            with Tab(call, "newer", used=2, reel=None, stage="analysis") as newer:
                assert "The user has no video open" in tell(call, "look") and (
                    tab.did(),
                    newer.did(),
                ) == (["look"], ["look"])
            time.sleep(0.5)  # it is closed: the other one is meant again
            tab.at["stage"] = "export"
            assert "button Export video" in tell(call, "look") and len(engine(d)) == 1
            # another step than the one that shows
            assert "This is look." in tell(
                call, "wish", {"do": "look", "step": "scenes", "rules": False}
            )
            assert engine(d)[1][1] == [
                {"do": "look", "step": "scenes", "about": {}, "rules": False}
            ]
        refused(call("/api/claude/sing", "POST", {}), 404, "invalid")


def test_lost() -> None:
    """What a page was told and did not hear, it is told again; and of one that says nothing,
    Claude hears.
    """
    with desk() as (_, _, call):

        def ask(said=None) -> dict:
            return json.loads(
                call("/api/page", "POST", {"page": "tab", "used": 1, "said": said})[1]
            )

        first = beside(ask)
        until(lambda: claude._pages)
        text = beside(lambda: tell(call, "look"))
        told = first()  # here it is lost, as the page was asleep
        assert told["do"] == "look" and ask() == told
        assert (
            ask({"id": told["id"], "reel": None, "stage": "analysis"}) == {}
            and "no video open" in text()
        )
        late = beside(ask)
        until(lambda: claude._front())
        assert tell(call, "look", code=504) == TEXT["page_silent"] and late()["do"] == "look"
        assert ask({"id": "of another start", "reel": None, "stage": "analysis"}) == {}
        for wrong in (
            {},
            {"page": "x"},
            {"page": "x", "used": "y"},
            {"page": "x", "used": 1, "more": 1},
        ):
            refused(call("/api/page", "POST", wrong), 400, "invalid")


def test_wish() -> None:
    with desk() as (d, p, call), Tab(call) as tab:

        def drawn(asset: str) -> dict:
            entry = SUN.model_dump(mode="json") | {"asset": asset}
            return {
                "do": "change",
                "step": "creative",
                "changes": [],
                "answer": {"changes": [{"do": "add", "entry": entry, "file": "iVBORw0K/w=="}]},
            }

        assert "Done. The page shows it." in tell(call, "wish", drawn("overlays/new.png"))
        *_, done = tab.told
        assert (
            tab.did() == ["look", "make"]
            and (done["reel"], done["stage"]) == ("a-reel", "creative")
            and "file" not in done["changes"][0]
        )
        assert (p / "edit/overlays/new.png").read_bytes() == b"\x89PNG\r\n\xff" and engine(d)[-1][
            1
        ][0]["about"] == tab.at["about"]
        files = contents(p)
        for asset in ("overlays/../cut.svg", "../x.svg", "sfx/x.svg", "overlays/x.html"):
            assert "could not be used" in tell(call, "wish", drawn(asset)), asset
        assert "did not work" in tell(call, "wish", drawn("overlays/new.png")), (
            "never over another"
        )
        assert contents(p) == files and tab.did().count("make") == 1
        tab.at["wrong"] = "That step takes no changes now."
        assert "could not do all of it: That step" in tell(call, "wish", drawn("overlays/two.png"))
        del tab.at["wrong"]
        assert "Nothing was changed" in tell(
            call,
            "wish",
            {
                "do": "change",
                "step": "scenes",
                "changes": [],
                "answer": {"wrong": True, "text": "Nothing was changed."},
            },
        )
        assert "another video" in tell(
            call, "wish", {"do": "change", "reel": "older", "step": "scenes", "changes": []}
        )
        # those that need nothing of the page go to the engine together, and one that fails
        # leaves the others alone
        n = len(engine(d))
        text = tell(
            call,
            "wish",
            [
                {"do": "find", "words": "a"},
                {"do": "take", "number": 1},
                {"do": "leave"},
                {"do": "find", "words": "break"},
                {"do": "article", "link": "www.news.test"},
                {"do": "article", "link": NEWS[0]},
            ],
        )
        assert [[q["do"] for q in asked] for _, asked in engine(d)[n:]] == [
            ["find", "take"],
            ["find"],
            ["article"],
        ]
        assert text.startswith(
            "1. This is find.\n"
            "\n"
            "2. This is take.\n"
            "\n"
            "3. That did not work: it needs 'link'.\n"
            "\n"
            "4. it broke\n"
            "\n"
            "5. That did not work: "
        ), text
        assert "\n\n6. This is article." in text, text
        with mock.patch.object(claude, "ASK_S", 0.01):  # no program starts so fast
            assert tell(call, "wish", [{"do": "find", "words": "a"}, {"do": "leave"}]).startswith(
                f"1. {TEXT['too_slow']}\n\n2. That did not work: it needs 'link'."
            )
        assert like("links", call(f"{API}/links"))["links"] == [{"url": NEWS[0], "why": None}], (
            "a link that they gave Claude is on their list"
        )
        tell(call, "wish", {"do": "leave", "link": NEWS[0], "why": "Nobody speaks of it."})
        assert (
            like("links", call(f"{API}/links"))["links"]
            == [{"url": NEWS[0], "why": "Nobody speaks of it."}]
            and tab.did()[-1] == "reload"
        )
        call(
            f"{API}/links",
            "PUT",
            {"links": [{"url": f"https://news.test/{n}"} for n in range(12)]},
        )
        assert "their list has 12 links already" in tell(
            call, "wish", {"do": "article", "link": NEWS[0]}
        )
        for wrong in (None, [], {}, "x", [{"do": 1}]):
            tell(call, "wish", wrong, code=400)
        assert call(f"{API}/jobs/analyze", "POST")[0] == 202
        assert "takes no changes until it is done" in tell(
            call, "wish", {"do": "change", "step": "scenes", "changes": []}
        )
        assert "The analysis is at work for it" in tell(call, "look")
        call(f"{API}/jobs/analyze", "DELETE")
        old = {"project": "a-reel", "kind": "sfx"}  # of an earlier version
        with mock.patch.object(claude.jobs, "running", return_value=old):
            assert "A job is at work for it" in tell(call, "look")


def test_video() -> None:
    """One that they name in the conversation goes in as if they had dropped it into the page."""
    with desk(empty) as (d, _, call), Tab(call, reel=None, stage="analysis") as tab:
        assert '{"do": "video", "file": "/its/whole/path.mov"}' in tell(call, "look")
        (mine := d / "My talk é.mov").write_bytes(b"fine")
        (words := d / "text.txt").write_bytes("The caf\u00e9.".encode("cp1252"))
        # one job at a time: the page waits
        with mock.patch.object(claude.jobs, "running", return_value={"name": "The other"}):
            text = tell(call, "wish", {"do": "video", "file": str(mine), "script": str(words)})
        assert text.startswith(
            'It is in, as "My talk é". The page finds its best takes when the work on "The '
            'other" is done, '
        ) and (tab.told[-1]["do"], tab.told[-1]["stage"]) == ("open", "analysis"), text
        new = json.loads(call(f"/api/projects/{tab.told[-1]['reel']}")[1])
        assert new["name"] == "My talk é" and mine.read_bytes() == b"fine", (
            "theirs stays where it is"
        )
        assert (d / "projects/a-reel/script.md").read_text() == "The café."
        assert "did not work" in tell(
            call, "wish", {"do": "video", "file": str(d / "none.mov")}
        ) and "not a video" in tell(call, "wish", {"do": "video", "file": str(words)})
        # one that does not become a reel leaves no copy
        copies = lambda: [f.name for f in (d / "input").iterdir()]
        assert copies() == ["My-talk-e"], copies()
        words.write_text("bad_script")
        (d / "text.docx").write_bytes(b"PK")
        for script, why in (
            (d / "gone.txt", "did not work"),
            (d / "text.docx", "is not a .md"),
            (words, "no spoken words in text.txt"),
        ):
            text = tell(call, "wish", {"do": "video", "file": str(mine), "script": str(script)})
            assert why in text and copies() == ["My-talk-e"], (text, copies())
        mine.write_bytes(b"no_picture")
        assert tell(call, "wish", {"do": "video", "file": str(mine)}).startswith(
            "no_picture of"
        ) and copies() == ["My-talk-e"]


def test_video_unseen() -> None:
    """The page is closed while the video is copied: it is in all the same, and Claude does not
    hear that it is to ask again.
    """
    with desk(empty) as (d, _, call), Tab(call, reel=None, stage="analysis") as tab:
        (d / "talk.mov").write_bytes(b"fine")
        make = claude.projects.create

        def create(new):
            tab.here = False
            until(lambda: not claude._front() and not claude._pages)
            return make(new)

        with mock.patch.object(claude.projects, "create", create):
            text = tell(call, "wish", {"do": "video", "file": str(d / "talk.mov")})
        assert (
            text.startswith('It is in, as "talk". The page did not go there')
            and "ask again" not in text
        ), text


def test_start() -> None:
    """What the page's own buttons begin, Claude can too, when the user asks for it here."""
    with desk() as (_, _, call), Tab(call, stage="scenes") as tab:
        os.environ["STAND"] = "long"
        call(f"{API}/jobs/check", "POST")  # the page's own, for its preview: nobody waits for it
        os.environ["STAND"] = "ok"
        assert "has begun" in tell(call, "wish", {"do": "start", "job": "export"}) and (
            tab.told[-1]["do"],
            tab.told[-1]["stage"],
        ) == ("open", "export")
        assert "One job at a time" in tell(
            call, "wish", {"do": "start", "job": "creative", "icons": "hand"}
        )
        assert ended(call, f"{API}/jobs/export")["options"] == {"size": "4k"}
        for wrong, why in (
            ({"job": "models"}, '"job" is one of: export, creative.'),
            ({"job": "creative", "icons": "clay"}, "clay"),
            ({}, "it needs 'job'"),
        ):
            assert (
                "That did not work" in (text := tell(call, "wish", {"do": "start", **wrong}))
                and why in text
            ), text
        os.environ["STAND"] = "ideas"
        assert "`tell wait` says" in tell(
            call, "wish", {"do": "start", "job": "creative", "icons": "8-bit"}
        )
        assert json.loads(call(f"{API}/jobs")[1])["jobs"]["creative"]["options"] == {
            "icons": "8-bit"
        }
        call(f"{API}/jobs/creative", "DELETE")


def test_wait() -> None:
    """What wakes the conversation: once each, and of two conversations the newer one."""
    with desk() as (d, p, call):
        text = tell(call, "wait", since=1, early=True)
        assert (
            f"at http://127.0.0.1:{call.port}/, and no page shows it yet" in text
            and text.endswith("it hears what the page wants next.")
        ), text
        with Tab(call) as tab, mock.patch.object(claude, "AGAIN_S", 1):
            older, newer = ear(call, 1), ear(call, 2)
            until(lambda: json.loads(call(f"{API}/jobs")[1])["claude"])
            until(lambda: "Nobody hears" not in tell(call, "look"))
            claude._spoke = float("-inf")
            # the ideas
            os.environ["STAND"] = "ideas"
            assert call(f"{API}/jobs/creative", "POST")[0] == 202
            text = newer()
            # the plugin's own helper, which the words name
            who = (ROOT / "agents/ideas.md").read_text()
            assert "as this-must-be-the-reel:ideas " in text and who.startswith(
                "---\nname: ideas\n"
            ), text
            assert (
                'video "A reel"' in text
                and f"into {desk_dir()}/ideas.json" in text
                and "`tell ideas`" in text
                and "`tell wait` again" in text
            ), text
            assert "Claude's ideas" not in text and older() == text, (
                "nobody came to it, and the older one hears it now"
            )
            assert not claude.listening() and json.loads(call(f"{API}/jobs")[1])["claude"], (
                "it is at work on it, so the page asks for nothing"
            )
            # nothing came of it: the page says what to write
            until(lambda: not json.loads(call(f"{API}/jobs")[1])["claude"])
            assert tell(call, "ideas", {"do": "begin"}) == "Begin like this."
            again = ear(call, 3)
            time.sleep(1.2)
            assert 3 in claude._ears, "somebody is at work: it is not said again"
            call(f"{API}/jobs/creative", "DELETE")
            # the news: those without a place yet, once
            put(p, SUN.model_copy(update={"note": f"From The Daily Acme. {NEWS[0]}"}))
            wanted = lambda: like("jobs", call(f"{API}/jobs"))["news"]
            assert like(
                "links",
                call(f"{API}/links", "PUT", {"links": [{"url": x} for x in (*NEWS, NEWS[1])]}),
            ) == {"links": [{"url": x, "why": None} for x in NEWS]}
            assert (
                3 in claude._ears
                and not wanted()
                and call(f"{API}/links/show", "POST")[0] == 200
                and wanted() == NEWS[1:]
            )
            text = again()
            assert (
                f"- {NEWS[1]}\n- {NEWS[2]}\n" in text
                and NEWS[0] not in text
                and '"reel": "a-reel"' in text
            ), text
            assert text.partition("\n\nThen run")[0] in tell(call, "look"), (
                "nobody heard it: the user asks for it in the conversation"
            )
            assert call(f"{API}/links/show", "POST")[0] == 200 and len(claude._news) == 1
            since, again = [*claude._news.values()], ear(call, 3.5)
            # Claude waits for the user, who looks for an article's words: nothing rings, and the
            # page has its button again
            until(lambda: not wanted())
            assert (
                3.5 in claude._ears
                and call(f"{API}/links/show", "POST")[0] == 200
                and wanted()
                and [*claude._news.values()] != since
            )
            assert f"- {NEWS[1]}\n- {NEWS[2]}\n" in again(), "pressed again, it is wanted again"
            more = "https://news.test/more"
            call(f"{API}/links", "PUT", {"links": [{"url": x} for x in (*NEWS, more)]})
            assert wanted() == NEWS[1:], (
                "Claude did not hear of the new one, and the page does not say so"
            )
            again = ear(call, 3.7)
            assert (
                call(f"{API}/links/show", "POST")[0] == 200
                and wanted() == [*NEWS[1:], more]
                and f"- {NEWS[2]}\n- {more}\n" in again()
            )
            for x in (*NEWS[1:], more):
                tell(call, "wish", {"do": "leave", "link": x, "why": "No."})
            claude._spoke = float("-inf")
            assert not wanted()
            assert (
                like(
                    "links",
                    call(
                        f"{API}/links",
                        "PUT",
                        {"links": [{"url": x} for x in (NEWS[1], "https://news.test/d")]},
                    ),
                )
                == {
                    "links": [
                        {"url": NEWS[1], "why": "No."},
                        {"url": "https://news.test/d", "why": None},
                    ]
                }
                and not wanted()
            ), "one more does not ring by itself"
            # a cover: the page's request waits for it
            hears = ear(call, 4)
            made = beside(lambda: json.loads(call(f"{API}/cover/auto", "POST")[1]))
            assert '{"do": "cover", "reel": "a-reel"}' in hears()
            ideas = [Cover(at=n, headline=f"CLAUDE {n}").model_dump(mode="json") for n in (1, 2)]
            assert "the page shows it" in tell(
                call, "wish", {"do": "cover", "covers": [], "answer": {"covers": ideas}}
            )
            assert (made()["cover"]["headline"], made()["plain"], tab.did()[-1]) == (
                "CLAUDE 1",
                False,
                "reload",
            )
        for wrong in (
            [{"url": "ftp://x"}],
            [{"url": "https://a b"}],
            [{"url": f"https://x.test/{i}"} for i in range(13)],
        ):
            refused(call(f"{API}/links", "PUT", {"links": wrong}), 400, "invalid")


def test_news_links_at_once() -> None:
    """The user and Claude change the list in the same moment, and nothing of either is lost."""
    with desk() as (_, _, call), Tab(call):
        one, two = [{"url": x} for x in NEWS[:2]]
        call(f"{API}/links", "PUT", {"links": [one]})
        now, both = claude.links, threading.Barrier(2)

        def slowly(place):
            found = now(place)
            with suppress(threading.BrokenBarrierError):
                both.wait(0.5)  # for the other to read it too, before this one saves
            return found

        with mock.patch.object(claude, "links", slowly):
            leaves = {"do": "leave", "link": NEWS[0], "why": "No."}
            said = beside(lambda: tell(call, "wish", leaves))
            until(lambda: both.n_waiting)
            call(f"{API}/links", "PUT", {"links": [one, two]})
            said()
        assert like("links", call(f"{API}/links"))["links"] == [
            one | {"why": "No."},
            two | {"why": None},
        ]


def test_ideas() -> None:
    """The helper of the conversation, from the first request to the last."""
    with desk() as (d, p, call):
        assert "Nobody waits for ideas" in tell(call, "ideas", {"do": "begin"})
        os.environ["STAND"] = "ideas"
        assert call(f"{API}/jobs/creative", "POST")[0] == 202
        until(lambda: (desk_dir() / "work-abc123/begin.md").exists())
        with Tab(call):
            assert (
                "is at work for it" in (text := tell(call, "look"))
                and "start it now with the Agent tool" in text
            ), text

        def ask(*asked: dict, run: str = "work-abc123") -> str:
            return tell(call, "ideas", {"run": run, "ask": list(asked)})

        assert tell(
            call, "ideas", {"do": "begin"}
        ) == "Begin like this." and "Another helper" in tell(call, "ideas", {"do": "begin"})
        assert ask({"do": "find"}, run="work-000000") == claude.STOPPED
        text = ask(
            {"do": "find", "words": "dog"},
            {"do": "change"},
            {"do": "article", "link": NEWS[0]},
            {"do": "draw", "name": "mug"},
        )
        assert text == (
            "1. This is find.\n"
            "\n"
            "2. There is no 'change' to ask for here.\n"
            "\n"
            "3. Only the links of the owner's list are opened here.\n"
            "\n"
            "4. This is draw."
        ), text
        assert engine(d)[-1] == [
            ["--project", str(p), "--work", str(desk_dir() / "work-abc123")],
            [{"do": "draw", "name": "mug"}],
        ]
        call(f"{API}/links", "PUT", {"links": [{"url": NEWS[0]}]})
        assert (
            ask({"do": "article", "link": NEWS[0]}, {"do": "leave", "link": NEWS[0], "why": "No."})
            == "1. This is article.\n\n2. It is noted."
        )
        assert (
            ask({"do": "leave", "link": NEWS[1], "why": "No."})
            == "Only the links of the owner's list are opened here."
            and len(like("links", call(f"{API}/links"))["links"]) == 1
        )
        assert (
            ask({"do": "article", "link": NEWS[0]}, {"do": "leave", "link": NEWS[0]})
            == "1. This is article.\n\n2. That did not work: it needs 'why'."
        )
        look = lambda: claude._look(
            claude.projects.place("a-reel"), "", {"stage": "export", "about": {}}
        )
        assert "no sign" not in look()
        os.utime(desk_dir() / "work-abc123/sign", (now := time.time(), now - 7.1 * 60))
        assert "no sign for 7 minutes" in look() and "start no other" in look()
        assert (
            ask({"do": "done", "summary": "Ten ideas."}) == "Mend it."
            and ask({"do": "done"}) == "It is in."
        )
        assert json.loads((desk_dir() / "work-abc123/in-0.json").read_text()) == {
            "summary": "Ten ideas."
        }
        assert (
            ended(call, f"{API}/jobs/creative")["state"] == "done"
            and ask({"do": "find"}) == claude.STOPPED
        )
        shutil.rmtree(desk_dir() / "work-abc123")
        assert call(f"{API}/jobs/creative", "POST")[0] == 202
        until(lambda: (desk_dir() / "work-abc123/begin.md").exists())
        assert (
            tell(call, "ideas", {"do": "begin"})
            and ask({"do": "done", "summary": "quick"}) == claude.OVER
        )


def test_left() -> None:
    """The folder of a run that was stopped is no run's: nobody begins on it, and the next editor
    takes it away. One that is held stays: another editor's.
    """
    with desk() as (_, _, call):
        for name in ("work-left", "work-held"):
            (desk_dir() / name).mkdir()
            (desk_dir() / name / "begin.md").write_text("Begin.")
        with mock.patch.object(
            claude.jobs,
            "running",
            return_value={"kind": "creative", "project": "a-reel", "name": "A reel"},
        ):
            assert not claude._work()[0]
            with open(os_differences.take(desk_dir() / "work-held/in-use"), "rb"):
                assert claude._work()[0].parent.name == "work-held"
                claude.open_desk(call.port)
        assert [f.name for f in desk_dir().glob("work-*")] == ["work-held"]


def test_tell() -> None:
    """The command itself, as start.sh runs it."""
    with desk() as (d, _, call):

        def run(*args: str, code: int = 0, **env: str) -> str:
            r = subprocess.run(
                [sys.executable, "-m", "server", "tell", *args],
                capture_output=True,
                text=True,
                timeout=30,
                env=os.environ | env,
            )
            assert r.returncode == code, r
            return r.stdout

        wish = desk_dir() / "wish.json"
        assert "one word" in run(code=2) and "one word" in run("sing", code=2)
        assert f"write it into {wish} first" in run("wish", code=1)
        wish.write_text("{")
        assert "is not JSON" in run("wish", code=1)
        with Tab(call):
            assert "This is look." in run("look")
            wish.write_text('{"do": "find", "words": "caf\u00e9"}')
            assert "This is find." in run("wish") and not wish.exists(), "it would be done twice"
            n = len(engine(d))
            # of an installation with other reels, whose editor had this port before
            wish.write_text('{"do": "find", "words": "x"}')
            assert (
                run("wish", code=1, REEL_PROJECTS_DIR=str(d)).strip() == command.CLOSED
                and len(engine(d)) == n
            )
        time.sleep(0.5)
        assert run("look").strip() == TEXT["no_page_open"].format(
            url=f"http://127.0.0.1:{call.port}/"
        )
        wish.write_text('{"do": "find", "words": "caf\u00e9"}')
        assert "still in its file" in run("wish") and "caf\u00e9" in wish.read_text(), (
            "nothing was done"
        )
        claude._told.clear()  # else one has been open: who closes it knows how
        with mock.patch.object(claude, "READY_S", 0):
            assert "no page shows it yet" in run("wait")


def test_closed() -> None:
    with (
        desk() as (_, _, call),
        subprocess.Popen(
            [sys.executable, "-m", "server", "tell", "wait"], stdout=subprocess.PIPE, text=True
        ) as waits,
    ):
        until(lambda: claude._ears)
        command.opens()  # a second start: it may fail, and this one is still open
        assert command.port_file().read_text() == str(call.port)
        call.close()
        assert (
            waits.communicate(timeout=30)[0] == "The editor is closed.\n" and waits.returncode == 0
        )
        (desk_dir() / "wish.json").write_text('{"do": "look"}')
        r = subprocess.run(
            [sys.executable, "-m", "server", "tell", "wish"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert r.returncode == 1 and "The editor is not open." in r.stdout, r

        def said(word: str) -> str:
            with redirect_stdout(out := StringIO()):
                assert command.main([word]) == 1
            return out.getvalue().strip()

        # it was open before, so it was closed. Without its port, one opens now, and takes its time
        with (
            mock.patch.object(command, "LATE_S", 0.1),
            mock.patch.dict(command.UP_S, look=1.2, wait=1.2),
        ):
            assert said("look") == said("wait") == command.CLOSED
            # its port is another program's now, which knows no such address
            with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as other:
                threading.Thread(target=other.serve_forever).start()
                command.opened(other.server_address[1])
                assert said("look") == command.CLOSED
                other.shutdown()
            command.opens()
            began = time.monotonic()
            assert "not open yet" in said("look") and time.monotonic() - began > 1.2
        # two installations on one computer
        with mock.patch.dict(os.environ, REEL_DATA="/its/own"):
            assert command.port_file() == Path("/its/own/port")
