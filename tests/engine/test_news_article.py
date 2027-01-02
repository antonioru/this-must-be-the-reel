"""An article on a split screen (engine/creative/news_article.py): that only words of the article
are shown, that the marker ends on the highlight and on nothing else, that the page stays as it
ends, and that it is clear around its card for the pattern that each article gets in its turn.
"""

import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from engine.creative.news_article import PLAIN, YELLOW, Article, draw, on_patterns, source
from engine.video import overlays
from shared import Icon, Meme

PAGE = (
    "The Daily Acme\n"
    "Robots’ notes go unread\n"
    "Nobody, it seems, checks what the robots write, and the bills go out all the same."
)
A = dict(
    outlet="The Daily Acme",
    date="1 May 2026",
    headline="Robots' notes go unread",
    excerpt="…checks what the robots write…",
    highlight="the robots write",
)


def test_word_for_word() -> None:
    pages = {"https://a.test/1": "Something else", "https://a.test/2": PAGE}
    assert source(Article(**A), pages) == "https://a.test/2", (
        "a straight apostrophe is a curly one"
    )
    assert (
        source(Article(**A | {"excerpt": "Nobody… checks what the robots write"}), pages)
        == "https://a.test/2"
    )
    assert source(Article(**A), {}, PAGE) == "", "the user pasted it"
    for field, wrong in (
        ("excerpt", "nobody checks what the robots write"),
        ("headline", "Robots' notes are unread"),
        ("outlet", "The Weekly Acme"),
    ):
        with pytest.raises(ValueError, match=f"word for word.*{wrong}"):
            source(Article(**A | {field: wrong}), pages)
    # the page did not open: no other spelling helps
    with pytest.raises(ValueError, match="no words to quote from https://a.test/3"):
        source(Article(**A), {"https://a.test/3": ""})


def test_page() -> None:
    def marked(img: np.ndarray) -> np.ndarray:
        return cv2.inRange(img[..., :3], YELLOW, YELLOW)

    # around its card a plain colour, or nothing: there the pattern of its entry shows
    for a, clear in ((A, False), (A | {"excerpt": "", "highlight": "Notes go"}, False), (A, True)):
        with tempfile.TemporaryDirectory() as d:
            (f := Path(d) / "article.png").write_bytes(draw(Article(**a), clear))
            shown = overlays._meme(f, 25, 90, clear)
        assert len(shown) == 90 and shown[-1] is shown[60] and not marked(shown[0]).any(), (
            "it stays as it ends, and starts without the marker"
        )
        covered = [int(marked(img).any(0).sum()) for img in shown]
        assert covered == sorted(covered) and 100 < covered[-1] < 900, covered
        # a corner, and the card's own edge: white, and nothing shows through it
        assert [tuple(shown[-1][y, x]) for y, x in ((5, 5), (470, 74))] == (
            [(0, 0, 0, 0), (255, 255, 255, 255)] if clear else [PLAIN, (255, 255, 255)]
        )
    with pytest.raises(ValueError, match="highlight.*the bills"):
        draw(Article(**A | {"highlight": "the bills"}))
    long = {"excerpt": "word " * 44, "headline": "word " * 36, "highlight": "word word"}
    with pytest.raises(ValueError, match="too long"):
        draw(Article(**A | long))


def test_patterns() -> None:
    """Each article of a reel lies on the next pattern, and keeps the one that it has."""
    article = dict(type="meme", layout="top-half", words="one", dur=3)
    entries = [
        Meme(**article, asset="overlays/article-a.png"),
        Icon(type="icon", asset="overlays/sun.svg", words="one"),
        Meme(**article, asset="overlays/cat.gif"),
        Meme(**article, asset="overlays/article-b.png", pattern="overlays/pattern-own.png"),
        Meme(**article, asset="overlays/article-c.png"),
        Meme(**article, asset="overlays/article-d.png"),
    ]
    on_patterns(entries, [Path("library/patterns", x) for x in ("dots.jpg", "stars.png")], 1)
    assert [getattr(e, "pattern", None) for e in entries] == [
        "overlays/pattern-stars.png",  # the reel has one article already, on the first
        None,
        None,
        "overlays/pattern-own.png",
        "overlays/pattern-dots.jpg",
        "overlays/pattern-stars.png",
    ]
    on_patterns(plain := [Meme(**article, asset="overlays/article-a.png")], [])
    assert plain[0].pattern is None, "without patterns it has a plain colour around"
