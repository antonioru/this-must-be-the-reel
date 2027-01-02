"""The captions: a take's words (engine/analysis/caption_words.py), their pages and times in the
reel, how they are drawn, the .srt (engine/video/captions.py), and the check against a fresh
transcription (engine/video/check_captions.py). No media needed.
"""

from pathlib import Path

import numpy as np
from test_takes import detect  # the take tests' synthetic recording

from engine import script
from engine.analysis import caption_words, loudness, match_script, rank_takes, scenes
from engine.config import FramingSettings, Settings
from engine.video import captions, check_captions, render
from engine.video.captions import Page
from shared import (
    Analysis,
    AudioAnalysis,
    CaptionWord,
    Crop,
    Cut,
    CutScene,
    FaceSample,
    PlannedShot,
    Source,
    Transcript,
    Word,
    select,
)


def caption(written: str, said: str) -> list[CaptionWord]:
    """The captions of a script that is said like this: words 0.3 s long, 0.1 s apart, all heard
    surely but "hmm-yeah".
    """
    words = [
        Word(i=k, text=w, start=0.4 * k, end=0.4 * k + 0.3, conf=0.5 if w == "hmm-yeah" else 0.95)
        for k, w in enumerate(said.split())
    ]
    env = np.full(int(words[-1].end / 0.01) + 100, -80.0)
    # no voice where the first is heard: the recognition put the take's start early
    for w in words[1:]:
        env[int(w.start / 0.01) : int(w.end / 0.01)] = -35.0
    parsed = script.parse(f"# T\n\n{written}\n", Path("t.md"), [])
    analysis = Analysis.model_construct(
        script=parsed,
        alignment=match_script.align(parsed, words),
        transcript=Transcript.model_construct(words=words),
        audio=AudioAnalysis.model_construct(speech_threshold_db=-60.0),
    )
    return caption_words.words(analysis, 0, len(words) - 1, env)


def shown(written: str, said: str) -> str:
    """What the captions read when the script is said like this."""
    return " ".join(w.text for w in caption(written, said))


def test_spelled_as_the_script() -> None:
    """A word that was said reads as the script writes it, and each word has its time in order."""
    written = "Anthropic's next AI will refuse. So, Claude makes it."
    words = caption(written, "And Trophics next AI will refuse. So, cloth makes it.")
    assert " ".join(w.text for w in words) == written
    assert [(w.text, w.heard) for w in words if w.heard] == [
        ("Anthropic's", "And Trophics"),  # one word heard as two
        ("Claude", "cloth"),
    ]
    assert (words[0].start, words[0].end) == (0.4, 0.7)  # on its voice
    assert all(a.start <= b.start < b.end for a, b in zip(words, words[1:]))


def test_off_the_script() -> None:
    """What the script does not have is captioned as heard, but for a filler and an unsure word."""
    said = "I guess So, Claude makes it. Um I feel fine. hmm-yeah"
    assert shown("So, Claude makes it. I feel fine.", said) == (
        "I guess So, Claude makes it. I feel fine."
    )
    # no part of the misheard word after it
    assert shown("So, Claude makes it.", "So, okay cloth makes it.") == "So, okay Claude makes it."


def test_as_said() -> None:
    """Another form of a word, another everyday word and a contraction in full are captioned as
    they were said. Not so "work" for "I've worked", nor a name that was misheard ("eye").
    """
    assert shown("I feel fine.", "I feels fine.") == "I feels fine."
    written = "So what would you play? I'd play, and I've worked with an AI that didn't."
    said = "Now, what would you play? I would play, and I work with an eye that did not."
    assert shown(written, said) == (
        "Now, what would you play? I would play, and I've worked with an AI that did not."
    )


