"""Another language than English (engine/language.py): its words are compared, its captions
are spelled, and it is noticed when nobody chose it.
"""

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_captions import shown

from engine import download_models, language, script
from engine.analysis import cuts, scenes, stages
from engine.config import Settings
from engine.script import normalize
from shared import Reel, Span, Word, speech_model


@contextmanager
def spoken(name: str, sure: bool = False):
    was = language.current, language.sure
    language.current, language.sure = name, sure
    try:
        yield
    finally:
        language.current, language.sure = was


def test_words() -> None:
    with spoken("it"):
        for n, said in (
            (0, "zero"),
            (17, "diciassette"),
            (21, "ventuno"),
            (28, "ventotto"),
            (33, "trentatre"),
            (101, "centouno"),
            (324, "trecentoventiquattro"),
            (1000, "mille"),
            (2024, "duemilaventiquattro"),
            (21000, "ventunomila"),
            (10**6, "un milione"),
            (3_500_000, "tre milioni cinquecentomila"),
            (2 * 10**9, "due miliardi"),
        ):
            assert language.italian(n) == said, (n, language.italian(n))
        # as people write it, and as it is heard
        for one, other in (
            (
                "Nel 2024 abbiamo speso 324 euro, cioè il 90% del budget.",
                "nel duemilaventiquattro abbiamo speso €324 cioè il novanta per cento del budget",
            ),
            (
                "Sono 1.500 persone e 3,5 milioni.",
                "sono millecinquecento persone e tre virgola cinque milioni",
            ),
            ("È così: l’anno scorso, c'è stato", "E' cosi l'anno scorso c'e' stato"),
            ("200mila", "duecentomila"),
        ):
            assert normalize(one) == normalize(other), (normalize(one), normalize(other))
        assert [
            x.text
            for x in script.parse(
                "Il lavoro è un altro. È vero? «Sì.» Poi, l'1% no… ma sì. 200 di noi",
                Path("x"),
                [],
            ).sentences
        ] == ["Il lavoro è un altro.", "È vero?", "«Sì.»", "Poi, l'1% no… ma sì.", "200 di noi"]
        assert [
            cuts.syllables(w) for w in ("intelligenza", "perché", "AI", "è", "duecento", "L'anno")
        ] == [5, 2, 2, 1, 3, 3]
        assert scenes.speed_for(4.8) > 1 == scenes.speed_for(5.4)
    for name, one, other in (
        ("ru", "Её мозг, не «ёлка»", "ее мозг не елка"),
        ("de", "Die STRASSE, 1.500 Mal", "die Straße 1500 mal"),
        ("el", "Ο άνθρωπος", "ο ανθρωποσ"),
    ):
        with spoken(name):
            assert normalize(one) == normalize(other) != [], (
                name,
                normalize(one),
                normalize(other),
            )
    assert normalize("I'd pay 1,500") == [
        "i",
        "would",
        "pay",
        "one",
        "thousand",
        "five",
        "hundred",
    ], "English has its own rules again"


def test_captions() -> None:
    """The script's spelling, but for a word that is quite another one: "allora", for "quindi"."""
    with spoken("it"):
        for written, said, reads in (
            (
                "Quindi l'anno scorso mi ha detto: ChatGPT non è così bravo, ma 200 persone lo "
                "usano perché è facile.",
                "Allora l'anno scorso vi ha detto, KPT non e così bravo, ma duecento persone lo "
                "usano perche e facile.",
                "Allora l'anno scorso mi ha detto: ChatGPT non è così bravo, ma 200 persone lo "
                "usano perché è facile.",
            ),
            ("Poi torno a casa.", "Già torno a casa.", "Già torno a casa."),  # with its accent
            ("Ho due figli.", "Ho 3 figli.", "Ho tre figli."),  # a digit has no letters
            ("Un'ora dopo.", "Un ora dopo.", "Un'ora dopo."),
        ):
            assert shown(written, said) == reads


voiced = [Span(start=0, end=20)]


def heard(text: str, unsure: int = 0) -> list[Word]:
    return [
        Word(i=i, text=w, start=i, end=i + 1, conf=0.4 if i < unsure else 0.95)
        for i, w in enumerate(text.split())
    ]


def test_doubt() -> None:
    english = heard(
        "The first thing that you learn with this is what they have, and it is not the last "
        "thing you learn about it",
        2,
    )
    italian = heard(
        "Ogni settimana qualcuno mi chiede se il lavoro cambia davvero e la risposta breve è "
        "sempre no per tutti noi"
    )
    # the English model, and the one for the others; a strong accent, and what is hardly heard at
    # all
    for name, words, want in (
        ("en", english, False),
        (
            "en",
            heard("or any set you man a wall queue no me key and as well law oh roll", 9),
            True,
        ),
        ("en", english[:3], True),
        ("it", italian, False),
        ("it", english, True),
    ):
        for sure in (False, True):
            with spoken(name, sure):
                assert language.doubt(words, voiced) == (want and not sure), (
                    name,
                    sure,
                    [w.text for w in words],
                )
    with spoken("en"):
        assert not language.doubt([], []), "nobody says a word: that is told in other words"


def test_stops() -> None:
    """The analysis ends once it has the words, with the sentence that the page asks at
    (ui/src/jobs.test.ts).
    """
    with patch.object(stages, "StageRunner") as made, patch.object(stages, "start_edit"):
        p = made.return_value
        p.look.return_value = (None, [])
        p.audio.return_value = (None, 16000, None, SimpleNamespace(voiced=voiced))
        p.asr.return_value = SimpleNamespace(
            words=heard("or any set you man a wall queue no me key and as well law oh roll", 9)
        )
        for sure in (False, True):
            said = None
            with spoken("en", sure):
                try:
                    stages.run(
                        None,
                        Reel(None, Path("e"), Path("a")),
                        Settings(),
                        Path("none"),
                        until="visual",
                    )
                except ValueError as e:
                    said = str(e)
            assert (said, p.visual.called) == (
                (None, True) if sure else (language.OTHER, False)
            ), (sure, said)


def test_models() -> None:
    """English keeps its own, all the others share one, and both can be fetched."""
    assert speech_model("en") != speech_model("it") == speech_model("el")
    assert {speech_model("en"), speech_model("it")} <= set(download_models.MODEL_URLS)
