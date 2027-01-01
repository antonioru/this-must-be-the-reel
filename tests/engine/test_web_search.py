"""What Claude gets from the web (engine/creative/web_search.py), with a stand-in for `curl` that
has a few pages and pictures: what it is shown, what it can take, and that no address but the
sites' own is ever opened.
"""

import json
import sys
from contextlib import contextmanager

import cv2
import numpy as np
from test_creative import SVG, moving
from test_project import scratch

from engine.creative import web_search

GIF, OTHER = (cv2.imencodeanimation(".gif", moving(n))[1].tobytes() for n in (6, 9))
PNG = cv2.imencode(".png", np.full((40, 80, 3), 99, np.uint8))[1].tobytes()
API, FILES = "https://commons.wikimedia.org/w/api.php", "https://upload.wikimedia.org/a"


def on_commons(*files: tuple[str, str, str]) -> bytes:
    return json.dumps(
        {
            "query": {
                "pages": {
                    str(i): {
                        "title": f"File:{name}",
                        "index": i,
                        "imageinfo": [{"thumburl": small, "url": whole}],
                    }
                    for i, (name, small, whole) in enumerate(files)
                }
            }
        }
    ).encode()


WEB = {  # an address, as far as its first words, and what is there
    "https://api.iconify.design/search": json.dumps(
        {"icons": ["simple-icons:acme", "logos:acme"]}
    ).encode(),
    "https://api.iconify.design/logos/acme.svg": SVG.format("teal").encode(),
    "https://api.iconify.design/simple-icons/acme.svg": SVG.format("black")
    .replace("<circle", '<circle onload="x()"')
    .encode(),
    API: on_commons(
        ("Acme.png", f"{FILES}/small.png", f"{FILES}/whole.png"),
        ("Acme.tiff", f"{FILES}/small.png", f"{FILES}/whole.tiff"),
        ("Near.png", f"{FILES}/small.png", "http://127.0.0.1:8766/x.png"),
        ("Evil.png", "https://upload.wikimedia.org.evil.test/a.png", ""),
    ),
    f"{FILES}/small.png": PNG,
    f"{FILES}/whole.png": PNG,
    f"{FILES}/high.svg": b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 9999"/>',
    "https://giphy.com/search/slow-nod": (
        b'<a href="https://giphy.com/gifs/slow-nod-Ab1"></a> '
        b'"https://giphy.com/gifs/slow-nod-Ab1" "https://giphy.com/gifs/Cd2"'
    ),
    "https://media.giphy.com/media/Ab1/": GIF,
    "https://media.giphy.com/media/Cd2/200w_d.gif": GIF,
    "https://media.giphy.com/media/Cd2/giphy.gif": b"<html>Not today</html>",
    "https://tenor.com/search/slow-nod-gifs": (
        b'src="https://media.tenor.com/x_-9AAAAM/nod.gif" '
        b'src="https://media.tenor.com/x_-9AAAAC/nod.gif"'
    ),
    "https://media.tenor.com/x_-9AAAA": OTHER,
    "https://imgflip.com/memesearch?q=slow+nod": (
        b'<img alt="Tom &amp; Al Meme Template" src="//i.imgflip.com/4/9z.jpg"/>'
    ),
    "https://news.test/choosy": b"""<html><head><title>Geese fly far | The Acme Society</title></head><body><script>var d = "1 May 2020"</script>
<p>Seen on 3 June 2021</p><h1>Geese fly far</h1><script>var d = "2 May 2020"</script><span class="date">November 24, 2022</span><p>From 1 May 2023 on.</p></body></html>""",  # noqa: E501
    "https://news.test/story": b"""<html><head><meta content="The Daily Acme" property="og:site_name"><script type="application/ld+json">
{"datePublished":"2026-05-01T10:00:00Z","author":{"name":"A. Writer"}}</script></head><h1 class="x">Robots&#x27; <i>notes</i> go unread</h1><script>var p = 1</script>
<p>Nobody checks<br>what they <a href="/x">write</a>.</p><p> </p></html>""",  # noqa: E501
    "https://i.imgflip.com/": cv2.imencode(".jpg", np.full((50, 50, 3), 40, np.uint8))[
        1
    ].tobytes(),
}


