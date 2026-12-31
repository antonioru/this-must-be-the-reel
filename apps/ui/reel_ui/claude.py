"""Between the page and the Claude of the conversation that opened it.

The page has no chat of its own, and nothing here starts a Claude: the user writes to the one that
is there, and what the page wants of Claude goes to it too.

Claude's side is `start.sh … tell WORD` (tell.py) in that conversation: a request to
/api/claude/<word>, answered with words for it to read.

look
    What the user has in front of them, what can be changed there, and what the page wants of it
    now.
wish
    Its requests: changes, searches on the web, an article, a cover (reel_pipeline/ask.py), a video
    that the user named, a start.
ideas
    Those of its helper, which makes a reel's ideas while the job `creative` waits for them
    (reel_pipeline/creative_run.py).
wait
    Held until the page wants something of it (_wants). The command ends with that, and its end
    wakes the conversation.

The page's side is a request to /api/page, held until there is something to do: "look" (it saves
what is open, and says what that is), "make" (it makes changes as its own buttons do, so that they
are shown, saved and taken back like any other), "open" or "reload".

All are POST: another web site cannot send one (Handler._answer looks at the Origin). What is said
here is for Claude, in SKILL.md's words.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import secrets
import select
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from functools import partial
from itertools import groupby
from pathlib import Path
from typing import TYPE_CHECKING, Any

from reel_ir import (
    MOST_LINKS,
    About,
    Link,
    Links,
    Model,
    Overlays,
    desk_dir,
    put,
    read,
    save,
    system,
)

from . import cover, jobs, projects
from .base import Place, RequestError
from .tell import opened

if TYPE_CHECKING:
    from .server import Handler

log = logging.getLogger(__name__)

HOLD_S = 25  # how long a request is held, before who asks begins anew
AWAY_S = 3  # between two requests, somebody who waits is not there for a moment
# how long the page may take: to save what is open, and to make changes (a corrected word is a
# short analysis)
LOOK_S, MAKE_S = 20, 150
# how long the pipeline may take for requests, and the check of ideas. Claude's commands end after
# 10 minutes
ASK_S, CHECK_S = 540, 560
# until we say that no page has come; that something is still wanted; and that a helper seems to be
# gone
READY_S, AGAIN_S, QUIET_S = 15, 150, 300
STEPS = {"analysis": "Upload", "scenes": "Scenes", "creative": "Creative", "export": "Export"}
# requests that need nothing of the page
OWN = ("find", "take", "article", "draw", "scene", "sound", "quote")
# the job that makes a step's part of the edit anew
MADE_BY = {"scenes": "analyze", "creative": "creative"}

READY = (
    "The editor is ready, at {url}, and no page shows it yet. Open that address in the browser "
    "pane beside this conversation."
)
IDEAS = """The user pressed the button for ideas in the step Creative of their video "{name}", \
and waits for them. Have a helper make them, so that they can go on writing to you: start it now \
with the Agent tool, in the background, as this-must-be-the-reel:ideas (as general-purpose, where \
there is none of that name), with this prompt and nothing else:

Open the skill this-must-be-the-reel:open with the Skill tool. Then write {{"do": "begin"}} into \
{desk}/ideas.json with the Write tool, run the command `tell ideas` as that skill has it, and do \
all that its answer says, to the end. Nobody answers questions.

