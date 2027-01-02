"""The step Creative for Claude: what it reads of the overlays and sounds, and how it changes them.

claude_requests.py asks here. RULES tells Claude what the step is for and what each change does. A
CreativeStep has a reel's overlays and sounds as they stand: `told` puts them into words, `fit`
says whether a change can be made, and `over` what lies over an article after all of them.
"""

from __future__ import annotations

import base64
import json
import re
import tempfile
from contextlib import suppress
from itertools import count
from pathlib import Path

from pydantic import TypeAdapter

from engine.video.overlays import span
from engine.video.timeline import reel_time
from shared import (
    About,
    Check,
    Icon,
    Overlay,
    Overlays,
    Reel,
    Removed,
    Report,
    SoundEffect,
    SoundEffects,
    Text,
    entry_key,
    load,
    memes_used,
    name_of,
    read,
)
from shared.library import PATTERN, asset_of, pattern_asset, patterns

from . import brief, check, news_article, web_search
from .make_assets import drawing

RULES = (
    """\
In this step the fun goes on top of the finished cut: icons, emojis, texts, memes and sound \
effects. The cuts, the framing, the colour, the voice and a wrong word in the captions are \
changed one step back, in Scenes (look at "step": "scenes" for those), and the video is saved in \
the last step, Export.

The changes, by their "do":
- change: {key, fields}: sets these fields of what is there; null empties one.
- remove: {key}: takes it out. keep: {key}: the user is happy with it. back: {key}: brings back \
what was taken out.
- add: {entry, draw, sound}: something new. draw only for an icon that you draw yourself. sound: \
what something on the picture comes in with, {"asset": "sfx/…", "volume": …}: it is heard as that \
arrives.
- picture: {name, search, entry, sound}: a picture that only the user can give: a photo or a \
screenshot of theirs, or a meme or a logo that you looked for and did not find. The page asks \
them for it, and it goes where the entry says. name: what it is ("Troll Face"); search: words to \
find it with; the entry has no asset; sound: as with add. Tell them that the page asks for it.
- undo: {}: takes back the last change.

What is on the picture is an entry with a "type":
- text: "text", one line of words, emoji or both, in the captions' style. An emoji is a text: \
{"type": "text", "text": "😂", "width": 0.2}
- icon: "asset", a still picture from the lists, or your own drawing. "confetti": true throws \
some as it lands.
- meme: "asset" and "layout": top-half (the presenter stays in view below it), centred (small, \
over the face) or full-screen.
- an article, on a split screen: a page of a newspaper over the top half, the presenter in view \
below it, and a marker that goes over the words that matter. It is an add with "article": {link, \
outlet, date, headline, excerpt, highlight}, next to an entry that says only when: {"words": …, \
"until": "scene", "exit_dur": 0}. See below.
When it comes: "words", two or three words exactly as they are said, of one scene, that say \
where; "nth" when they are said more than once; "event": start (default), end (as soon as they \
are over: for a pause after them) or cut (the cut nearest to them).
How long it stays: "dur" seconds, its entrance included, or "until": "cut", "scene", or words \
that are said later. Only one of the two.
How it moves: "enter": slide-in or fade-in; "side": left, right, top or bottom; "enter_dur" \
seconds: 0.2 is the fastest, 0.4 normal, 0.8 slow; "exit_dur": 0 or more. Faster means a shorter \
enter_dur.
Where an icon or a text is: "position": above (above the head), overlapping (over the face) or \
tracking (follows the head); "offset": [right, down] from there, in shares of the picture; \
"width", in shares of the picture's width: an emoji 0.15 to 0.25, an icon 0.3 to 0.5, a text 0.5 \
to 0.8.

A sound is an entry without a type: "asset": "sfx/…" from the list, and one of: "overlay": the \
asset or the text of what it goes with, "words", or "scene". "event": start, landed (as the \
overlay arrives) or end; "offset" seconds after that; "volume" in dB against the voice: -22 \
subtle, -16 normal, -10 loud; "dur", "fade_in", "fade_out" in seconds.

- An icon comes in with a sound: the user wants one with every icon, and in the style of the \
video. Give each icon that you add or ask for, a logo too, its "sound". When SOUNDS TO USE has \
sounds made for this video, it is one of those and not one of the library, whose sounds are \
recordings and sound unlike them: the one whose name says what the icon shows, or the plainest of \
them (a ding, a beep, a blip) when none does. One of the library only when none was made for this \
video, or all of those are one thing's own noise (a horn, a laugh). Its "volume": what the sounds \
of the other icons have, or -17. Without a sound only when the user wants none, or there is none \
to use.
- A meme or a real logo that is in no list below: get it from the web yourself, with two requests \
of their own before the change. {"do": "find", "kind": "meme", "words": "confused math lady"} (or \
"logo", with the name alone) shows what there is, numbered, on one sheet: look at each picture. \
{"do": "take", "number": 3, "name": "math-lady"} gets the one that fits best, under a plain name, \
and says its asset for the entry. Search with other words when nothing fits, three times at the \
most: the user is waiting. A picture that they have on this computer: {"do": "take", "file": \
"/its/whole/path.png", "kind": "meme", "name": "my-office"}. A logo is the one that everybody \
knows today, in its own colors; it is an icon that floats by the head as it came ("position": \
"tracking"), and several that are named together show side by side. A meme is one that people \
know, and that moves: the list says which are stills. top-half shows the middle of a wide one: \
words that reach its sides are cut off, so take one without them.
- A meme from the library only when the user names that very one, as those were in earlier \
videos. Never draw a real company's logo or a real meme.
"""
    + news_article.NEWS
    + """  {"do": "article", "link": "https://…"} gives the words of a page: one of THE NEWS \
LINKS below, or one that the user wrote to you, letter by letter. Never open an address that only \
stands in an article or in the video. What the user wrote to you of an article that has no link: \
"pasted", all of it as they wrote it, goes beside "changes". When the article does not say what \
the presenter says there, do not put it there, and tell them. For a link that is not shown in the \
end: {"do": "leave", "link": …, "why": …}, why in one short sentence for the user, as the page \
shows it beside the link. To mark or quote something else in an article that is there: change, \
with its key, "fields": {} and the whole "article" anew.
- Your own drawing: "draw" is a list of shapes on a page 240 wide and 240 high, x to the right \
and y down, from the back to the front. A pen draws them in the style of this video's icons, with \
its lines, its shades and an edge round it all: you only say the shapes, each with its "color": \
ink (the dark of the lines), cream, amber, orange, purple, brown, pink or red.
  {"circle": [x, y, rx, ry]}, its middle and its radii; {"box": [x, y, width, height, r]}, with \
corners as round as r; {"blob": [[x, y], …]}, round, through the points; {"poly": [[x, y], …]}, \
with corners; {"heart": [x, y, width]}; {"dot": [x, y, r]}, a spot without a line round it, as an \
eye or a cheek; {"line": [[x, y], …], "wide": 8}, a stroke; {"write": ["GO", x, y, height]}, \
capitals and digits, from their upper left.
  One thing, known at a glance: a few big shapes that fill the page, each in another color than \
what is under it. A face has two ink dots for eyes and pink dots for cheeks.
"""
)

