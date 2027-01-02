"""`reel creative run`: the overlays and the sounds of a reel, proposed by Claude.

That is the Claude of the conversation that opened the editor. We start no Claude: we lay out what
it needs, wait, and take over what it hands in.

staging
    Claude works in a folder of its own (shared.desk_dir, work-…/) that is laid out as the
    repository is: the skill, the brief, the library, the edit with only what the user kept. We
    hold it (os_differences.making) for as long as we run. begin.md in it says what to do. It
    writes the entries itself, and has the pictures and the sounds made by requests
    (claude_requests.py), which take lists and no code.
waiting
    The server tells the conversation (server/claude.py), whose Claude has a helper do it beside
    the conversation. A request of that helper touches `sign`, with what it is about: the page
    shows it. Its last one leaves in-<n>.json, and we answer with back-<n>.json. When nobody comes,
    or no sign for long, the page says what the user can write to Claude.
back
    What comes out is not trusted: only entries that the format and the check accept, and plain
    files of the kinds an edit has (_plain). What the check refuses goes back to Claude, TRIES
    times at most.
the edit
    What the user kept (by: user) stays as it is; the proposals of the run before (by: auto) are
    replaced, and kept in creative/history/. The cut, the framing, the colour and the voice are
    never written.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import stat
import time
from collections.abc import Collection
from contextlib import suppress
from datetime import datetime
from itertools import count
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from engine.video.overlays import span
from engine.video.timeline import Timeline
from shared import (
    ROOT,
    Added,
    Ask,
    Icon,
    IconStyle,
    Overlay,
    Overlays,
    Project,
    Reel,
    Refused,
    Removed,
    Report,
    SoundEffect,
    SoundEffects,
    Text,
    desk_dir,
    entry_key,
    library_dir,
    name_of,
    now,
    os_differences,
    paths,
    read,
    save,
    save_text,
    writing,
)
from shared.library import SOUND_TYPES, files_of, patterns

from . import brief, check, make_assets, news_article, web_search

log = logging.getLogger(__name__)

TRIES = 2  # how many times what the check refused goes back
# without a sign of Claude: until the page says so, once it has begun (it can think for minutes);
# and until we give up
SILENT_S, QUIET_S = 300, 1500
SKILL, DOCS = "engine/creative/skill", "engine/video"

SETTLED = tuple(f"{n}.json" for n in ("cut", "shots", "color", "sound", "faces"))
PICTURE_ENDINGS = (".svg", ".png", ".gif")
MAKE = (".py", ".svg", ".png", ".json")
MOST_BYTES, MOST_BYTES_IN_ALL = 50 * 10**6, 500 * 10**6  # of one file that comes back, and of all

BEGIN = """Do the creative analysis of the reel in {at}/output/edit. How is in \
{at}/skill/SKILL.md: read all of it first. It names its files from {at}/, and "this folder", \
beside it, is {at}/skill/. Where it says <edit> or $ARGUMENTS, that is {at}/output/edit. The \
brief is made: {at}/output/creative/brief.md, with the pictures in \
{at}/output/creative/storyboard/.
{style}
You work without a shell, as the skill's section "Making things without a shell" says: you find, \
draw and make things by requests, the same way as you asked for this. Each time, write \
{desk}/ideas.json anew, {{"run": "{run}", "ask": […]}}, with one request or up to six in the \
list, and run the command `tell ideas` with a timeout of 600000. Use no other command, and no \
tool but Read, Write and Edit unless an answer names it: the owner would be asked whether you \
may, about something that they cannot judge. You need none: the brief has the second of every \
word and the room above the head, and what does not fit, the check at the end tells you. The \
owner waits at the page, so go straight on. The requests are:
{search}
{draw}
{scene}
{sound}
- {{"do": "done", "summary": "…"}} when all is written: it is checked then, and comes into the \
reel. summary: what the skill's section "When you are done" asks for.
{news}
The reel's owner does not want to look for files: ask for one in asks.json only when three \
searches for it, each with other words, found nothing that fits. Nobody answers a question here: \
decide yourself. Write your entries into {at}/output/edit/overlays.json and \
{at}/output/edit/sfx.json with Write and Edit as you finish them, not all at the end, and change \
nothing outside {at}/output/. The owner reads each entry's note beside its picture: one plain \
sentence, what it shows and why there. No file names in it. When an answer says that this run was \
stopped, end at once."""
STYLE = """The reel's owner chose the style "{icons}" for its icons: every icon, and every scene \
that you make, is drawn in it, as the skill's section "In 8-bit" says."""
NEWS = """- {{"do": "article", "link": "https://…"}} gives the words of a page of the list below, \
or says how you get at them. {{"do": "quote", "link": "https://…", "outlet": …, "date": …, \
"headline": …, "excerpt": …, "highlight": …}} makes the picture of it for a split screen.
- {{"do": "leave", "link": "https://…", "why": …}}: this link is not shown, and why, in one short \
sentence for the owner.
THE NEWS: the owner pasted these links, and wants each of them on screen, on a split screen, \
where the reel speaks of it:
{links}
Do them first, before everything else on top, and give each a place, or a reason why it has none.
{how}"""
BACK = """The check refused these entries, and the reel cannot have them as they are:
{refused}
Put each one right in its file, or take it out. Leave the others as they are. Then ask for "done" \
again."""
OVER = """{what} The app saves it, and the page shows it: there is nothing left to check, and \
nothing to read. End now, with two or three short, plain sentences for the owner: what came in, \
and what only they can judge."""


# ---------- the staging folder ----------


def _copy(of: Path, to: Path, *but: str) -> None:
    """Copy what is in the files of a folder, and not how they are kept.

    A copy that is read-only or locked, as the user's own can be, nobody could delete.
    """
    to.mkdir(parents=True, exist_ok=True)
    for f in of.rglob("*"):
        name = f.relative_to(of)
        if f.is_file() and not any(x.startswith(".") or x in but for x in name.parts):
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            with suppress(OSError):  # one that cannot be read
                shutil.copyfile(f, to / name)


def _staged(s: Path) -> Reel:
    """The reel in the staging folder, where it is as in the repository: without a project."""
    return Reel(None, s / "output/edit", s / "output/analysis")


def _stage(s: Path, reel: Reel, library: Path) -> None:
    """What Claude is given, laid out as the repository is, so that the skill's paths hold."""
    to = _staged(s)
    _copy(ROOT / SKILL, s / "skill", "__pycache__")
    (s / DOCS).mkdir(parents=True)
    for f in ("OVERLAYS.md", "SFX.md"):
        shutil.copyfile(ROOT / DOCS / f, s / DOCS / f)
    _copy(library, s / "library", "memes")  # no memes: Proposal.reused
    for kind in ("logos", "memes"):  # where web_search.py puts what it finds
        (s / "library" / kind).mkdir(parents=True, exist_ok=True)
    for folder in ("overlays", "sfx"):
        (to.edit / folder).mkdir(parents=True)
    for f in SETTLED:
        if (reel.edit / f).exists():
            shutil.copyfile(reel.edit / f, to.edit / f)
    ovl, sfx = _kept(reel)
    save(to.overlays, Overlays(overlays=ovl), exclude_none=True)
    save(to.sfx, SoundEffects(effects=sfx), exclude_none=True)
    for e in (*ovl, *sfx):
        for name in () if isinstance(e, Text) else files_of(e):
            if (reel.edit / name).is_file() and (to.edit / name).parent.is_dir():
                shutil.copyfile(reel.edit / name, to.edit / name)
    if reel.sounds.exists():
        shutil.copyfile(reel.sounds, to.sounds)
    for part in ("storyboard", "memes", "make"):
        _copy(reel.creative / part, to.creative / part)
    shutil.copyfile(reel.brief, to.brief)