Without an Agent tool, do that yourself. Tell the user in one short sentence that you are at it: \
it takes 10 to 15 minutes, and the page shows how far it is. When the helper ends, tell them in a \
sentence or two what is in the video now."""
COVER = """The user pressed the button for a cover of their video "{name}", and waits for it in \
the page, two minutes at the most. So do it at once, yourself: write {{"do": "cover", "reel": \
"{slug}"}} into {desk}/wish.json, run `tell wish`, look at the photos, and give the covers as its \
answer says, with "reel": "{slug}"."""
NEWS = """The user wants these news articles in their video "{name}", each on a split screen \
where the video speaks of it:
{links}
Do it now, yourself, by requests in {desk}/wish.json, each with "reel": "{slug}": first {{"do": \
"look", "step": "creative"}}, which says how an article is shown, then "article" for each link, \
then one "change" that adds them all, and "leave" for each that has no place. Then tell the user \
in a sentence or two where they show."""
LISTEN = "\n\n(Nobody hears the page now: run `tell wait` again, in the background.)"
STOPPED = "The user has stopped this run, or it is over. End here, and make nothing more."
OVER = (
    "What the check took is in the reel now. End here, with two or three short, plain sentences "
    "for the owner: what came in, and what only they can judge."
)
NEW = """A new video goes in with the page's "Choose a video", or by dropping it there. When they \
tell you where it is on this computer, do it for them: {"do": "video", "file": \
"/its/whole/path.mov"}, with "script": "/path/of/the/text.txt" beside it if they read from a \
text. The page then finds the best takes by itself."""
NO_REEL = (
    "The user has no video open: the page shows its first step, Upload, with the list of their "
    "videos. One of those opens with a click on it there. " + NEW
)
# the jobs that Claude may start: their options, and the step that shows them
START = {"export": ({"size": "4k"}, "export"), "creative": ({}, "creative")}


class Seat:
    """A page that asks what to do. It has a message, or waits for one."""

    def __init__(self, used: float) -> None:
        self.used, self.here, self.until = used, True, 0.0
        self.message: dict | None = None


_turn = threading.Condition()  # of all that follows
_pages: dict[str, Seat] = {}
# to what a page was told, by its number. None: not there yet
_answers: dict[str, dict | None] = {}
# the commands `tell wait`, by when they began: when each was here last
_ears: dict[float, float] = {}
_told: dict[str, float] = {}  # what Claude heard that the page wants, and when
# for a reel, since when the user wants news links in the video, and which
_news: dict[str, tuple[float, list[str]]] = {}
# when Claude last asked us something itself: it is at work then, and hears nothing twice
_spoke = float("-inf")
_url, _shown = "", False  # _shown: the editor opened the browser itself


def _held[T](request: Handler, ready: Callable[[], T | None]) -> T | None:
    """What `ready` gives, once it does; None after HOLD_S, or when who asks has hung up.

    With _turn held.
    """
    until = time.monotonic() + HOLD_S
    while (got := ready()) is None and (left := until - time.monotonic()) > 0:
        with suppress(OSError):
            if select.select([request.connection], [], [], 0)[0] and not request.connection.recv(
                1, socket.MSG_PEEK
            ):
                return None
        _turn.wait(min(1, left))
    return got


def open_desk(port: int, shown: bool = False) -> None:
    """Make the folder where Claude reads and writes, and note the port that `tell` asks at.

    It is empty then, but for ideas that are being made.
    """
    global _url, _shown
    _url, _shown, desk = f"http://127.0.0.1:{port}/", shown, desk_dir()
    desk.mkdir(parents=True, exist_ok=True)
    for old in ("look", "found", "pages"):
        shutil.rmtree(desk / old, ignore_errors=True)
    for f in ("wish.json", "ideas.json"):
        (desk / f).unlink(missing_ok=True)
    # what nobody holds goes. A job can outlive the editor that began it, and be another
    # installation's
    with system.making(desk, "work-"):
        pass
    opened(port)


# ---------- the page ----------


class Said(Model):
    """What the page answers."""

    id: str
    reel: str | None = None
    stage: str | None = None
    about: About = About()
    wrong: str | None = None  # why it could not do what it was told


class Asks(Model):
    """What a page says when it asks what to do."""

    page: str  # its own name, one for each tab
    used: float  # when the user last did something in it: of several, that one is meant
    said: Said | None = None  # what came of what it was told last


def page(request: Handler) -> None:
    """POST /api/page: what the page is to do next, or nothing, and then it asks again."""
    if request.single:
        raise RequestError(409, "invalid", projects.SINGLE)
    q = request.model(Asks)
    with _turn:
        if q.said and q.said.id in _answers:
            _answers[q.said.id] = q.said.model_dump()
        old, seat = _pages.get(q.page), Seat(q.used)
        if old and old.message and _answers.get(old.message["id"], "over") is None:
            # it was lost on the way: a page answers what it is told before it asks again
            seat.message = old.message
        _pages[q.page] = seat
        _told.setdefault("page", time.monotonic())  # one has come: whoever closes it knows how
        _turn.notify_all()
        told: dict | None = _held(
            request, lambda: seat.message or ({} if _pages.get(q.page) is not seat else None)
        )
        seat.here, seat.until = False, max(seat.until, time.monotonic() + AWAY_S)
    request.json(told or {})