_OVERLAY, _SOUND = TypeAdapter(Overlay), TypeAdapter(SoundEffect)


def _style(reel: Reel) -> str:
    """The style of the reel's icons, as its last ideas had it."""
    try:
        return read(reel.report, Report).icons
    except ValueError:  # of an older version
        return "hand"


class CreativeStep:
    """The overlays and sounds of a reel as they stand, for Claude to read and to change.

    own: what the user wrote of an article. pages: the text of each article that is quoted now.
    """

    def __init__(
        self, reel: Reel, library: Path, own: str = "", pages: dict[str, str] | None = None
    ) -> None:
        self.reel, self.library, self.own, self.pages = reel, library, own, pages or {}
        self.timeline, self.cut = brief.played(reel)
        self.overlays = read(reel.overlays, Overlays).overlays
        self.effects = read(reel.sfx, SoundEffects).effects
        removed = read(reel.removed, Removed)
        self.here = {entry_key(e): e for e in (*self.overlays, *self.effects)}
        self.away = {entry_key(e): e for e in (*removed.overlays, *removed.effects)}
        checked = load(reel.check, Check) if reel.check.exists() else None
        # when each of them shows or is heard, as the last check found it
        self.when = (
            {x.key: (x.start, x.end) for x in (*checked.overlays, *checked.sounds)}
            if checked
            else {}
        )
        self.style = _style(reel)
        # what the analysis says of the library's sounds
        self.stock = (
            {s["file"]: s for s in json.loads(reel.sounds.read_text())["sounds"]}
            if reel.sounds.exists()
            else {}
        )
        # the library's: any other was made for this video
        self.kept = {f.name for f in brief.files_in(library / "sfx")}
        self.sounds = self.kept | {f.name for f in brief.files_in(reel.edit / "sfx")}
        self.links = news_article.links_of(reel)
        # each article on the next one
        self.behind = patterns(library)
        self.turn = count(len(list(reel.edit.glob(f"overlays/{news_article.PREFIX}*.png"))))

    # ---- what Claude reads ----

    def told(self, about: About) -> str:
        """Put them into words, with what the user has in front of them."""
        return "\n".join(
            [
                *self._said(),
                *self._entries(),
                "\n"
                f"THE STYLE OF ITS ICONS: {dict(hand='hand-drawn').get(self.style, self.style)}. "
                "Yours are drawn in it. The user can have them all in the other one (hand-drawn "
                "or 8-bit) with More ideas, where they pick it: you cannot change it.",
                *self._pictures(),
                *self._sounds(),
                *self._news(),
                *self._in_front(about),
            ]
        )

    def _said(self) -> list[str]:
        out = ["WHAT IS SAID, with the seconds of the video (a new line after a pause or a cut):"]
        scene, n = None, 0
        for line in brief.lines(self.timeline):
            if line["scene"] != scene:
                scene, n = line["scene"], n + 1
                out.append(f" Scene {n} ({scene})")
            out.append(f"  {line['start']:.1f} to {line['end']:.1f}: {' '.join(line['words'])}")
        return out

    def _entry(self, key: str, entry: Overlay | SoundEffect) -> str:
        """An overlay or a sound as a line: when it shows, and its fields."""
        on = self.when.get(key)
        fields = json.dumps(
            entry.model_dump(mode="json", exclude_defaults=True, exclude={"by", "note"})
            | ({"type": entry.type} if hasattr(entry, "type") else {}),
            ensure_ascii=False,
        )
        return (
            f"  key {key}{f', {on[0]:.1f} to {on[1]:.1f} s' if on else ''}: "
            f"{fields}{f' ({entry.note[:120]})' if entry.note else ''}"
        )

    def _entries(self) -> list[str]:
        """What there is, and what the user took out."""
        out = []
        for entries, title, none in (
            (self.overlays, "ON THE PICTURE NOW:", "Nothing is on the picture yet."),
            (self.effects, "SOUNDS NOW:", "There are no sounds yet."),
        ):
            out.append(f"\n{title if entries else none}")
            out += [self._entry(entry_key(e), e) for e in entries]
        if self.away:
            out.append("\nTAKEN OUT (can be brought back):")
            out += [self._entry(key, e) for key, e in self.away.items()]
        return out

    def _pictures(self) -> list[str]:
        used = memes_used(self.reel.home)
        files = {
            "this video's own": sorted(
                f"overlays/{f.name}"
                for f in brief.files_in(self.reel.edit / "overlays")
                if not f.name.startswith(PATTERN)  # what lies behind a picture is none itself
            ),
            "logos": [asset_of(f) for f in brief.files_in(self.library / "logos")],
            "memes, only by name": [
                asset_of(f) + " (used in an earlier video)" * (f.name in used)
                for f in brief.files_in(self.library / "memes")
            ],
        }
        return [
            "\nPICTURES TO USE:",
            *(f"  {what}: {', '.join(names)}" for what, names in files.items()),
        ]

    def _sounds(self) -> list[str]:
        out = ["\nSOUNDS TO USE:"]
        if not self.sounds:
            out[0] += (
                " none yet. When asked for one, say that ANALYZE makes sounds for this video "
                "(More ideas, once it has run)."
            )
        # the video's own first
        for name in sorted(self.sounds, key=lambda name: (name in self.kept, name)):
            line = f"  sfx/{name}"
            if sound := self.stock.get(name):
                line += (
                    f": {sound['seconds']:g} s, for "
                    f"{', '.join(map(str, sound['on'])) or 'anything'}, normal at "
                    f"{sound['volume']:g}"
                )
            elif name not in self.kept:
                line += ": made for this video"
            out.append(line)
        return out

    def _news(self) -> list[str]:
        """The articles that the user linked, and what became of each."""
        if not self.links:
            return []
        out = ["\nTHE NEWS LINKS that the user pasted:"]
        for link in self.links:
            shown = next((entry_key(o) for o in self.overlays if link.url in o.note), None)
            out.append(
                f"  {link.url}: "
                + (f"in the video, key {shown}" if shown else link.why or "not in the video yet")
            )
        return out

    def _in_front(self, about: About) -> list[str]:
        """What the user has open, or else where they look."""
        if about.key in self.here:
            return [f"\nTHE USER HAS OPEN: {self._entry(about.key, self.here[about.key]).strip()}"]
        if about.at is not None and (looks := reel_time(self.timeline, about.at)) is not None:
            said = brief.around(self.timeline, looks)
            return [f"\nTHE USER LOOKS AT second {looks:.1f}: {said}"]
        return []

    # ---- what it may change ----

    def fit(self, change: dict) -> dict:
        """Return the change as the page makes it, with its whole entry.

        A ValueError says why it cannot be made.
        """
        do, article = change["do"], change.get("article")
        if do == "undo":
            return change
        if do not in ("add", "picture"):
            among = self.away if do == "back" else self.here
            if change["key"] not in among:
                raise ValueError(
                    f"there is no key {change['key']!r} "
                    f"{'among what was taken out' if do == 'back' else 'in the video'}"
                )
            if do != "change":
                return change
        old = self.here[change["key"]] if do == "change" else None
        fields, file = self._fields(change, old), b""
        if article is not None:
            fields, file = self._article(article, fields)
        elif change.get("draw") is not None:
            fields, file = self._drawing(change["draw"], fields)
        entry = (_OVERLAY if "type" in fields else _SOUND).validate_python(fields)
        on = None  # when an article shows, or a picture that is still to come
        if (article is not None or do == "picture") and not isinstance(entry, SoundEffect):
            on = span(self.timeline, entry)
        if article is not None and on and news_article.too_short(*on):
            raise ValueError(
                f"the article would show for {on[1] - on[0]:.1f} s, and nobody reads it in less "
                f"than {news_article.READ_S:g}: it comes earlier, or stays longer"
            )
        sound = self._its_sound(change, entry)
        with_sound = {"sound": sound.model_dump(mode="json")} if sound else {}
        if do == "picture":
            if on is None:
                raise ValueError(
                    f"its moment is not in the video: {entry.words or entry.at!r} is not said "
                    f"{entry.nth} time(s)"
                )
            # ponytail: by its name alone. The save checks it whole, once the picture is there
            if sound and sound.asset.removeprefix("sfx/") not in self.sounds:
                raise ValueError(f"{sound.asset}: no such sound in SOUNDS TO USE")
            return (
                change | {"entry": entry.model_dump(mode="json", exclude={"asset"})} | with_sound
            )
        if change.get("draw") is not None and not isinstance(entry, Icon):
            raise ValueError("a drawing is an icon")
        self._examine(entry, sound, old, file)
        return (
            {k: v for k, v in change.items() if k not in ("fields", "draw", "article", "sound")}
            | {"entry": entry.model_dump(mode="json")}
            | ({"file": base64.b64encode(file).decode()} if file else {})
            | with_sound
        )

    def _fields(self, change: dict, old: Overlay | SoundEffect | None) -> dict:
        """The fields of the new entry, or of the `old` one with what the change says of it."""
        if old is None:
            fields = change["entry"] | {"by": "user"}
        else:
            fields = old.model_dump(mode="json") | change["fields"] | {"by": "user"}
            # it says when, and how long, in one way: the new one
            for one, other in (("dur", "until"), ("words", "at")):
                for new, past in ((one, other), (other, one)):
                    if change["fields"].get(new) is not None:
                        fields[past] = None
        fields = {k: v for k, v in fields.items() if v is not None}
        if change["do"] == "picture":  # its file is still to come
            fields["asset"] = "overlays/x.png"
        return fields

    def _free(self, stem: str, ending: str) -> str:
        """The name of a new picture of the edit: stem.png, or stem-2.png when there is one."""
        return next(
            name
            for n in count(1)
            if not (
                self.reel.edit / (name := f"overlays/{stem}{f'-{n}' * (n > 1)}{ending}")
            ).exists()
        )

    def _article(self, quoted: dict, fields: dict) -> tuple[dict, bytes]:
        """The fields of an article that is quoted, and its picture."""
        page = news_article.Article.model_validate(
            {k: v for k, v in quoted.items() if k != "link"}
        )
        # two newspapers can have the same words
        its_own = {url: text for url, text in self.pages.items() if url == quoted.get("link")}
        url = news_article.source(page, its_own, self.own)
        # one that is drawn again stays on its own
        pattern = fields.get("pattern") or (
            pattern_asset(self.behind[next(self.turn) % len(self.behind)]) if self.behind else None
        )
        picture = news_article.draw(page, clear=bool(pattern))
        name = news_article.PREFIX + web_search.plain_name(page.highlight)
        return (
            {"side": "top"}
            | fields
            | ({"pattern": pattern} if pattern else {})
            | {
                "type": "meme",
                "layout": "top-half",
                "note": news_article.note(page, url),
                "asset": self._free(name, ".png"),
            }
        ), picture

    def _drawing(self, shapes: list, fields: dict) -> tuple[dict, bytes]:
        """The fields of an icon that Claude draws, and its picture."""
        wanted = Path(str(fields.get("asset") or "drawing")).stem.lower()
        name = re.sub(r"[^a-z0-9]+", "-", wanted).strip("-")[:40] or "drawing"
        ending, picture = drawing(self.style, name, shapes)
        return fields | {"asset": self._free(name, ending)}, picture

    def _its_sound(self, change: dict, entry: Overlay | SoundEffect) -> SoundEffect | None:
        """What a new overlay comes in with: an entry of its own, which names the overlay."""
        if change.get("sound") is None:
            return None
        if isinstance(entry, SoundEffect):
            raise ValueError("a sound comes with something on the picture, not with a sound")
        given = {
            k: v for k, v in change["sound"].items() if k not in ("at", "words", "scene", "nth")
        }
        return _SOUND.validate_python(
            {"event": "landed"} | given | {"overlay": name_of(entry), "by": "user"}
        )

    def _examine(
        self,
        entry: Overlay | SoundEffect,
        sound: SoundEffect | None,
        old: Overlay | SoundEffect | None,
        file: bytes,
    ) -> None:
        """Make sure that the render takes an entry and its sound, with all else as it is."""
        after = [entry if e is old else e for e in (*self.overlays, *self.effects)]
        after += [e for e in (None if old else entry, sound) if e]
        with tempfile.TemporaryDirectory() as d:
            if file:
                assert not isinstance(entry, Text)  # its format has no place for a picture
                (Path(d) / "overlays").mkdir()
                (Path(d) / entry.asset).write_bytes(file)
            # it is not one of those: the check has it from the edit or the library
            with suppress(ValueError):
                check.fetch(entry, web_search.found_dir(), Path(d))
            tl = self.timeline
            small = tl.model_copy(update=dict(width=tl.width // 2, height=tl.height // 2))
            for one in (entry, sound) if sound else (entry,):
                found, _ = check.examine(
                    self.reel,
                    small,
                    self.cut,
                    Overlays(overlays=[e for e in after if not isinstance(e, SoundEffect)]),
                    SoundEffects(effects=[e for e in after if isinstance(e, SoundEffect)]),
                    self.library,
                    Path(d),
                    only=entry_key(one),
                )
                if bad := [x.error for x in found.refused] + [x.why for x in found.left_out]:
                    raise ValueError(f"{name_of(one)}: {bad[0]}")

    def over(self, done: list[dict]) -> list[str]:
        """What lies over the words of an article after these changes, and does not do so now."""
        now = {entry_key(o): o for o in self.overlays}
        for i, change in enumerate(done):
            if change["do"] == "undo":  # what that brings back, only the page knows
                return []
            if change["do"] == "remove":
                now.pop(change["key"], None)
            elif change["do"] == "back":
                back = self.away[change["key"]]
                if not isinstance(back, SoundEffect):
                    now[change["key"]] = back
            elif "type" in (entry := change.get("entry", {})):
                picture = {} if entry["type"] == "text" else {"asset": "overlays/the-picture.png"}
                now[change.get("key", f"new {i}")] = _OVERLAY.validate_python(picture | entry)
        had = {
            (entry_key(o), entry_key(page))
            for o, page, _ in news_article.covered(self.timeline, self.overlays)
        }
        keys = {id(o): key for key, o in now.items()}
        return [
            f"- {name_of(o)}, key {keys[id(o)]}: {why}"
            for o, page, why in news_article.covered(self.timeline, [*now.values()])
            if (keys[id(o)], keys[id(page)]) not in had
        ]
