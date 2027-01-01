"""An article on a split screen (engine/creative/news_article.py): that only words of the article
are shown, that the marker ends on the highlight and on nothing else, and that the page stays as it
ends.
"""

import tempfile
from pathlib import Path

import cv2
import numpy as np

from engine.creative.news_article import YELLOW, Article, draw, source
from engine.video import overlays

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


def refused(what, *words: str) -> None:
    try:
        what()
    except ValueError as e:
        assert all(w in str(e) for w in words), e
    else:
        raise AssertionError("accepted")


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
    for wrong in (
        {"excerpt": "nobody checks what the robots write"},
        {"headline": "Robots' notes are unread"},
        {"outlet": "The Weekly Acme"},
    ):
        refused(lambda: source(Article(**A | wrong), pages), "word for word", *wrong.values())
    # the page did not open: no other spelling helps
    refused(
        lambda: source(Article(**A), {"https://a.test/3": ""}),
        "no words to quote from https://a.test/3",
    )


def test_page() -> None:
    def marked(img: np.ndarray) -> np.ndarray:
        return cv2.inRange(img, YELLOW, YELLOW)

    for a in (A, A | {"excerpt": "", "highlight": "Notes go"}):
        with tempfile.TemporaryDirectory() as d:
            (f := Path(d) / "article.png").write_bytes(draw(Article(**a)))
            shown = overlays._meme(f, 25, 90)
        assert len(shown) == 90 and shown[-1] is shown[60] and not marked(shown[0]).any(), (
            "it stays as it ends, and starts without the marker"
        )
        covered = [int(marked(img).any(0).sum()) for img in shown]
        assert covered == sorted(covered) and 100 < covered[-1] < 900, covered
    refused(lambda: draw(Article(**A | {"highlight": "the bills"})), "highlight", "the bills")
    refused(
        lambda: draw(
            Article(
                **A | {"excerpt": "word " * 44, "headline": "word " * 36, "highlight": "word word"}
            )
        ),
        "too long",
    )
    assert draw(Article(**A), Path("there-is-none.jpg")), "without a background it has a plain one"