def _front() -> Seat | None:
    """The page that the user used last, when it waits for something to do."""
    for name in [n for n, s in _pages.items() if not s.here and time.monotonic() > s.until]:
        del _pages[name]
    seat = max(_pages.values(), key=lambda s: s.used, default=None)
    return seat if seat and seat.here and not seat.message else None


def tell_page(do: str, seconds: float, **what: Any) -> dict:
    """What the page answers to that. Fail when there is no page, or it says nothing."""
    n = secrets.token_hex(4)
    with _turn:
        if not (seat := _turn.wait_for(_front, AWAY_S)):
            raise (
                RequestError(409, "page_busy")
                if _pages
                else RequestError(409, "no_page_open", url=_url)
            )
        seat.message = {"id": n, "do": do, **what}
        seat.until = time.monotonic() + seconds
        _answers[n] = None
        _turn.notify_all()
        try:
            if answer := _turn.wait_for(lambda: _answers[n], seconds):
                return answer
            raise RequestError(504, "page_silent")
        finally:
            del _answers[n]


# ---------- what the page wants of Claude ----------


def listening() -> bool:
    """Whether a conversation waits for what the page wants."""
    with _turn:
        return any(time.monotonic() - t < AWAY_S for t in _ears.values())


def heard() -> bool:
    """Whether a Claude hears the page, as the page has it.

    It does also while it is at work on all that the page wants, as it waits again only after that.
    """
    with _turn:
        now, names = time.monotonic(), [name for name, _ in _wants()]
        return (
            listening()
            or bool(names)
            and all(name in _told and now - max(_told[name], _spoke) < AGAIN_S for name in names)
        )


def _work() -> tuple[Path | None, dict]:
    """The begin.md of the ideas that are being made, None when there are none, and their job.

    A folder that nobody holds is of a run that was stopped.
    """
    held = jobs.running() or {}
    begins = desk_dir().glob("work-*/begin.md") if held.get("kind") == "creative" else []
    return next((f for f in begins if system.held(f.with_name("in-use"))), None), held


def _quiet(begin: Path) -> float:
    """For how many seconds the helper that makes them has given no sign.

    A sign is a request, or what it wrote.
    """
    sign, *wrote = (
        begin.parent / f for f in ("sign", "output/edit/overlays.json", "output/edit/sfx.json")
    )
    return (
        time.time() - max(f.stat().st_mtime for f in (sign, *wrote) if f.exists())
        if sign.exists()
        else float("inf")
    )


def _wants(page: bool = False) -> Iterator[tuple[str, str]]:
    """What the page wants of Claude now: a name for it, and the words.

    page: also that there is one.
    """
    if page and not _pages:
        yield "page", READY.format(url=_url)
    begin, job = _work()
    if begin and _quiet(begin) == float("inf"):
        yield f"ideas {begin.parent.name}", IDEAS.format(name=job["name"], desk=desk_dir())
    for slug, wanted in list(cover.wanted.items()):
        yield (
            f"cover {slug} {wanted.since}",
            COVER.format(name=projects.existing(slug).name, slug=slug, desk=desk_dir()),
        )
    for slug, (since, _) in list(_news.items()):
        if (place := projects.place(slug)) and (left := news(place)):
            yield (
                f"news {slug} {since}",
                NEWS.format(
                    name=place.name,
                    slug=slug,
                    desk=desk_dir(),
                    links="\n".join(f"- {x}" for x in left),
                ),
            )