def _kept(reel: Reel) -> tuple[list[Overlay], list[SoundEffect]]:
    """The entries that are the user's."""
    return (
        [e for e in read(reel.overlays, Overlays).overlays if e.by == "user"],
        [e for e in read(reel.sfx, SoundEffects).effects if e.by == "user"],
    )


# ---------- Claude, in the conversation ----------


def _signs(s: Path) -> tuple[float, str]:
    """The last sign of Claude, a request or what it wrote: when, and what it is about."""
    try:
        said = " ".join((s / paths.SIGN).read_text().split())[:80]
        return max((s / f).stat().st_mtime for f in paths.SIGNS), said
    except OSError:
        return 0, ""


def _handed_in(s: Path, n: int) -> dict | None:
    """What Claude hands in for the n-th time; None when it has stopped on the way.

    Waits for it.
    """
    f, quiet, told = s / paths.HANDED_IN.format(n), 0.0, False
    # Claude's first sign can be there before this begins. The next time, the one there is old
    last = _signs(s) if n else (0.0, "")
    if not last[0]:
        log.info("now waiting for Claude")
    while not f.exists():
        time.sleep(0.5)
        if (new := _signs(s)) != last:
            last, quiet, told = new, 0.0, False
            log.info("now %s", new[1] or "Claude is at it")
        quiet += 0.5  # counted, and not by a clock: it stands still while the computer sleeps
        if last[0] and not told and quiet > SILENT_S:
            told = True
            log.info("now quiet")
        if quiet > QUIET_S:
            return None
    return json.loads(f.read_text())