def test_spelling() -> None:
    """One word of the script, by what was heard for it."""
    for written, said, reads in (
        ("Claude,", "cloth", "Claude,"),  # another word: a name that was misheard
        ("Feel,", "feels", "Feels,"),  # another form
        ("reasoning", "reason", "reason"),
        ("run", "runs", "runs"),
        ("AI", "AIs", "AI"),  # too short to say
        ("work", "workshop", "work"),
        ("talk", "works", "talk"),
        ("feel", "feels good", "feel"),
        ("10", "tens", "10"),
        ("So", "now", "Now"),  # another everyday word
        ("These", "this", "This"),
        ("A", "the", "The"),
        ("SO", "now", "NOW"),
        ("So", "Now,", "Now,"),
        ("So,", "Now,", "Now,"),
        ("So", "now then", "So"),
        ("So", "cloth", "So"),
        ("Claude", "now", "Claude"),
        ("I'd", "I would", "I would"),  # a contraction in full
        ("Didn\u2019t", "did not", "Did not"),
        ("I'd", "I'd", "I'd"),
        ("pre-training", "pre training", "pre-training"),
    ):
        ears = [
            Word(i=i, text=text, start=i, end=i + 1, conf=0.95)
            for i, text in enumerate(said.split())
        ]
        assert caption_words._spelled(written, ears, "", False) == reads, (written, said)
        ears[0].conf = 0.8  # not surely heard
        assert caption_words._spelled(written, ears, "", False) == written, (written, said)


def test_capitals() -> None:
    """Where the script and words said off it meet, the capitals follow the sentence."""
    written = "I feel fine. A walk a day keeps the doctor away. So... safety first."
    said = "I feel fine. I guess A walk a day keeps the doctor away. So... right? safety first."
    assert shown(written, said) == (
        "I feel fine. I guess a walk a day keeps the doctor away. So... right? Safety first."
    )
    # a name, though the script also has the word
    assert shown("Ask Will, he will know.", "Ask maybe Will, he will know.") == (
        "Ask maybe Will, he will know."
    )


def test_on_voice() -> None:
    """A word is moved onto the voice, from before it and from after it. One too far from it stays
    as it was heard.
    """
    env = np.array([-80.0] * 100 + [-35.0] * 50 + [-80.0] * 150)  # a voice from 1.0 to 1.5 s
    for heard, moved in (
        ((0.9, 1.2), (1.0, 1.2)),
        ((0.6, 0.8), (1.0, 1.05)),
        ((1.9, 2.1), (1.45, 1.5)),
        ((2.6, 2.8), (2.6, 2.8)),
    ):
        assert loudness.on_voice(env, -60.0, *heard) == moved


def test_end_misheard() -> None:
    """Where a sentence ends in as many other words as the script still has, it reads as the
    script. More words, or a remark after it, are captioned as said.
    """
    app = "The whole app is built with"
    for written, said, reads in (
        ("Claude.", "crap.", "Claude."),
        ("Claude.", "um crap.", "Claude."),
        ("Claude Code.", "crap coat.", "Claude Code."),
        ("104.", "crap.", "104."),  # one word
        ("pre-training.", "crap.", "pre-training."),
        ("Claude.", "a hammer.", "a hammer."),
        ("Claude Code.", "crap.", "crap."),
        ("pre-training.", "pre crap.", "pre-training."),
        ("Claude.", "Claude. Okay.", "Claude. Okay."),
    ):
        assert shown(f"{app} {written}", f"{app} {said}") == f"{app} {reads}"


def test_end_heard_as_two() -> None:
    """A last word that was heard as two is on the sound of both. And "as", though heard surely, is
    no other everyday word for "a": it only took the first sound of "sweetheart".
    """
    written = "It wants to agree with you, such a sweetheart."
    words = caption(written, "It wants to agree with you, such as with art.")
    assert " ".join(w.text for w in words) == written
    assert [(w.heard, w.start, w.end) for w in words[-2:]] == [
        ("as", 2.8, 3.1),
        ("with art.", 3.2, 3.9),
    ]