@contextmanager
def online():
    """A scratch folder, a stand-in for curl with WEB in it, and the calls it got."""
    with scratch() as d:
        (d / "there").mkdir()
        for i, data in enumerate(WEB.values()):
            (d / f"there/{i}").write_bytes(data)
        # a file for each: on Windows, two programs that write into one file at the same moment
        # spoil it
        (d / "calls").mkdir()
        (d / "curl.py").write_text(f"""import os, sys, time
open({str(d / "calls")!r} + f"/{{time.time_ns()}}-{{os.getpid()}}", "w").write(" ".join(sys.argv[1:]))
at = [i for i, url in enumerate({list(WEB)!r}) if sys.argv[-1].startswith(url) and ("choosy" not in url or "curl/8" in sys.argv)]
sys.stdout.buffer.write(open({str(d / "there")!r} + f"/{{at[-1]}}", "rb").read()) if at else sys.exit("curl: (22) 404")
""")  # noqa: E501
        web_search.CURL[:] = [sys.executable, str(d / "curl.py")]
        try:
            yield d, lambda: [f.read_text() for f in sorted((d / "calls").iterdir())]
        finally:
            web_search.CURL[:] = ["curl"]


def refused(w: web_search.Web, number: int, name: str) -> str:
    before = sorted(w.folder.rglob("*"))
    try:
        w.take(name, number)
    except ValueError as e:
        assert sorted(w.folder.rglob("*")) == before, "it was put there all the same"
        return str(e)
    raise AssertionError(f"{name} was taken")


def test_no_option() -> None:
    """An address is never an option of curl's: "-K" would have it read any file as its orders."""
    with online() as (_, calls):
        assert (
            web_search.article("-K/etc/hosts") == ""
            and all(c.endswith(" -- -K/etc/hosts") for c in calls())
            and calls()
        )


def test_logo() -> None:
    with online() as (d, calls):
        w = web_search.Web(d / "new", d / "logos")
        text, sheet = w.find("logo", " Acme  logo ")
        # neither a program nor a TIFF
        assert text.splitlines()[1:] == [
            "1: logos:acme (iconify)",
            "2: Acme.png (commons)",
            "3: Near.png (commons)",
        ], text
        assert sheet.shape == (150, 450, 3) and any("query=Acme&" in c for c in calls())
        (d / "logos").mkdir()
        (d / "logos/globex.svg").write_text("x")
        (d / "logos/old.png").write_bytes(PNG + b"x")
        assert "another name" in refused(w, 1, "Globex")
        # each request is a program of its own: the numbers are kept
        w = web_search.Web(d / "new", d / "logos")
        text, _ = w.take("Acme, Inc.", 1)
        assert (
            (d / "new/logos/acme-inc.svg").read_text() == SVG.format("teal")
            and "overlays/acme-inc.svg" in text
            and "1.00 times as wide" in text
        )
        assert "overlays/acme-2.png" in w.take("acme 2", 2)[0]
        assert "logos/acme-inc.svg is this very picture: use that" in refused(w, 1, "third")
        assert web_search.plain_name(" Crème  Brûlée! ") == "creme-brulee"
        for number, name in ((0, "a"), (9, "a"), (1, "??")):
            refused(w, number, name)
        refused(w, 3, "near")  # what a site says is at another address is not opened
        w.found.append(("logo", f"{FILES}/high.svg"))
        assert "as high as wide" in refused(w, 4, "high")
        urls = [c.split()[-1] for c in calls()]
        assert all(web_search.HOSTS.fullmatch(u) for u in urls) and not any(
            "evil" in u or "127.0.0.1" in u for u in urls
        ), urls
        assert not any({"-L", "--location"} & set(c.split()) for c in calls()), (
            "a redirect could lead anywhere"
        )
        mm = web_search._frames(
            b'<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm"><circle '
            b'cx="10mm" cy="10mm" r="4mm"/></svg>'
        )[0][0]
        assert [int(mm[240, x, 0]) for x in (240, 330, 342)] == [0, 0, 128], (
            "a circle 8 mm wide on a page of 20 mm"
        )
        web_search.SVG_S, seconds = 1, web_search.SVG_S
        try:  # an edge as thick as this one takes minutes, and forty of them hours
            web_search._frames(
                b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><filter '
                b'id="a"><feMorphology operator="dilate" radius="4"/></filter><rect width="9" '
                b'height="9" filter="url(#a)"/></svg>'
            )
            raise AssertionError("a stranger's SVG has all the time that it wants")
        except ValueError:
            web_search.SVG_S = seconds
        for bad in (
            "http://giphy.com/x",
            "https://giphy.com.evil.test/x",
            "https://giphy.com@evil.test/x",
            "https://evil.test/giphy.com/",
            "file:///etc/passwd",
            "https://giphy.com/x\n-o/tmp/y",
            "https://giphy.com",
        ):
            assert web_search._get(bad) == b"" and len(calls()) == len(urls), bad