def _wait(request: Handler, since: float, early: bool) -> str:
    """Held until the page wants something.

    Of several conversations, the newest hears it. early: it waited for the editor itself, as at
    the first start.
    """

    def hears() -> str | None:
        now = time.monotonic()
        _ears[since] = now
        if since < max(e for e, t in _ears.items() if now - t < AWAY_S):
            return None
        for name, words in _wants(early and not _shown or time.time() - since > READY_S):
            if name not in _told or name != "page" and now - max(_told[name], _spoke) > AGAIN_S:
                _told[name] = now
                return words + (
                    "\n"
                    "\n"
                    "Then run `tell wait` again, in the background: it hears what the page "
                    "wants next."
                )
        return None

    with _turn:
        words = _held(request, hears)
        if words:
            del _ears[since]
        return words or ""


# ---------- the news links ----------


def _links_file(place: Place) -> Path:
    if place.root is None:
        raise RequestError(409, "invalid", projects.SINGLE)
    return place.root / "creative/links.json"


def links(place: Place) -> Links:
    """The news articles that the user linked for a reel."""
    return read(_links_file(place), Links)


def open_links(place: Place) -> list[Link]:
    """Those that are not in the video yet, and have no reason why.

    The note of the overlay that shows one has its address.
    """
    f = place.edit / "overlays.json"
    notes = (
        [o.note for o in Overlays.model_validate_json(f.read_text()).overlays]
        if f.exists()
        else []
    )
    return [
        x for x in links(place).links if not x.why and not any(x.url in note for note in notes)
    ]


def news(place: Place) -> list[str]:
    """Those that the user wants in the video now, and that Claude has not come to yet.

    It hears of them once: when it asks for nothing any more, as it waits for the user or was left,
    they are not wanted any longer, and the page has its button again.
    """
    since, wanted = _news.get(place.slug, (0, []))
    told = _told.get(f"news {place.slug} {since}")
    over = told is not None and time.monotonic() - max(told, _spoke) > AGAIN_S
    left = [x.url for x in open_links(place) if x.url in wanted] if wanted and not over else []
    if not left:
        _news.pop(place.slug, None)
    return left


def get_links(request: Handler) -> None:
    """GET /api/projects/<slug>/links: the news links as saved."""
    request.json(links(request.place).model_dump())


def put_links(request: Handler) -> None:
    """The user's list. A reason of Claude's stays with its link."""
    new, why = request.model(Links), {x.url: x.why for x in links(request.place).links}
    new.links = [Link(url=u, why=why.get(u)) for u in dict.fromkeys(x.url for x in new.links)]
    save(_links_file(request.place), new)
    get_links(request)


def show_links(request: Handler) -> None:
    """The user wants them in the video now: also those that had no place before."""
    request.body()
    with _turn:
        was, place = news(request.place), request.place
        save(_links_file(place), Links(links=[Link(url=x.url) for x in links(place).links]))
        # pressed twice, it is one wish
        if {*(now := [x.url for x in open_links(place)])} - {*was}:
            _news[place.slug] = time.time(), now
        _turn.notify_all()
    get_links(request)


def _leave(place: Place, link: str, why: str | None = None) -> None:
    """Keeps a link that the user gave Claude, or the reason why it is not shown."""
    now = links(place)
    if all(x.url != link for x in now.links):
        if len(now.links) == MOST_LINKS:
            raise ValueError(
                f"their list has {MOST_LINKS} links already, the most that go in. Ask them to "
                "take one out in the page."
            )
        now.links.append(Link(url=link))
    now = Links(
        links=[
            Link(url=x.url, why=why[:300] if why and x.url == link else x.why) for x in now.links
        ]
    )
    save(_links_file(place), now)


# ---------- Claude ----------


def tell(request: Handler, word: str) -> None:
    """POST /api/claude/<word>, of `tell` (tell.py).

    Its answer has the words for Claude in "text".
    """
    if request.single:
        raise RequestError(409, "invalid", projects.SINGLE)
    global _spoke
    sent = json.loads(request.body() or b"{}")
    since, asked = float(sent.get("since") or 0), sent.get("asked")
    if word == "wait":
        return request.json({"text": _wait(request, since, bool(sent.get("early")))})
    if word == "ideas":
        return request.json({"text": _ideas(asked)})
    _spoke = time.monotonic()
    text = _wish(
        [{"do": "look"}] if word == "look" else asked if isinstance(asked, list) else [asked]
    )
    with _turn:
        # also what nobody heard: the page has the user ask for it here then
        for name, words in _wants() if word == "look" else ():
            _told[name] = time.monotonic()
            text += f"\n\n{words}"
    _spoke = time.monotonic()
    request.json({"text": text + LISTEN * (not listening())})