def test_numbers() -> None:
    """A number or an amount reads as the script writes it, in however many words it was said."""
    for written, said in (
        ("I play for 104 minutes.", "I play for one hundred and four minutes."),
        # "$700" is said "seven hundred dollars": the script's "dollars" is captioned with it
        ("A bill for 700 dollars, a fee of $20.", "A bill for $700, a fee of twenty dollars."),
        ("They raised 5 million dollars last year.", "They raised $5 million last year."),
        ("They raised $5 million last year.", "They raised five million dollars last year."),
        ("They raised $5M last year.", "They raised $5 million last year."),
        ("They raised $5M last year.", "They raised $5M last year."),
    ):
        assert shown(written, said) == written
    number = caption("I play for 104 minutes.", "I play for one hundred and four minutes.")[3]
    assert (number.start, number.end) == (1.2, 2.7)  # from "one" to "four"


def test_in_order() -> None:
    """No word starts before the one before it, however their times were moved."""
    words = [
        CaptionWord(text="One", start=1.0, end=1.4),
        CaptionWord(text="two", start=0.9, end=0.95),
    ]
    caption_words._fit_together(words, [None, None], script.parse("One", Path("t.md"), []))
    assert [(w.start, w.end) for w in words] == [(1.0, 1.4), (1.0, 1.05)]


def test_pages() -> None:
    ws = [
        (CaptionWord(text=t, start=0, end=0), a, b, g)
        for t, a, b, g in (
            # a comma after one word: on
            ("One,", 0.0, 0.3, "G1"),
            ("they", 0.3, 0.5, "G1"),
            ("said,", 0.5, 0.8, "G1"),
            ("we", 0.8, 0.9, "G1"),
            ("know,", 0.9, 1.1, "G1"),  # a comma after two: a new page
            ("so", 1.1, 1.2, "G1"),
            ("it", 1.2, 1.3, "G1"),
            ("works.", 1.3, 1.6, "G1"),
            ("Then", 1.7, 1.9, "G1"),
            ("nothing", 2.4, 2.7, "G1"),  # a pause over GAP_S
            ("again", 2.7, 2.9, "G2"),  # another take
            ("extraordinarily", 2.9, 3.4, "G2"),  # over MAX_CHARS together
            ("end", 5.0, 5.2, "G2"),
        )
    ]  # far after: not bridged
    ps = captions.pages(ws)
    assert [p.text for p in ps] == [
        "One, they said,",
        "we know,",
        "so it works.",
        "Then",
        "nothing",
        "again",
        "extraordinarily",
        "end",
    ], ps
    # until the next page, which comes LEAD_S before its word
    assert (ps[0].start, ps[0].end) == (0.0, 0.75)
    assert (ps[3].start, ps[3].end) == (1.65, 2.35)  # a 0.45 s pause: bridged
    # after its word; at least MIN_PAGE_S
    assert ps[6].end == 3.44 and (ps[7].start, ps[7].end) == (4.95, 5.3)
    assert all(p.end <= q.start for p, q in zip(ps, ps[1:]))
    assert (
        captions.srt([Page(text="Hi", start=61.5, end=3723.045)])
        == "1\n00:01:01,500 --> 01:02:03,045\nHi\n\n"
    )


def reel(*scenes: CutScene) -> render.Timeline:
    """What the render makes of these scenes."""
    src = Source(
        path="x.mov",
        size_bytes=0,
        mtime=0,
        duration_s=60,
        fps=25,
        frame_count=1500,
        width=1080,
        height=1920,
        video_codec="none",
    )
    return render.timeline(
        Cut(source=src, output=(720, 1280), analysed_at="", saved_at="", scenes=list(scenes))
    )


def scene(
    name: str,
    spans: list[tuple[float, float]],
    words: list[tuple[str, float, float]],
    speed: float = 1,
) -> CutScene:
    """A scene that plays these seconds of the recording, a pause cut out between two of them."""
    return CutScene(
        scene=name,
        take="T1",
        start=spans[0][0],
        end=spans[-1][1],
        by="auto",
        speed=speed,
        words=[CaptionWord(text=t, start=a, end=b) for t, a, b in words],
        shots=[
            PlannedShot(
                start=a,
                end=b,
                cut="pause" if i else "start",
                level="medium",
                crop=Crop(zoom=1, x=0.5, y=0.5),
            )
            for i, (a, b) in enumerate(spans)
        ],
    )