def test_meme() -> None:
    with online() as (d, calls):
        (d / "memes").mkdir()
        (d / "memes/cat.gif").write_bytes(OTHER)
        (d / "memes/dog-falls.gif").write_bytes(b"x")
        w = web_search.Web(d / "new", d / "memes")
        text, sheet = w.find("meme", "slow nod")
        assert text.splitlines()[1:] == [
            "1: slow-nod (giphy)",
            "2: (giphy)",
            "3: nod (tenor)",
            "4: Tom & Al (imgflip), a still",
        ], text
        assert sheet.shape == (300, 1350, 3)
        for name in ("cat", "cat 2", "dog"):  # an edit's "cat-2" is known as the library's "cat"
            assert "another name" in refused(w, 1, name), name
        assert "a few plain words" in refused(w, 1, "aux")  # on Windows it is a device
        assert "memes/cat.gif is this very picture: take another one" in refused(w, 3, "nod")
        assert "not a picture" in refused(w, 2, "nod")
        text, strip = w.take("slow nod", 1)
        assert (
            (d / "new/memes/slow-nod.gif").read_bytes() == GIF
            and "90x60 pixels and lasts 0.60 s" in text
            and strip.shape == (480, 960, 3)
        ), text
        assert "overlays/tom.png" in w.take("tom", 4)[0] and (d / "new/memes/tom.jpg").exists()
        assert w.find("meme", "nobody has this") == (
            "Nothing was found for 'nobody has this'. Try other words, or fewer.",
            None,
        )
        for kind, words in (("song", "x"), ("meme", " ?! ")):
            try:
                w.find(kind, words)
                raise AssertionError((kind, words))
            except ValueError:
                pass
        # a picture that the user has: only what is one, and under the same rules
        (d / "mine.jpg").write_bytes(PNG + b"y")
        (d / "notes.txt").write_text("secret")
        assert (
            "overlays/my-office.png"
            in w.take("my office", file=str(d / "mine.jpg"), kind="meme")[0]
            and (d / "new/memes/my-office.png").exists()
        )
        for file, kind in (
            (d / "notes.txt", "meme"),
            (d / "none.png", "meme"),
            (d / "mine.jpg", ""),
            (d / "mine.jpg", "meme"),
        ):
            try:
                w.take("another", file=str(file), kind=kind)
                raise AssertionError((file, kind))
            except ValueError:
                pass
        # what a reel shows of it goes into the library as it came, and never over a file that is
        # there
        (d / "library/memes").mkdir(parents=True)
        (d / "library/memes/tom.jpg").write_bytes(b"the user's")
        web_search.keep(
            d / "new",
            d / "library",
            ["overlays/tom.png", "overlays/slow-nod-2.gif", "overlays/other.svg"],
        )
        assert {f.name: f.read_bytes() for f in (d / "library/memes").iterdir()} == {
            "tom.jpg": b"the user's",
            "slow-nod.gif": GIF,
        }


def test_article() -> None:
    with online() as (_, calls):
        assert web_search.article("http://news.test/story?x=1") == (
            "The Daily Acme; 2026-05-01T10:00:00Z; A. Writer\n"
            "Robots' notes go unread\n"
            "Nobody checks what they write."
        )
        assert web_search.article("https://news.test/gone") == ""
        # a site that lets in only the programs that it knows; its name is in the title alone, and
        # its date only beside the headline
        assert web_search.article("https://news.test/choosy") == (
            "Geese fly far | The Acme Society; November 24, 2022\n"
            "Seen on 3 June 2021\n"
            "Geese fly far\n"
            "From 1 May 2023 on."
        )
        assert all(
            "--proto =https" in c and "--proto-redir =https" in c for c in calls()
        ) and calls()[0].endswith(" https://news.test/story?x=1")