def _ask(place: Place, asked: list[dict], work: Path | None = None) -> list[dict]:
    """The pipeline's answers (reel_pipeline/ask.py)."""
    try:
        r = subprocess.run(
            [
                *jobs.PIPELINE,
                "ask",
                "--project",
                str(place.root),
                *(["--work", str(work)] if work else []),
            ],
            input=json.dumps(asked).encode(),
            capture_output=True,
            timeout=ASK_S,
        )
    except subprocess.TimeoutExpired:
        raise RequestError(504, "invalid", "That took too long, and was ended.") from None
    if r.returncode:
        raise RequestError(500, "invalid", jobs.said(r.stderr.decode(errors="replace"))["error"])
    return json.loads(r.stdout)


def _where(at: dict) -> tuple[Place | None, str]:
    """The reel that the page shows, and where in it the user is."""
    if not (place := at["reel"] and projects.place(at["reel"])):
        return None, NO_REEL
    return (
        place,
        f'The page shows their video "{place.name}", at the step '
        f"{STEPS.get(at['stage'], at['stage'])}.",
    )


def _look(place: Place, where: str, at: dict, step: str | None = None, rules: bool = True) -> str:
    step, held = step or at["stage"], jobs.running()
    said = [where]
    if held and held["project"] == place.slug:
        begin, _ = _work()
        said.append(
            f"{jobs.NAMES[held['kind']]} is at work for it, and the page shows how far it is."
            if not begin or not QUIET_S < _quiet(begin) < float("inf")
            else (
                f"The helper that makes its ideas has given no sign for {_quiet(begin) / 60:.0f} "
                "minutes. While it runs, it is thinking: tell the user so, and start no other. "
                "Only if it has ended, or was never yours: "
                f"{IDEAS.format(name=place.name, desk=desk_dir())}"
            )
        )
    if step == "creative" and rules:
        said.append(
            "All its ideas at once come with the button Analyze here, and new ones with More "
            "ideas, in place of those that they have not kept. Only when they "
            'ask you for these: {"do": "start", "job": "creative", "icons": "hand"}, or "8-bit" '
            "for the other style."
        )
    if step in ("scenes", "creative") and (place.edit / "cut.json").exists():
        got = _ask(
            place,
            [
                {
                    "do": "look",
                    "step": step,
                    "about": at["about"] if step == at["stage"] else {},
                    "rules": rules,
                }
            ],
        )[0]
        return "\n".join([*said, "", got["text"]])
    if step == "export":
        said.append(
            "The finished video is made here, with the button Export video. When they ask you "
            'for it: {"do": "start", "job": "export"}. A cover for its post: {"do": "cover"} '
            "says how you make one, also when they say what they want on it. For changes to the "
            'video itself: {"do": "look", "step": "scenes"} or "creative".'
        )
    else:
        said.append(
            "Its best takes are found here. The next step, Scenes, opens when that is done. " + NEW
        )
    return "\n".join(said)


def _wish(asked: list) -> str:
    """The answers to Claude's requests, in their order."""
    if not all(isinstance(q, dict) and isinstance(q.get("do"), str) for q in asked) or not asked:
        raise RequestError(
            400, "invalid", 'A request is an object with a "do", or a list of them.'
        )
    # the page saves what is open: what is read then is what the user sees
    said, at = [], tell_page("look", LOOK_S)
    place, where = _where(at)
    # one link that is none does not stop its neighbours
    for own, some in groupby(asked, key=lambda q: q["do"] in OWN and q["do"] != "article"):
        for q in [list(some)] if own else [[q] for q in some]:
            said += _tried(partial(_one, place, where, at, q))
    return _listed(said)


def _tried(what: Callable[[], list[str]]) -> list[str]:
    """What it says, or why it does not work.

    So the other requests of the command keep their answers.
    """
    try:
        return what()
    except RequestError as e:
        return [e.error]
    except KeyError as e:
        return [f"That did not work: it needs {e}."]
    except (ValueError, TypeError, OSError) as e:
        return [f"That did not work: {str(e)[:400]}"]