def test_place() -> None:
    words = [("in", 10.5, 10.8), ("early", 11.8, 12.3), ("gone", 14.0, 14.2)]
    tl = reel(scene("G1", [(10, 11), (12, 13)], words, speed=1.2))
    # where the second clip starts in the reel
    first = sum(s.frames for s in tl.shots[:1]) / tl.fps
    assert [(w.text, a, b) for w, a, b, _ in tl.words] == [
        ("in", round(0.5 / 1.2, 3), round(0.8 / 1.2, 3)),  # at the scene's speed
        # heard in the cut pause: shows when the clip starts
        ("early", first, round(first + 0.3 / 1.2, 3)),
    ], tl.words
    # "gone" is outside the cut: left out (and logged)
    assert [p.text for p in tl.pages] == ["in early"]


def test_place_scenes_that_touch() -> None:
    """A take that plays on from one scene into the next, without a pause, is one clip, so its
    sound is not cut. The second scene keeps its captions, and the icons and sounds on its words.
    """
    tl = reel(
        scene("G1", [(10, 12)], [("One", 10.2, 10.5), ("scene.", 11.6, 12.1)]),
        scene("G2", [(12, 13), (14, 15)], [("The", 12.1, 12.4), ("next", 14.2, 14.5)]),
    )
    assert [[s.scene for s in clip] for clip in render.clips(tl)] == [["G1", "G2"], ["G2"]]
    assert [(w.text, a, b, name) for w, a, b, name in tl.words] == [
        ("One", 0.2, 0.5, "G1"),
        ("scene.", 1.6, 2.0, "G1"),  # until its scene ends
        ("The", 2.1, 2.4, "G2"),
        ("next", 3.2, 3.5, "G2"),
    ], tl.words
    assert render.spoken(tl, "the") == [(2.1, 2.4)]


def test_paint() -> None:
    paint = captions.Painter(720, 1280)

    def drawn(text):
        img = np.full((1280, 720, 3), 128, np.uint8)
        paint(img, text)
        white, black = np.argwhere(img.min(2) > 250), np.argwhere(img.max(2) < 10)
        assert abs((white[:, 1].min() + white[:, 1].max()) / 2 - 359.5) <= 1, text  # centred
        assert ((img == 128).all(2)[:870]).all()  # nothing else touched
        return (
            white[:, 0].min(),
            white[:, 0].max(),
            black[:, 1].max() - black[:, 1].min() + 1,
            white[:, 1].min() - black[:, 1].min(),
        )

    top, bottom, _, outline = drawn("HI" * 15)  # half the frame wide or more: the references' size
    # 29 px caps on 920
    assert abs(top - 891) <= 1 and abs(bottom - 919) <= 1 and outline == 5, (top, bottom, outline)
    # short: 25% larger, outline included, on the same baseline
    top, bottom, _, outline = drawn("HI HI")
    assert abs(top - 884) <= 1 and abs(bottom - 919) <= 1 and outline == 6, (top, bottom, outline)
    # a little short: larger until half the frame wide
    assert abs(drawn("HI" * 7)[2] - 0.5 * 720) <= 8
    assert 0.85 * 720 <= drawn("HI" * 20)[2] <= 0.9 * 720  # too wide for the frame: smaller
    # a page fades in and slides up into place over ANIM_S after it appears, then stays still
    at = {}
    for since in (0, captions.ANIM_S / 3, captions.ANIM_S, 9):
        at[since] = img = np.full((1280, 720, 3), 128, np.uint8)
        paint(img, "HI HI", since)
    assert (at[0] == 128).all()  # not shown yet
    rows = lambda im: np.nonzero((im != 128).any((1, 2)))[0]
    assert (
        200 < at[captions.ANIM_S / 3].max() < 250
        and rows(at[captions.ANIM_S / 3]).min() > rows(at[9]).min()
    )
    assert (at[captions.ANIM_S] == at[9]).all() and at[9].max() == 255  # in place, solid
    img = np.full((1280, 720, 3), 128, np.uint8)
    paint(img, "HI HI")
    assert (img == at[9]).all()  # no time given: in place
    img = np.full((1280, 720, 3), 128, np.uint8)
    paint(img, "HI HI", up=0.2)
    assert (img[:-256] == at[9][256:]).all()  # the same, 0.2 of the frame's height higher


