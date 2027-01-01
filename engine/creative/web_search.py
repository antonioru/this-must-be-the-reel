"""What Claude looks for on the web, and what it makes, by requests of a few words each.

The requests come through `reel ask`: real logos and memes, the words of an article, and drawings,
animated scenes and sounds in the reel's style.

Claude has read the user's recording and script, so it gives no address here: it gives a few words
and a number, and the addresses are made here, to the sites of HOSTS and no other. The one
exception is an article of the user's own list of links (links.json), which the page shows.

find
    The words, to each site that has such pictures: what they have, numbered, on one sheet.
take
    The picture of a number, whole and as it came, into <folder>/logos/ or <folder>/memes/: only
    what is a picture by its content, and under a name that is free, as an edit finds a picture by
    its name. Or a picture that the user has on this computer.
keep
    What was found and shows in a reel, into the user's library: a logo is there for the next reel,
    and a meme counts as used.
article
    The text of a page that the user linked, to quote from.
draw, scene, sound, quote
    What Claude makes for a reel's ideas (make_assets.py, news_article.py), into the edit of the
    folder where it works.
"""

from __future__ import annotations

import html
import json
import logging
import ntpath
import re
import subprocess
import sys
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from itertools import islice
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import cv2
import numpy as np
from pydantic import ValidationError

from engine.ffmpeg import decoded
from engine.video.overlays import draw_svg, quick_edges
from shared import desk_dir, os_differences
from shared.library import asset_of, comes_from

from . import make_assets
from . import news_article as news
from .brief import contact_sheet, files_in, on_grey

log = logging.getLogger(__name__)

HOSTS = re.compile(
    r"https://((media\.)?(giphy|tenor)\.com|(i\.)?imgflip\.com|api\.iconify\.design|"
    r"(commons|upload|thumb)\.wikimedia\.org)/[!-~]*"
)
CURL = ["curl"]  # tests replace it with a stand-in
MOST = 20 * 10**6  # bytes of one picture
EACH = 6  # how many pictures of each site a sheet has
# a stranger's SVG is drawn by a program of its own, which ends by itself: a short one can keep
# resvg busy for hours, or bring it down
SVG = """import faulthandler, sys, resvg_py
faulthandler.dump_traceback_later(float(sys.argv[1]), exit=True)
sys.stdout.buffer.write(bytes(resvg_py.svg_to_bytes(svg_string=sys.stdin.read(), width=480, \
height=480, dpi=96)))  # without dpi, a length in mm is 0"""
# seconds that it has. ponytail: its memory has no limit but this one: masks in masks take 2 GB by
# then
SVG_S = 5
Hit = tuple[str, str, str]  # what a site calls a picture, and its addresses: small, and whole
# a day, as a page writes it
WHEN = re.compile(
    r"\b\d{1,2}\W{1,2}\w{1,10}\W{1,2}20\d\d\b|\b[^\W\d_]{3,10}\W{1,2}\d{1,2}\W{1,2}20\d\d\b"
)


def _get(url: str) -> bytes:
    """What is at an address; nothing when there is no answer.

    A redirect is not followed: it could lead anywhere.
    """
    if not HOSTS.fullmatch(url):
        log.warning("not opened: %s", url[:200])
        return b""
    return _curl(url)