# ---------- bringing it back ----------


def _plain(s: Path, f: Path) -> Path | None:
    """A regular file of the staging folder, not too large.

    None when it is something else, or when a link is on the way.
    """
    try:
        if any(p.is_symlink() for p in (f, *f.parents) if p != s and p.is_relative_to(s)):
            return None
        st = f.lstat()
    except OSError:
        return None
    return f if stat.S_ISREG(st.st_mode) and st.st_size <= MOST_BYTES else None


def _only_plain(s: Path) -> None:
    """Take out of the staging folder's library what may not come back, as `_plain` says.

    Its pictures go into the edit and to the user.
    """
    if (library := s / "library").is_symlink():
        library.unlink()
    for f in library.rglob("*"):  # it goes into no folder that is a link
        if f.is_symlink() or f.is_file() and not _plain(s, f):
            f.unlink()


def _same(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()


class Proposal:
    """What Claude left in the staging folder, as far as it can be used.

    Its entries, their files and its scripts.
    """

    def __init__(self, s: Path, reel: Reel) -> None:
        self.s, self.at, self.edit = s, _staged(s), reel.edit
        self.refused: list[Refused] = []
        self.warnings: list[str] = []
        self.room = MOST_BYTES_IN_ALL
        self.pictures = {
            f"{home}/{f.name}": f
            for home, types in (("overlays", PICTURE_ENDINGS), ("sfx", SOUND_TYPES))
            for f in self._files(self.at.edit / home, types)
        }
        self.make = self._files(self.at.creative / "make", MAKE)
        self.mine, self.my_sounds = _kept(reel)
        theirs = self._entries("overlays", TypeAdapter(Overlay))
        sounds = self._entries("effects", TypeAdapter(SoundEffect))
        self.fate: dict[int, Overlay] = {}  # what each overlay of Claude's file is in the edit
        self.overlays = self._new(self.mine, theirs, self.fate)
        self.sounds = self._new(self.my_sounds, sounds, {})
        self.names: dict[str, str] = {}  # what a file is called here -> what Claude called it
        removed = read(reel.removed, Removed)
        theirs = self._own_names(
            theirs, [*self.mine, *self.my_sounds, *removed.overlays, *removed.effects]
        )
        # which overlay each sound goes with: the entry, as its number among those of one name
        # changes on the way
        self.goes_with: dict[int, Overlay | None] = {}
        for e in self.sounds:
            same = [o for o, name in theirs if name == e.overlay][e.nth - 1 :] if e.overlay else []
            if same:
                self.goes_with[id(e)] = self.fate.get(id(same[0]))
        self._point()

    def _files(self, folder: Path, types: Collection[str]) -> list[Path]:
        """The files directly in a folder of the staging folder that may come back."""
        if folder.resolve() != folder or not folder.is_dir():
            return []  # it was made a link
        out = []
        for f in sorted(folder.iterdir()):
            size = f.lstat().st_size
            if (
                f.name.startswith(".")
                or f.suffix.lower() not in types
                or not f.is_symlink()
                and f.is_dir()
            ):
                log.info("%s stays in the staging folder", f.relative_to(self.s).as_posix())
            elif not _plain(self.s, f) or size > self.room:
                self.warnings.append(f"{f.name} was not brought back: it is a link, or too large.")
            else:
                self.room -= size
                out.append(f)
        return out

    def _entries(self, field: str, model: TypeAdapter) -> list:
        """The entries of overlays.json or sfx.json that have the right format."""
        at = {"overlays": self.at.overlays, "effects": self.at.sfx}[field]
        out: list = []

        def refuse(raw: object, called: str, error: str) -> None:
            key = hashlib.sha1(json.dumps(raw, sort_keys=True).encode()).hexdigest()[:12]
            self.refused.append(Refused(key=key, name=called[:200], error=error[:500]))

        f = _plain(self.s, at)
        try:
            raw = json.loads(f.read_text())[field] if f else None
            if not isinstance(raw, list):
                raise ValueError(f"it has no list {field!r}")
        except (ValueError, KeyError, TypeError, RecursionError) as e:
            refuse(at.name, at.name, f"it cannot be read: {e!r}")
            return out
        for i, one in enumerate(raw):
            try:
                out.append(model.validate_python(one))
            except ValidationError as err:
                called = (
                    str((one.get("asset") or one.get("text")) if isinstance(one, dict) else "")
                    or f"{field}.{i}"
                )
                refuse(
                    one,
                    called,
                    "; ".join(
                        f"{'.'.join(map(str, x['loc'][1:] or x['loc']))}: {x['msg']}".strip(": ")
                        for x in err.errors()
                    ),
                )
        return out

    def _new(self, mine: list, theirs: list, fate: dict[int, Overlay]) -> list:
        """Claude's own entries.

        Those that are not the user's, nor one of the user's that it changed.
        """
        keys = {entry_key(e): e for e in mine}
        new = [e for e in theirs if entry_key(e) not in keys]
        fate |= {id(e): keys[k] for e in theirs if (k := entry_key(e)) in keys}
        there = {entry_key(e) for e in theirs}
        for e in mine:
            if entry_key(e) in there:
                continue
            changed = next(
                (x for x in new if type(x) is type(e) and name_of(x) == name_of(e)), None
            )
            if changed is not None:
                new = [x for x in new if x is not changed]
                fate[id(changed)] = e
            self.warnings.append(
                f"Claude {'changed' if changed is not None else 'took out'} your {name_of(e)}: "
                "it stays as you had it."
            )
        for e in new:
            e.by = "auto"
            fate[id(e)] = e
        return new

    def _own_names(self, theirs: list[Overlay], protected: list) -> list[tuple[Overlay, str]]:
        """Give a file of Claude's a name of its own when the edit has another one of that name.

        One that an entry of the user's shows or plays. Returns each overlay of Claude's file with
        the name it had there.
        """
        was = [(o, name_of(o)) for o in theirs]
        names = {name_of(e).lower() for e in protected if not isinstance(e, Text)}
        for asset, f in list(self.pictures.items()):
            have = self.edit / asset
            if asset.lower() not in names or not have.exists() or _same(have, f):
                continue
            taken = {a.lower() for a in self.pictures}
            to = next(
                a
                for n in count(2)
                if (a := f"{Path(asset).parent}/{f.stem}-{n}{f.suffix}").lower() not in taken
                and not (self.edit / a).exists()
            )
            self.pictures[to], self.names[to] = self.pictures.pop(asset), asset
            for e in (*self.overlays, *self.sounds):
                if not isinstance(e, Text) and e.asset == asset:
                    e.asset = to
        return was

    def _point(self) -> None:
        """Make each sound name its overlay as that one is called now.

        By its name, and its number among those of that name.
        """
        every = [*self.mine, *self.overlays]
        for e in self.sounds:
            if (o := self.goes_with.get(id(e))) is not None:
                same = [x for x in every if name_of(x) == name_of(o)]
                e.overlay, e.nth = name_of(o), 1 + next(i for i, x in enumerate(same) if x is o)

    def both(self) -> tuple[Overlays, SoundEffects]:
        """The edit's two files with the proposal in them.

        The user's entries come first, as they were.
        """
        return (
            Overlays(overlays=[*self.mine, *self.overlays]),
            SoundEffects(effects=[*self.my_sounds, *self.sounds]),
        )

    def copy(self, to: Path) -> None:
        """Its pictures and sounds into the folder `to`, for the check."""
        for asset, f in self.pictures.items():
            (to / asset).parent.mkdir(exist_ok=True)
            shutil.copyfile(f, to / asset)

    def reused(self, library: Path) -> list[Refused]:
        """Claude's overlays that name a meme of the library: every reel gets fresh ones.

        The user may still add one by hand.
        """
        # ponytail: by name, as Claude has no copy of them in its folder to give another name to
        memes, logos = (
            {f.stem.lower() for f in (library / d).glob("*")} for d in ("memes", "logos")
        )
        out = []
        for e in self.overlays:
            if isinstance(e, Text):
                continue
            stem = Path(self.names.get(e.asset, e.asset)).stem.lower()
            if stem in memes and not (isinstance(e, Icon) and stem in logos):
                out.append(
                    Refused(
                        key=entry_key(e),
                        name=e.asset,
                        error="it is a meme of the library, and those are not used again: "
                        "take it out, or find another one",
                    )
                )
        return out

    def refuse(self, found: list[Refused]) -> None:
        """Takes in what the check refused of it.

        (An entry of the user's that it refuses is not Claude's to mend.)
        """
        keys = {entry_key(e) for e in (*self.overlays, *self.sounds)}
        self.refused += [
            r.model_copy(update={"name": self.names.get(r.name, r.name)})
            for r in found
            if r.key in keys
        ]

    def drop_refused(self) -> None:
        """Take out what is refused, and the sounds that went with it."""
        keys = {r.key for r in self.refused}
        gone = {id(e) for e in self.overlays if entry_key(e) in keys}
        self.overlays = [e for e in self.overlays if id(e) not in gone]
        for e in self.sounds:
            o = self.goes_with.get(id(e))
            if e.overlay and entry_key(e) not in keys and (o is None or id(o) in gone):
                self.refused.append(
                    Refused(
                        key=entry_key(e),
                        name=name_of(e),
                        error=f"it goes with {e.overlay}, which is not there",
                    )
                )
        keys = {r.key for r in self.refused}
        self.sounds = [e for e in self.sounds if entry_key(e) not in keys]
        self._point()


def _asks(s: Path, warnings: list[str]) -> list[Ask]:
    asks = _staged(s).asks
    if not asks.exists():
        return []
    f, out = _plain(s, asks), []
    try:
        raw = json.loads(f.read_text()) if f else None
        if not isinstance(raw, list):
            raise ValueError
    except (ValueError, RecursionError):
        warnings.append("What Claude asked for could not be read.")
        return []
    for x in raw:
        try:
            out.append(Ask.model_validate(x))
        except ValidationError:
            warnings.append(
                "Something that Claude asked for could not be read: "
                f"{json.dumps(x, ensure_ascii=False)[:200]}"
            )
    return out


def _put(f: Path, to: Path, history: Path) -> None:
    """Copies f to `to`, whole or not at all. Another file that was there goes into the history."""
    if to.exists():
        if _same(f, to):
            return
        (old := history / to.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy2(to, old / to.name)
    to.parent.mkdir(parents=True, exist_ok=True)
    with writing(to) as part:
        shutil.copyfile(f, part)


def _made_by(asset: str, make: list[Path], library: Path) -> str | None:
    """What made a picture or a sound.

    The script that names it, or the list that a tool drew it from (web_search.Maker).
    """
    f = Path(asset)
    if any((library / d / f.name).exists() for d in ("memes", "logos", "sfx")):
        return None
    if any(p.name == f"{f.name}.json" for p in make):
        return f"make/{f.name}.json"
    scripts = {p.name: p.read_text(errors="replace") for p in make if p.suffix == ".py"}
    # icons.py may add the ".svg" itself
    for what in (rf"(?<![\w-]){re.escape(f.name)}", rf"""["']{re.escape(f.stem)}["']"""):
        if found := next((n for n, text in scripts.items() if re.search(what, text)), None):
            return f"make/{found}"
    return None


# ---------- the run ----------


def _begin(s: Path, reel: Reel, icons: IconStyle) -> str:
    kept, _ = _kept(reel)
    # an article that the owner kept is there already
    links = [x.url for x in news_article.links_of(reel) if not any(x.url in o.note for o in kept)]
    news = (
        NEWS.format(links="\n".join(f"  {x}" for x in links), how=news_article.NEWS)
        if links
        else ""
    )
    return BEGIN.format(
        at=s,
        desk=s.parent,
        run=s.name,
        search=web_search.SEARCH_REQUESTS,
        draw=make_assets.DRAW_REQUEST,
        scene=make_assets.SCENE_REQUEST,
        sound=make_assets.SOUND_REQUEST,
        news=news,
        style=STYLE.format(icons=icons) if icons != "hand" else "",
    )


def _unread(got: Proposal, tl: Timeline) -> list[Refused]:
    """The articles that nobody has the time to read, and what lies over one.

    (Of what the user kept, nothing is Claude's to mend.)
    """
    out, own = [], {id(e) for e in got.overlays}
    for e in got.overlays:
        if news_article.is_article(e) and (on := span(tl, e)) and news_article.too_short(*on):
            out.append(
                Refused(
                    key=entry_key(e),
                    name=e.asset,
                    error=(
                        f"it shows for {on[1] - on[0]:.1f} s: an article needs "
                        f"{news_article.READ_S:g} s at least"
                    ),
                )
            )
    for o, page, why in news_article.covered(tl, [*got.mine, *got.overlays]):
        out.append(
            Refused(key=entry_key(o), name=name_of(o), error=why)
            if id(o) in own
            else Refused(
                key=entry_key(page),
                name=page.asset,
                error=(
                    f"{name_of(o)} lies over it, which the owner kept: give the article another "
                    "moment"
                ),
            )
        )
    return out


def _into_edit(got: Proposal, pictures: Path, reel: Reel) -> list[Path]:
    """Put what the check let through into the edit. Returns what Claude made its files with.

    What was there before goes into the history first, so the user loses nothing.
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    history = next(
        h
        for n in count(1)
        if not (h := reel.creative / "history" / (stamp + (f"-{n}" if n > 1 else ""))).exists()
    )
    history.mkdir(parents=True)
    for f in (reel.overlays, reel.sfx, reel.report):
        if f.exists():
            shutil.copy2(f, history)
    # the files first: the edit never names one that is not there
    for e in (*got.overlays, *got.sounds):
        for name in () if isinstance(e, Text) else files_of(e):
            _put(pictures / name, reel.edit / name, history)
    made = [reel.creative / "make" / f.name for f in got.make]
    for f, to in zip(got.make, made):
        _put(f, to, history)
    ovl, sfx = got.both()
    save(reel.overlays, ovl, exclude_none=True)
    save(reel.sfx, sfx, exclude_none=True)
    return made


def run(reel: Reel, icons: IconStyle = "hand") -> Report:
    """The whole creative analysis of a project, into its edit and creative/report.json.

    icons: the style they are drawn in.
    """
    assert reel.root  # the command line takes a project only
    if wrong := Project.load(reel.root).problem():
        raise ValueError(wrong[1])
    (desk := desk_dir().resolve()).mkdir(parents=True, exist_ok=True)
    # held for as long as this runs: by that, the server knows it from one that a run before has
    # left
    with os_differences.making(desk, paths.WORK) as s:
        return _run(Path(s), reel, icons)


def _run(s: Path, reel: Reel, icons: IconStyle) -> Report:
    began = time.monotonic()
    library, at = library_dir(), _staged(s)
    log.info("step brief 1/4")
    brief.brief(reel, library)
    _stage(s, reel, library)
    trouble = []
    (s / "run.json").write_text(json.dumps({"project": reel.home.name, "icons": icons}))
    before = [f.read_bytes() for f in (at.overlays, at.sfx)]

    log.info("step claude 2/4")
    save_text(s / paths.BEGIN, _begin(s, reel, icons))
    tl, cut = brief.played(reel)
    with os_differences.making(reel.creative) as d:
        for n in range(TRIES + 1):
            hand = _handed_in(s, n)
            if hand is None:
                if before == [f.read_bytes() for f in (at.overlays, at.sfx)]:
                    raise RuntimeError(
                        "Claude did not answer. Your edit is as it was. Open the editor from a "
                        "conversation with Claude, and press the button again."
                    )
                trouble.append(
                    "Claude stopped before it was done: these are the ideas that it had by then."
                )
            log.info("step check 3/4")
            (pictures := Path(d) / str(n)).mkdir()
            _only_plain(s)
            got = Proposal(s, reel)
            # Claude's entries do not say which: each article lies on the next one
            news_article.on_patterns(
                got.overlays, patterns(s / "library"), sum(map(news_article.is_article, got.mine))
            )
            got.copy(pictures)
            # with what it found on the web
            found, _ = check.examine(reel, tl, cut, *got.both(), s / "library", pictures)
            # nobody would see those
            again = [
                *got.reused(library),
                *_unread(got, tl),
                *(Refused(key=x.key, name=x.name, error=x.why) for x in found.left_out),
            ]
            got.refuse(
                [*again, *(r for r in found.refused if r.key not in {x.key for x in again})]
            )
            if not got.refused or n == TRIES or hand is None:
                break
            log.info(
                "now Claude mends what the check refused: %s",
                ", ".join(r.name for r in got.refused),
            )
            save_text(
                s / paths.ANSWER.format(n),
                json.dumps(
                    {
                        "text": BACK.format(
                            refused="\n".join(f"- {r.name}: {r.error}" for r in got.refused)
                        )
                    }
                ),
            )
        got.drop_refused()
        save_text(
            s / paths.ANSWER.format(n),
            json.dumps(
                {
                    "done": True,
                    "text": OVER.format(
                        what="All of it is in the reel now."
                        if not got.refused
                        else (
                            "It is in the reel now, but for what the check still refused: "
                            f"{', '.join(r.name for r in got.refused)}."
                        )
                    ),
                }
            ),
        )

        log.info("step finish 4/4")
        warnings = [*trouble, *got.warnings]
        asks = _asks(s, warnings)
        was = [
            *read(reel.overlays, Overlays).overlays,
            *read(reel.sfx, SoundEffects).effects,
        ]
        made = _into_edit(got, pictures, reel)
        web_search.keep(
            s / "library", library, [e.asset for e in got.overlays if not isinstance(e, Text)]
        )
    reel.asks.write_text(json.dumps([a.model_dump() for a in asks], ensure_ascii=False, indent=1))
    report = Report(
        made_at=now(),
        icons=icons,
        minutes=round((time.monotonic() - began) / 60, 1),
        summary=str((hand or {}).get("summary") or "")[:4000],
        added=[
            Added(
                key=entry_key(e),
                kind=kind,
                name=name_of(e),
                note=e.note,
                made_by=None if isinstance(e, Text) else _made_by(e.asset, made, library),
            )
            for kind, entries in (("overlay", got.overlays), ("sound", got.sounds))
            for e in entries
        ],
        refused=got.refused,
        asks=asks,
        warnings=warnings,
        replaced=sum(e.by == "auto" for e in was),
        kept=sum(e.by == "user" for e in was),
    )
    save(reel.report, report)
    check.check(reel, library)
    log.info(
        "%d proposed, %d of the run before replaced, %d of yours kept, %d refused, in %s",
        len(report.added),
        report.replaced,
        report.kept,
        len(report.refused),
        reel.edit,
    )
    return report