def _listed(said: list[str]) -> str:
    return said[0] if len(said) == 1 else "\n\n".join(f"{i}. {x}" for i, x in enumerate(said, 1))


def _shows(do: str, **what: Any) -> bool:
    """Whether the page shows what is done already.

    Its own errors say to ask again, and then it would be done twice.
    """
    with suppress(RequestError):
        tell_page(do, LOOK_S, **what)
        return True
    return False


def _one(place: Place | None, where: str, at: dict, asked: list[dict]) -> list[str]:
    """One request, or several that need nothing of the page."""
    if asked[0]["do"] == "video":
        return [_video(**{k: v for k, v in asked[0].items() if k != "do"})]
    if place is None:
        return [where]
    asked = [dict(q) for q in asked]
    if any(q.pop("reel", place.slug) != place.slug for q in asked):
        return [
            f"This was for another video. {where} Ask the user to open the other one again, and "
            "do nothing to this one."
        ]
    do, q = asked[0]["do"], asked[0]
    if do == "look":
        return [_look(place, where, at, **{k: v for k, v in q.items() if k != "do"})]
    held = jobs.running()
    if (
        do == "change"
        and held
        and (held["project"], held["kind"]) == (place.slug, MADE_BY.get(q.get("step", "")))
    ):
        return [
            f"{jobs.NAMES[held['kind']]} is at work for that step, which takes no changes until "
            "it is done. Tell the user, and that you can do it then."
        ]
    if do == "start":
        if q["job"] not in START:
            raise ValueError(f'"job" is one of: {", ".join(START)}.')
        options, step = START[q["job"]]
        projects.ready_for(place, q["job"])
        jobs.start(
            place, q["job"], options | {k: v for k, v in q.items() if k not in ("do", "job")}
        )
        _shows("open", reel=place.slug, stage=step)
        return [
            "It has begun, and the page shows how far it is."
            + " `tell wait` says what you do for it." * (q["job"] == "creative")
        ]
    if do == "leave":
        _leave(place, q["link"], q["why"])
        _shows("reload", reel=place.slug)
        return ["The page shows that beside the link."]
    for x in asked:
        if x["do"] == "article":
            # it is on the user's list from now on, also when they gave it to Claude
            _leave(place, x["link"])
    if do not in ("change", "cover"):
        return [x["text"] for x in _ask(place, asked)]
    got = _ask(
        place,
        [q | ({"about": at["about"]} if do == "change" and q.get("step") == at["stage"] else {})],
    )[0]
    if "covers" in got:
        cover.give(place, got["covers"])
        _shows("reload", reel=place.slug)
        return ["The first one is made, and the page shows it. The others come with its button."]
    if "changes" not in got:
        return [got["text"]]
    for c in got["changes"]:
        if (file := c.pop("file", None)) is not None:
            _keep(place, c["entry"]["asset"], base64.b64decode(file))
    made = tell_page("make", MAKE_S, reel=place.slug, stage=q["step"], changes=got["changes"])
    return [
        f"The page could not do all of it: {made['wrong']}"
        if made["wrong"]
        else "Done. The page shows it."
    ]


def _video(file: str, script: str | None = None) -> str:
    """A video that the user named: what the page does with one that is dropped in."""
    f, text = Path(file).expanduser(), script and Path(script).expanduser()
    if text and text.suffix.lower() not in projects.SCRIPT_EXTS:
        raise RequestError(400, "script_type", name=text.name)
    # before some GB are copied for nothing
    words = {"name": text.name, "text": projects.decoded(text.read_bytes())} if text else None
    with f.open("rb") as of:
        told = projects.upload(f.name, f.stat().st_size, iter(lambda: of.read(1 << 20), b""))
    if not told["ok"]:
        return " ".join(x["text"] for x in told["problems"])
    try:
        made = projects.create(projects.New(video=told["path"], name=f.stem[:80], script=words))
    except Exception:
        # our copy: nobody would find it again
        shutil.rmtree(Path(told["path"]).parent, ignore_errors=True)
        raise
    held = jobs.running()
    if not _shows("open", reel=made["slug"], stage="analysis"):
        return (
            f'It is in, as "{made["name"]}". The page did not go there: they open it in the list '
            "of their videos, at the first step, and it goes on by itself."
        )
    when = f'when the work on "{held["name"]}" is done' if held else "now"
    return (
        f'It is in, as "{made["name"]}". The page finds its best takes {when}, which takes about '
        "a quarter of its length, and then opens Scenes by itself."
    )