def test_check() -> None:
    pages = [Page(text="Hello there", start=0.0, end=1.0), Page(text="world.", start=1.0, end=1.6)]
    placed = [
        (CaptionWord(text=t, start=0, end=0, heard="word" if t == "world." else None), 0, 0, "G1")
        for t in ("Hello", "there", "world.")
    ]

    def heard(*ws):
        return [Word(i=k, text=t, start=a, end=b, conf=1) for k, (t, a, b) in enumerate(ws)]

    ok, similar, again, problems, lead = check_captions.compare(
        pages, placed, heard(("hello", 0.05, 0.4), ("their", 0.45, 0.8), ("world", 1.05, 1.5))
    )
    assert (ok, similar, again, problems) == (3, 1, 0, []) and np.allclose(lead, [0.05, 0.05])
    ok, _, _, problems, _ = check_captions.compare(
        pages,
        placed,
        heard(("hello", 0.05, 0.4), ("there", 0.45, 0.8), ("world", 2.5, 2.9), ("again", 3, 3.2)),
    )
    # late
    assert ok == 2 and len(problems) == 2 and "is heard at 2.50-2.90 s" in problems[0], problems
    assert 'heard "again", which no caption shows' in problems[1], problems
    ok, _, _, problems, _ = check_captions.compare(
        pages, placed, heard(("hello", 0.05, 0.4), ("there", 0.45, 0.8))
    )
    assert ok == 2 and problems == [
        '1.00 s "world.": captioned "world", not heard in the reel; the recording\'s '
        'transcription heard "word" for "world."'
    ], problems
    ok, _, again, problems, _ = check_captions.compare(
        pages,
        placed,
        heard(("hello", 0.05, 0.4), ("there", 0.45, 0.8)),
        # heard on a second listen
        lambda t0, t1: [("world", 1.1, 1.4)],
    )
    assert (ok, again, problems) == (3, 1, [])


# every take gets its words; the cut copies the picked take's; the render places them all
def test_scenes() -> None:
    a, det, env = detect()
    for w in a.transcript.words:
        # the recognition can time a take's last word after its sound, in the silence
        if w.text == "jugs.":
            w.start, w.end = w.start + 0.7, w.end + 0.7
    rank_takes.rank(det.groups, det.takes, Settings().scoring)
    faces = [
        FaceSample(t=k * 0.2, found=True, ex=0.45, ey=0.42, w=0.3)
        for k in range(int(a.source.duration_s / 0.2))
    ]
    sc = scenes.build(a, faces, env, FramingSettings())
    assert all(t.words for s in sc.scenes for t in s.takes + s.excluded)
    # its sound ends at 26.1, at 31.1
    assert [t.clips[-1][1] for t in sc.scenes[-1].takes] == [26.4, 31.35], sc.scenes[-1]
    cut = select(sc, {s.id: s.auto for s in sc.scenes})
    assert [c.words for c in cut.scenes] == [
        next(t for t in s.takes if t.take == s.auto).words for s in sc.scenes
    ]
    said = " ".join(w.text for c in cut.scenes for w in c.words)
    assert said == (
        "The quick brown fox jumps over the lazy dog. It does not care. Pack my box with "
        "five dozen liquor jugs."
    ), said
    tl = render.timeline(cut)
    assert " ".join(p.text for p in tl.pages) == said  # none left out, in order
    assert all(p.end <= q.start for p, q in zip(tl.pages, tl.pages[1:]))