def _curl(url: str, *how: str) -> bytes:
    r = subprocess.run(
        [
            *CURL,
            "-q",
            *os_differences.curl_options(),
            "-sS",
            "-f",
            "-g",
            "--proto",
            "=https",
            "-m",
            "20",
            "--max-filesize",
            str(MOST),
            "-A",
            "reel-pipeline",
            *how,
            "--",
            url,
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    if r.returncode:
        log.warning("%s: %s", url[:200], r.stderr.decode(errors="replace").strip())
    return b"" if r.returncode else r.stdout


def _page(url: str) -> str:
    return _get(url).decode(errors="replace")


def _json(url: str) -> dict:
    return json.loads(_get(url) or b"{}")


def article(url: str) -> str:
    """The text of a page that the user linked.

    The names and the date it gives itself, then its headings and paragraphs, a line each. Nothing
    when it does not open. A link is often a short one, so a redirect is followed: the address
    carries nothing of ours.
    """
    at = re.sub(r"^http:", "https:", url)
    how = ("-L", "--max-redirs", "5", "--proto-redir", "=https")
    # some sites let in only the programs that they know
    page = (_curl(at, *how) or _curl(at, "-A", "curl/8", *how)).decode(errors="replace")
    # ponytail: read by its tags as they stand in the page; one that a program builds in the
    # browser gives little, and Claude opens it itself (claude_requests.py)
    told = [
        m[1]
        for tag in re.findall(
            r"<meta\b[^>]*(?:og:site_name|published_time|[\"']author[\"'])[^>]*>", page, re.I
        )
        if (m := re.search(r'content="([^"]*)"', tag))
    ]
    for data in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        told += re.findall(r'"(?:datePublished|name)"\s*:\s*"([^"]+)"', data)
    if not any(re.match(r"20\d\d-", x) for x in told):  # it only stands beside the headline
        told += WHEN.findall(
            re.sub(
                r"(?si)<(script|style)\b.*?</\1>|<[^>]*>", " ", page[page.lower().find("<h1") :]
            )[:5000]
        )[:1]
    # often with the newspaper's name
    told = [*re.findall(r"<title\b[^>]*>([^<]*)", page, re.I)[:1], *told]
    said = [
        x for _, x in re.findall(r"<(h1|h2|p|blockquote)\b[^>]*>(.*?)</\1>", page, re.S | re.I)
    ]
    lines = (
        " ".join(html.unescape(re.sub(r"<[^>]*>", "", re.sub(r"<br\b[^>]*>", " ", x))).split())
        for x in ["; ".join(dict.fromkeys(told[:12])), *said]
    )
    return "\n".join(filter(None, dict.fromkeys(lines)))[:30_000]


# ---------- the sites ----------

# ponytail: the memes are read out of the sites' own search pages, as their programs' doors want a
# key. When a page changes its shape its site finds nothing, and the others still do


def _giphy(words: str) -> Iterator[Hit]:
    for gif in dict.fromkeys(
        re.findall(
            r"giphy\.com/gifs/([A-Za-z0-9-]+)",
            _page(f"https://giphy.com/search/{plain_name(words)}"),
        )
    ):
        name, _, key = gif.rpartition("-")
        yield (
            name,
            f"https://media.giphy.com/media/{key}/200w_d.gif",
            f"https://media.giphy.com/media/{key}/giphy.gif",
        )


def _tenor(words: str) -> Iterator[Hit]:
    page = _page(f"https://tenor.com/search/{plain_name(words)}-gifs")
    for key, name in dict.fromkeys(
        re.findall(r"media\.tenor\.com/([A-Za-z0-9_-]+)AAAAM/([A-Za-z0-9_-]+)\.gif", page)
    ):
        yield (
            name,
            f"https://media.tenor.com/{key}AAAAM/{name}.gif",
            f"https://media.tenor.com/{key}AAAAC/{name}.gif",
        )


def _imgflip(words: str) -> Iterator[Hit]:
    page = _page(f"https://imgflip.com/memesearch?{urlencode({'q': words})}")
    for name, file in re.findall(
        r'alt="([^"]*)" src="//i\.imgflip\.com/4/([a-z0-9]+\.[a-z]+)"', page
    ):
        yield (
            html.unescape(name).removesuffix(" Meme Template"),
            f"https://i.imgflip.com/4/{file}",
            f"https://i.imgflip.com/{file}",
        )


def _iconify(words: str) -> Iterator[Hit]:
    sets = ["logos", "thesvg-color", "selfhst", "simple-icons"]  # those in colour first
    asked = {"query": words, "limit": 32, "prefixes": ",".join(sets)}
    found = _json(f"https://api.iconify.design/search?{urlencode(asked)}")
    for icon in sorted(found.get("icons", []), key=lambda x: sets.index(x.partition(":")[0])):
        url = f"https://api.iconify.design/{icon.replace(':', '/')}.svg"
        yield icon, url, url


def _commons(words: str) -> Iterator[Hit]:
    asked = {
        "action": "query",
        "format": "json",
        "generator": "prefixsearch",
        "gpsnamespace": 6,
        "gpslimit": EACH,
        "gpssearch": f"{words} logo",
        "prop": "imageinfo",
        "iiprop": "url",
        "iiurlwidth": 250,
    }
    found = (
        _json(f"https://commons.wikimedia.org/w/api.php?{urlencode(asked)}")
        .get("query", {})
        .get("pages", {})
    )
    for x in sorted(found.values(), key=lambda x: x["index"]):
        if x["title"].lower().endswith((".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif")):
            yield (
                x["title"].removeprefix("File:"),
                x["imageinfo"][0]["thumburl"],
                x["imageinfo"][0]["url"],
            )


SITES = {"logo": (_iconify, _commons), "meme": (_giphy, _tenor, _imgflip)}


# ---------- pictures ----------


def plain_name(name: str) -> str:
    """A name in small letters, digits and hyphens; empty when nothing of it is left."""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()  # é is an e
    return "-".join(re.findall(r"[a-z0-9]+", name.lower()))[:40].strip("-")


def _stem(name: str) -> str:
    """A file's name without its ending, from what Claude calls it."""
    # con, aux, nul…: with any ending, Windows takes them for a device
    if not (stem := plain_name(name)) or ntpath.isreserved(stem):
        raise ValueError(
            "the name is a few plain words, and not one that Windows keeps for itself, as con, "
            "aux and nul"
        )
    return stem


def _ending(data: bytes) -> str:
    """The ending that a picture has, by its content."""
    for ending, it_is in (
        (".gif", data[:4] == b"GIF8"),
        (".png", data[:4] == b"\x89PNG"),
        (".jpg", data[:3] == b"\xff\xd8\xff"),
        (".webp", data[:4] == b"RIFF" and data[8:12] == b"WEBP"),
        (".svg", re.search(rb"<svg[\s>]", data[:4000])),
    ):
        if it_is:
            return ending
    raise ValueError("it is not a picture")


def _frames(data: bytes) -> tuple[list[np.ndarray], float]:
    """A picture's frames, on grey, and how long they take in seconds: 0 for a still."""
    if _ending(data) == ".svg":
        if re.search(
            rb"<(script|foreignObject)|\son\w+\s*=|javascript:|href\s*=\s*[\"'](?!#|data:)",
            data,
            re.I,
        ):
            # the page shows it too
            raise ValueError("it is an SVG with a program or a link in it")
        r = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-c", SVG, str(SVG_S)],
            input=data.decode(errors="replace").encode(),
            capture_output=True,
        )
        if r.returncode:
            raise ValueError("it is not a picture that can be drawn")
        return [on_grey(decoded(r.stdout))], 0
    # ponytail: all its frames in memory, about 100 MB for 5 s of a GIF 480 px wide
    ok, moving = cv2.imdecodeanimation(np.frombuffer(data, np.uint8))
    if not ok or not moving.frames:
        raise ValueError("it is not a picture that can be read")
    return [on_grey(f) for f in moving.frames], sum(moving.durations) / 1000 * (
        len(moving.frames) > 1
    )


def _cell(img: np.ndarray, size: int, label: str = "") -> np.ndarray:
    """A picture in the middle of a square, `label` in its corner."""
    k = size / max(img.shape[:2])
    img = cv2.resize(
        img,
        (max(1, round(img.shape[1] * k)), max(1, round(img.shape[0] * k))),
        interpolation=cv2.INTER_AREA,
    )
    out = np.full((size, size, 3), 128, np.uint8)
    y, x = (size - img.shape[0]) // 2, (size - img.shape[1]) // 2
    out[y : y + img.shape[0], x : x + img.shape[1]] = img
    if label:
        cv2.rectangle(out, (0, 0), (14 * len(label) + 8, 28), (0, 0, 0), -1)
        cv2.putText(
            out, label, (4, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA
        )
    return out


class Web:
    """What `find` found, by its number, and where `take` puts it.

    Between two requests, the folder's found.json has the numbers.
    """

    def __init__(self, folder: Path, *taken: Path) -> None:
        self.folder = folder.resolve()
        self.taken = (self.folder / "logos", self.folder / "memes", *taken)
        self.list = self.folder / "found.json"
        # (kind, the whole picture's address): number 1 is the first
        self.found: list[tuple[str, str]] = []
        with suppress(OSError, ValueError):
            self.found = [
                (kind, url) for kind, url in json.loads(self.list.read_text()) if kind in SITES
            ]

    def find(self, kind: str, words: str) -> tuple[str, np.ndarray | None]:
        """Look for a logo or a meme by a few words. Returns what to tell Claude, and the sheet."""
        words = re.sub(r" logo$", "", " ".join(words.split())[:80], flags=re.I)
        if not plain_name(words) or kind not in SITES:
            raise ValueError("kind is logo or meme, and words are a few plain words")

        def of(site: Callable[[str], Iterator[Hit]]) -> list[tuple[str, str, bytes]]:
            hits: list[Hit] = []
            # another shape than it had
            with suppress(ValueError, KeyError, TypeError, AttributeError):
                hits += islice(site(words), EACH)
            return [
                (f"{name} ({site.__name__[1:]})", whole, _get(small))
                for name, small, whole in hits
            ]

        said, cells = [], []
        with ThreadPoolExecutor(len(SITES[kind])) as at_once:  # one request at a time to each site
            for name, whole, small in (x for hits in at_once.map(of, SITES[kind]) for x in hits):
                with suppress(ValueError):
                    frames, seconds = _frames(small)
                    self.found.append((kind, whole))
                    said.append(
                        f"{len(self.found)}: {' '.join(name.split())[:80]}"
                        + ", a still" * (kind == "meme" and not seconds)
                    )
                    three = (
                        [frames[round(i * (len(frames) - 1) / 2)] for i in range(3)]
                        if kind == "meme"
                        else frames
                    )
                    cells.append(
                        np.hstack(
                            [
                                _cell(f, 150, str(len(self.found)) if i == 0 else "")
                                for i, f in enumerate(three)
                            ]
                        )
                    )
        if not cells:
            return f"Nothing was found for {words!r}. Try other words, or fewer.", None
        self.folder.mkdir(parents=True, exist_ok=True)
        self.list.write_text(json.dumps(self.found))
        return "\n".join(
            [
                f"Found for {words!r}"
                + ", three frames of each:" * (kind == "meme")
                + ":" * (kind == "logo"),
                *said,
            ]
        ), contact_sheet(cells, 3 if kind == "meme" else 6)

    def take(
        self, name: str, number: int | None = None, file: str = "", kind: str = ""
    ) -> tuple[str, np.ndarray]:
        """The picture of a number, or the file of a logo or a meme that the user has."""
        name = _stem(name)
        if file:
            if kind not in SITES:
                raise ValueError("a picture of the user's own needs its kind: logo or meme")
            if not (f := Path(file).expanduser()).is_file() or f.stat().st_size > MOST:
                raise ValueError(
                    f"there is no picture at {file}, or it is larger than {MOST // 10**6} MB"
                )
            url, data = str(f), f.read_bytes()
        else:
            if number is None or not 1 <= number <= len(self.found):
                raise ValueError(f"there is no number {number}: find some first")
            kind, url = self.found[number - 1]
            data = _get(url)
        frames, seconds = _frames(data)
        h, w = frames[0].shape[:2]
        if h > 30 * w:
            # a reel draws it by its width: 1 x 9999 would take 9 GB there
            raise ValueError("it is more than 30 times as high as wide")
        for f in (f for folder in self.taken for f in files_in(folder)):
            # "cat-2" is known as the library's "cat"
            its, meme = f.stem.lower(), kind == "meme" and f.parent.name == "memes"
            if f.stat().st_size == len(data) and f.read_bytes() == data:
                raise ValueError(
                    f"{f.parent.name}/{f.name} is this very picture: "
                    + ("take another one" if meme else "use that")
                )
            if name == its or meme and (comes_from(name, its) or comes_from(its, name)):
                raise ValueError(
                    f"there is a {f.parent.name}/{f.name} already: give it another name"
                )
        to = self.folder / f"{kind}s" / (name + _ending(data))
        to.parent.mkdir(parents=True, exist_ok=True)
        with to.open("xb") as out:
            out.write(data)
        log.info("found %s", url)
        text = (
            f"It is in the library now, as {to.parent.name}/{to.name}, {w / h:.2f} times as wide "
            f"as high. Its asset is {asset_of(to)}."
        )
        if not seconds:
            return text, _cell(frames[0], 480)
        some = sorted({round(i * (len(frames) - 1) / 7) for i in range(8)})
        return (
            f"{text} It is {w}x{h} pixels and lasts {seconds:.2f} s. Its frames, each with its "
            "second:",
            contact_sheet(
                [_cell(frames[i], 240, f"{i * seconds / len(frames):.1f}") for i in some], 4
            ),
        )


class Maker:
    """What Claude draws and makes a sound of, in the reel's style.

    It goes into the edit of its folder `output`. The same name again makes it anew. What it said
    is kept beside it, for the next run, as a script is that a shell runs.
    """

    def __init__(self, output: Path, style: str) -> None:
        self.edit, self.kept, self.style = output / "edit", output / "creative/make", style

    def _at(self, name: str, folder: str, ending: str) -> Path:
        (self.edit / folder).mkdir(parents=True, exist_ok=True)
        return self.edit / folder / (_stem(name) + ending)

    def _keep(self, to: Path, **said: Any) -> None:
        self.kept.mkdir(parents=True, exist_ok=True)
        (self.kept / f"{to.name}.json").write_text(json.dumps(said, ensure_ascii=False))

    def draw(self, name: str, shapes: list) -> tuple[str, np.ndarray]:
        """Draw an icon from its shapes. Returns what to tell Claude, and how it looks."""
        ending, data = make_assets.drawing(self.style, _stem(name), shapes)
        (to := self._at(name, "overlays", ending)).write_bytes(data)
        self._keep(to, shapes=shapes)
        if ending == ".svg":
            # in a square, as a thin and high one would become thousands of pixels high: a candle
            # by hand took a minute
            img = on_grey(draw_svg(quick_edges(data.decode()), width=480, height=480))
            box = re.search(rb'viewBox="\S+ \S+ (\S+) ', data)
            assert box  # as the pen writes it
            wide = float(box[1])
        else:
            img = _frames(data)[0][0]
            wide = img.shape[1] / make_assets.load_pens().SHARP
        return (
            f"overlays/{to.name} is drawn, {wide:.0f} units wide and "
            f"{wide * img.shape[0] / img.shape[1]:.0f} high: as large as it is drawn, its width "
            f"is {wide / 720:.2f}."
        ), _cell(img, 480)

    def scene(self, name: str, **what: Any) -> tuple[str, np.ndarray]:
        """Make an animated scene. Returns what to tell Claude, and some of its frames."""
        to = self._at(name, "overlays", ".gif")
        shown = make_assets.scene(self.style, to.stem, to, what)
        self._keep(to, **what)
        return (
            f"overlays/{to.name} is made, {float(what['seconds']):g} s long: a meme with the "
            f"layout {what['layout']}. Its frames, each with its second:",
            contact_sheet([_cell(f, 240, f"{t:.1f}") for t, f in shown], 4),
        )

    def sound(self, name: str, tones: list) -> tuple[str, None]:
        """Make a sound from its tones. Returns what to tell Claude."""
        to = self._at(name, "sfx", ".wav")
        seconds = make_assets.sound(to, tones)
        self._keep(to, tones=tones)
        return f"sfx/{to.name} is made, {seconds:.2f} s long.", None

    def quote(
        self, pages: dict[str, str], behind: list[Path], **page: Any
    ) -> tuple[str, np.ndarray]:
        """An article as a page over the top half.

        It is word for word what `pages`, the texts by their addresses, have.
        """
        a = news.Article.model_validate(page)
        url = news.source(a, pages)
        n = len(list(self.edit.glob(f"overlays/{news.PREFIX}*.png")))
        data = news.draw(a, behind[n % len(behind)] if behind else None)
        (to := self._at(news.PREFIX + plain_name(a.highlight), "overlays", ".png")).write_bytes(
            data
        )
        self._keep(to, link=url, **page)
        return (
            f"overlays/{to.name} is made, a meme for the layout top-half. Its entry's note is: "
            f'"From {a.outlet}{f", {a.date}" * bool(a.date)}. {url}". '
            "Its last picture:"
        ), _frames(data)[0][-1]


def found_dir() -> Path:
    """Where what Claude finds beside the page waits, as a library, until the edit shows it."""
    return desk_dir() / "found"


def keep(folder: Path, library: Path, assets: Iterable[str]) -> None:
    """Of what `take` put into `folder`, what the assets of a reel show, into the user's library.

    Never over a file of theirs.
    """
    stems = [Path(a).stem for a in assets]
    for f in (f for kind in SITES for f in files_in(folder / f"{kind}s")):
        if any(comes_from(s, f.stem) for s in stems):
            to = library / f.parent.name / f.name
            to.parent.mkdir(parents=True, exist_ok=True)
            with suppress(FileExistsError), to.open("xb") as out:
                out.write(f.read_bytes())


# ---------- what Claude is told of it ----------

SHAPES = """A list of shapes, from the back to the front, on a page of any place and about as \
many units wide as the icon shows in pixels of a frame 720 wide, x to the right and y down. A \
shape is one of: {"circle": [x, y, rx, ry]}, its middle and its radii; {"box": [x, y, width, \
height, r]}, with corners as round as r; {"blob": [[x, y], …]}, round and lumpy through the \
points; {"poly": [[x, y], …]}, with corners and straight sides; {"line": [[x, y], …], "wide": 8}, \
a stroke: for one wider than 30, take a band, a box or a blob; {"band": [[x, y], …], "wide": 24}, \
a fat line with a line along its sides; {"dash": [x, y, angle, length], "wide": 4}, a tick; \
{"heart": [x, y, width]}; {"dot": [x, y, r]}, with no line round it, as an eye or a cheek; \
{"write": ["GO", x, y, height]}, capitals and digits, from their upper left; {"group": {"x", "y", \
"turn", "size", "shapes"}}, shapes drawn about 0, 0 and put at x, y, turned by so many degrees \
and so many times as large. Each has a "color": ink, cream, amber, orange, purple, brown, pink or \
red, and none for a circle, a box, a blob or a poly that is only gone round. "pen" is how wide \
the line round a shape is: 7 when left out, 5 for a small shape, 4 for a tiny one."""
MAKING = f"""- {{"do": "find", "kind": "logo", "words": "Volkswagen"}} looks on the web for real \
logos (Iconify, Wikimedia Commons), or with "meme" for memes (Giphy, Tenor, Imgflip), and shows \
what there is, numbered, on one sheet. Words for a logo: the name of the company or product, \
alone. For a meme: its name, or what is seen in it ("homer backs into bushes", "confused math \
lady").
- {{"do": "take", "number": 3, "name": "homer-bushes"}} gets the picture of a number that find \
gave, whole, into library/, and shows it: a GIF as eight of its frames. name: what it shows, in a \
few words.
- {{"do": "draw", "name": "coffee mug", "shapes": […]}} draws an icon in the reel's style, and \
shows it. The same name again draws it anew. shapes: {SHAPES}
- {{"do": "scene", "name": "loading", "layout": "top-half", "seconds": 2.4, "page": "#f1e6d2", \
"parts": […]}} makes an animated scene in the reel's style, a GIF that shows as a meme, and shows \
eight of its frames. layout: top-half, a page 720 wide and 640 high, or full-screen, 720 and \
1280. seconds: 0.4 to 6. page: its colour. parts: from the back to the front, each {{"steps": \
[{{"at": 0, "x": 360, "y": 300, "turn": 0, "size": 1, "draw": [shapes, as above, about 0, 0]}}, \
…], "until": 2}}. A part comes at its first step's second and stays, or is gone at its until. A \
step says only what is new from the step before, and between two steps all numbers move: x, y, \
turn and size, and those of the shapes too when both steps draw the same kinds of shapes in the \
same order (a bar that grows is a box with another width). Words and colours change at their \
step. To hold still, leave out further steps.
- {{"do": "sound", "name": "mug", "tones": […]}} makes a short sound, a WAV. tones: one or a few \
together, each {{"wave": "sine", "hz": [660, 990], "at": 0, "dur": 0.15, "loud": 1, "attack": \
0.003, "fade": 2}}. wave: sine, triangle, square, saw or noise. hz: from and to, or of noise its \
lowest and its highest. at and dur: seconds, 1.5 in all at most. loud: 0 to 1, beside the others. \
attack: seconds until it is at its loudest; from there it fades to nothing, sooner with a higher \
fade (0.5 to 8)."""


def why(e: Exception) -> str:
    """What went wrong, for Claude to read."""
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:6])
    return str(e) or type(e).__name__