def _keep(place: Place, asset: str, data: bytes) -> None:
    """The pipeline drew it, from numbers alone (ask.py): what Claude wrote is in no file."""
    if not re.fullmatch(r"overlays/[a-z0-9-]+\.(svg|png)", asset):
        raise RequestError(502, "invalid", "The drawing could not be used.")
    f = Path(place.edit) / asset
    f.parent.mkdir(exist_ok=True)
    with f.open("xb") as out:  # a new one: never over another
        out.write(data)


# ---------- the ideas ----------


def _about(q: dict) -> str:
    """What a request of the helper is about, in words for the page."""
    name = str(q.get("name") or q.get("words") or "")[:40]
    return {
        "begin": "reading what you say",
        "find": f"looking for {name}",
        "take": f"getting {name}",
        "draw": f"drawing {name}",
        "scene": f"animating {name}",
        "sound": f"making a sound for {name}",
        "article": "reading the news",
        "quote": "reading the news",
        "done": "checking the ideas",
    }.get(q["do"], "at it")


def _ideas(sent: dict | list) -> str:
    """The answers to the helper's requests.

    They are {"run": …, "ask": one or a list}, and at first {"do": "begin"}.
    """
    asked = sent.get("ask", sent) if isinstance(sent, dict) else sent
    asked = asked if isinstance(asked, list) else [asked]
    if not all(isinstance(q, dict) and isinstance(q.get("do"), str) for q in asked) or not asked:
        raise RequestError(
            400, "invalid", 'A request is an object with a "do", or a list of them.'
        )
    begin, job = _work()
    run = sent.get("run") if isinstance(sent, dict) else None
    if not begin or asked[0]["do"] != "begin" and run != begin.parent.name:
        return (
            STOPPED
            if run
            else "Nobody waits for ideas now. They begin with the button in the step Creative."
        )
    if asked[0]["do"] == "begin" and _quiet(begin) < 60:
        return "Another helper is at work on these ideas already. End here, and make nothing."
    work, place = begin.parent, projects.existing(job["project"])
    said = []
    for q in asked:
        said += _tried(partial(_idea, work, place, q)) if begin.exists() else [STOPPED]
    return _listed(said)


def _idea(work: Path, place: Place, q: dict) -> list[str]:
    (work / "sign").write_text(_about(q))
    if q["do"] == "begin":
        return [(work / "begin.md").read_text()]
    if q["do"] == "done":
        return [_done(work, place, str(q.get("summary") or ""))]
    if q["do"] in ("article", "quote", "leave") and all(
        x.url != q["link"] for x in links(place).links
    ):
        return ["Only the links of the owner's list are opened here."]
    if q["do"] == "leave":
        _leave(place, q["link"], q["why"])
        return ["It is noted."]
    if q["do"] not in OWN:
        return [f"There is no {q['do']!r} to ask for here."]
    return [_ask(place, [q], work)[0]["text"]]


def _done(work: Path, place: Place, summary: str) -> str:
    """Hands in, and waits for what the check says of it."""
    n = len(list(work.glob("in-*.json")))
    (part := work / ".in.json").write_text(json.dumps({"summary": summary}))
    put(part, work / f"in-{n}.json")
    back, until = work / f"back-{n}.json", time.monotonic() + CHECK_S
    while time.monotonic() < until:
        with suppress(OSError, ValueError):
            return json.loads(back.read_text())["text"]
        # the run is over, and its answer can have gone with its folder before we looked
        if not _work()[0]:
            while (
                state := jobs.read(place, "creative")["state"]
            ) == "running" and time.monotonic() < until:
                time.sleep(0.1)
            return OVER if state == "done" else STOPPED
        time.sleep(0.3)
    return "The check takes longer than usual, and goes on by itself. You are done."
