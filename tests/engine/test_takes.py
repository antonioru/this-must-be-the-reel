"""Synthetic end-to-end check of alignment, take detection, cutting, framing, the scene files, the
colour correction and skin smoothing the renderer applies and the sound proposal (no media needed).
"""

import itertools
import tempfile
import time
from pathlib import Path

import numpy as np
import pytest

from engine import language, script
from engine.analysis import (
    cuts,
    framing,
    match_script,
    rank_takes,
    report,
    scenes,
    takes,
    write_script,
)
from engine.config import FramingSettings, Settings
from engine.video import render
from engine.video.timeline import timeline
from shared import (
    Analysis,
    AudioAnalysis,
    Color,
    Crop,
    Cut,
    FaceSample,
    LeftOut,
    Played,
    Reel,
    Scenes,
    Shot,
    Shots,
    Source,
    Transcript,
    VisualAnalysis,
    Word,
    house_look,
    load,
    runs,
    save,
    select,
    with_own_shots,
)

MD = """# Test

The quick brown fox jumps over the lazy dog. It doesn't care. [Fox on screen]

Pack my box with five dozen liquor jugs.
"""

# (text, start time): words 0.3 s long, 0.1 s apart
SPOKEN = [
    ("The quick brown fox", 0.0),  # false start ...
    ("no wait", 2.2),  # ... and a remark
    # contraction said in full
    ("The quick brown fox jumps over the lazy dog. It does not care.", 5.0),
    ("another one", 11.5),  # chatter
    ("The quick brown fox jumps over the", 14.0),  # in-take repair after a short pause ...
    ("jumps over the lazy dog. It doesn't care.", 17.0),  # ... carries on
    ("Pack my box with 5 dozen liquor jugs.", 23.0),  # next paragraph, digits
    ("Pack my box with five dozen liquor jugs.", 28.0),  # retake
]


def detect(md: str = MD, spoken: list[tuple[str, float]] = SPOKEN):
    words: list[Word] = []
    for text, t0 in spoken:
        for j, w in enumerate(text.split()):
            words.append(
                Word(i=len(words), text=w, start=t0 + 0.4 * j, end=t0 + 0.4 * j + 0.3, conf=0.95)
            )
    dur = words[-1].end + 1.0
    env = np.full(int(dur / 0.01), -80.0)
    for w in words:
        env[int(w.start / 0.01) : int(w.end / 0.01)] = -35.0
    aud = AudioAnalysis(
        sample_rate=16000,
        hop_s=0.01,
        noise_floor_db=-80,
        speech_level_db=-35,
        speech_threshold_db=-60,
        peak_db=-20,
        clipped_samples=0,
        voiced=[],
        silences=[],
    )
    src = Source(
        path="synthetic.mov",
        size_bytes=0,
        mtime=0,
        duration_s=dur,
        fps=25,
        frame_count=int(dur * 25),
        width=1080,
        height=1920,
        video_codec="none",
    )
    vis = VisualAnalysis(
        analysis_size=(270, 480),
        shot_detector="none",
        faces=[],
        motion=[],
        brightness=[],
        shots=[Shot(id="S1", start=0, end=dur, start_frame=0, end_frame=int(dur * 25))],
    )
    sc = script.parse(md, Path("test.md"), ["sources"])
    al = match_script.align(sc, words)
    det = takes.build(sc, words, al, env, aud, src, vis, Settings(take_gap_s=1.5))
    a = Analysis.model_construct(
        source=src,
        takes=det.takes,
        groups=det.groups,
        review=det.review,
        audio=aud,
        script=sc,
        alignment=al,
        transcript=Transcript.model_construct(words=words),
    )
    return a, det, env


def test_takes() -> None:
    _, det, _ = detect()

    got = [(t.kind, t.groups, t.metrics.repairs) for t in det.takes]
    assert [k for k, _, _ in got] == [
        "false_start",
        "complete",
        "complete",
        "complete",
        "complete",
    ], got
    assert got[0][1] == got[1][1] == got[2][1] != got[3][1] == got[4][1], got  # two passages
    assert [r for _, _, r in got] == [0, 0, 1, 0, 0], got  # the repair stays inside the third take
    assert [o.text for o in det.off_script] == ["no wait", "another one"], det.off_script
    assert det.takes[1].text.endswith("It does not care."), det.takes[1].text  # nothing clipped
    assert all(t.metrics.fidelity == 1.0 for t in det.takes[3:]), (
        "digits and contractions should match"
    )
    assert not det.review, det.review


def test_report() -> None:
    """The page of the report plays the recording from any place, on Windows from another drive
    too, and with any sign in its name.
    """
    a, det, _ = detect()
    film = a.source.model_copy(update={"path": "films #1 & 2/100%.mov"})
    page = report._html(a.model_copy(update=vars(det) | {"shots": [], "source": film}))
    assert 'src="file:///' in page and '/films%20%231%20%26%202/100%25.mov" controls' in page, (
        page[page.index("<video") :][:300]
    )


def test_openers() -> None:
    """A word ad-libbed before a sentence opens it, though it opens another paragraph in the
    script; and it is no passage of its own there, which would play it twice and cut the
    paragraph's last word off.
    """
    fox = "The quick brown fox jumps over the lazy dog."
    box = "Look, some of them pack my box with liquor jugs, so"
    _, det, _ = detect(
        f"# Test\n\n{fox}\n\n{box}\n\nTo be fair, it was a very small box.\n",
        [
            ("Look, the quick brown fox jumps over the lazy dog.", 0.0),
            (fox, 7.0),
            ("Look,", 14.0),  # ... and a long pause
            ("some of them pack my box with liquor jugs.", 17.0),
            ("Look, to be fair, some of them pack my box with liquor jugs, so", 24.0),
            (box, 32.0),
        ],
    )
    assert [g.script_text for g in det.groups] == [fox, box], det.groups
    assert [[c.text for c in g.candidates] for g in det.groups] == [
        ["Look, the quick brown fox jumps over the lazy dog.", fox],
        [
            "Look,",
            "some of them pack my box with liquor jugs.",
            "Look, to be fair, some of them pack my box with liquor jugs, so",
            box,
        ],
    ], det.groups


def test_remark_before_a_take() -> None:
    """A remark before a take that sounds like the end of the sentence before ("Another one." for
    "…each other.") does not open the take: it would move the passage's start, and cut that word
    off every take of the passage before.
    """
    dog = "The fox and the dog talk to each other."
    days = "In three days they posted many messages."
    _, det, _ = detect(
        f"# Test\n\n{dog} {days}\n",
        [
            (dog, 0.0),
            (dog, 6.0),
            (days, 12.0),
            (
                "Another one.",
                18.0,
            ),  # 0.9 s before the take: under the take gap, so one piece with it
            (days, 19.6),
        ],
    )
    assert [g.script_text for g in det.groups] == [dog, days], det.groups
    assert [[c.text for c in g.candidates] for g in det.groups] == [[dog, dog], [days, days]], (
        det.groups
    )
    assert [o.text for o in det.off_script] == ["Another one."], det.off_script


def test_remark_end_before_a_take() -> None:
    """Off-script words in one breath with a take open it ("I guess the quick brown fox…"), unless
    the transcript ends a sentence on them: those are the last words of a remark ("Yeah, I already
    started. Pack my box…").
    """
    fox = "The quick brown fox jumps over the lazy dog."
    box = "Pack my box with five dozen liquor jugs."
    guess = "I guess the quick brown fox jumps over the lazy dog."
    _, det, _ = detect(
        f"# Test\n\n{fox}\n\n{box}\n",
        [
            (fox, 0.0),
            (guess, 6.0),
            (box, 13.0),
            # 0.8 s before "started.", 0.4 s after it
            ("Yeah, I already", 18.0),
            ("started.", 19.9),
            (box, 20.6),
            ("Either anything.", 26.0),
            (box, 27.1),  # 0.4 s before the take
        ],
    )
    assert [[c.text for c in g.candidates] for g in det.groups] == [
        [fox, guess],
        [box, box, box],
    ], det.groups
    assert [o.text for o in det.off_script] == ["Yeah, I already started.", "Either anything."], (
        det.off_script
    )


def test_wrong_script() -> None:
    """Another recording's script stops the analysis, which names it and says how little of it was
    found: left to run, the few words found by chance ("the lazy", "over", "my box") make scattered
    takes of passages nobody said.
    """
    try:
        detect(
            "# Other\n"
            "\n"
            "The lazy cat sleeps over my box. It purrs, it eats, and then it leaves with a dozen "
            "mice.\n"
        )
    except ValueError as e:
        assert "test.md" in str(e) and "of its 19 words" in str(e), e
    else:
        raise AssertionError("another recording's script was analysed")


def test_take_that_goes_back() -> None:
    """An attempt that starts inside a sentence, goes back and is dropped ends, in the script,
    before where it began ("over the lazy dog… brown fox"). It is one more take of that passage,
    not a passage of its own that nobody says: that cut the real passage short where it began, and
    the analysis stopped on a scene with no takes.
    """
    fox = "The quick brown fox jumps over the lazy dog."
    box = "Pack my box with five dozen liquor jugs."
    _, det, _ = detect(
        f"# Test\n\n{fox}\n\n{box}\n",
        [(fox, 0.0), ("over the lazy dog brown fox", 6.0), (fox, 12.0), (box, 18.0), (box, 23.0)],
    )
    assert [g.script_text for g in det.groups] == [fox, box], det.groups
    assert [[c.text for c in g.candidates] for g in det.groups] == [
        [fox, "over the lazy dog brown fox", fox],
        [box, box],
    ], det.groups


def test_take_over_several_passages() -> None:
    """What only a take over several passages says is in a passage too: the rest of a sentence in
    the one that has a part of it, whole sentences in one of their own. The good takes of the other
    passages stay complete.
    """
    fox = "The quick brown fox jumps over the lazy dog."
    cat = "A small cat sleeps under the old table."
    hen = "Seven hens cross the long road."
    box = "Pack my box with five dozen liquor jugs."
    script = f"{fox} {cat} {hen} {box}"
    for spoken, want in (
        # the script in one go, then two of its sentences again
        ([script, fox, box], {fox: [fox, fox], f"{cat} {hen}": [f"{cat} {hen}"], box: [box, box]}),
        # in one go twice, once without the third sentence
        (
            [script, f"{fox} {cat} {box}", fox, box],
            {fox: [fox] * 3, cat: [cat] * 2, hen: [hen], box: [box] * 3},
        ),
        # attempts that break off in a sentence, or begin in one
        (
            ["The quick brown fox", script, "box with five dozen liquor jugs."],
            {
                fox: ["The quick brown fox", fox],
                f"{cat} {hen}": [f"{cat} {hen}"],
                box: [box, "box with five dozen liquor jugs."],
            },
        ),
        # one word and a pause is no passage of its own
        (
            [script, fox, "Seven", box],
            {fox: [fox, fox], f"{cat} {hen}": [f"{cat} {hen}", "Seven"], box: [box, box]},
        ),
    ):
        t, words = 0.0, []
        for text in spoken:
            words.append((text, t))
            t += 0.4 * len(text.split()) + 2
        _, det, _ = detect(f"# Test\n\n{script}\n", words)
        got = {g.script_text: [c.text for c in g.candidates] for g in det.groups}
        assert got == want, (spoken, got)


def test_part_of_a_take_over_several_passages() -> None:
    """Of a take over several passages, each one has its own part only. The video said some of it
    twice: the first passage, where off-script words opened the take, and what the take went back
    for over the edge of a passage.
    """
    fox = "The quick brown fox jumps over the lazy dog."
    box = "Pack my box with five dozen liquor jugs."
    guess = "I guess the quick brown fox jumps over the lazy dog."
    for first, between, last in (
        (guess, "", box),
        (fox, "Pack my lazy dog.", box),
        # half of the passage before it goes back, and half after: the later one
        (fox, "Pack my box with over the lazy dog.", "five dozen liquor jugs."),
    ):
        _, det, _ = detect(
            f"# Test\n\n{fox} {box}\n",
            [(fox, 0.0), (f"{first} {between} {last}", 6.0), (box, 20.0)],
        )
        got = [[c.text for c in g.candidates] for g in det.groups]
        assert got == [[fox, first], [last, box]], got


def test_attempts_that_together_say_all() -> None:
    """Where no attempt says a passage whole and several together do, it is as few passages as can
    be, each with an attempt that says it whole. One attempt plays for a passage, so a sentence was
    gone. It stays one passage where an attempt says all but a small word.
    """
    fox = "The quick brown fox jumps over the lazy dog."
    cat = "A small cat sleeps under the old table."
    we = "And so do we."
    box = "Pack my box with five dozen liquor jugs."
    script = f"# Test\n\n{fox} {cat} {we} {box}\n"
    nearly = f"{fox} {cat} {we} {box}".replace("over the", "over")
    for spoken, want in (
        # sentences 1 and 2, back, 2 and 3
        ([f"{fox} {cat}", f"{cat} {we}"], [[fox], [cat, f"{cat} {we}"]]),
        # the first attempt has too little of the first passage to be one of it
        (
            [f"{fox[26:]} {cat}", f"{fox} {cat} {we}", f"{cat} {we} {box}"],
            [[fox], [cat, f"{cat} {we}", f"{cat} {we} {box}"]],
        ),
        (
            [f"{fox} {cat} {we}", f"{cat} {we} {box}", nearly],
            [[f"{fox} {cat} {we}", f"{cat} {we} {box}", nearly]],
        ),
    ):
        said = [(text, 20.0 * i) for i, text in enumerate(spoken)]
        a, given, _ = detect(script, said)
        _, made, _ = detect(write_script.make(a.transcript.words, 1.5), said)
        for det in (given, made):
            got = [[c.text for c in g.candidates] for g in det.groups]
            assert got == want, got
    # What the first attempt says went to the last passage. It is still one of another: without
    # any, the analysis stopped
    spoken = [we, f"{cat} {we}", f"{fox} A small cat sleeps under the table.", f"{we} {box}"]
    _, det, _ = detect(script, [(text, 20.0 * i) for i, text in enumerate(spoken)])
    assert all(t.groups for t in det.takes), det.takes


def test_acronyms() -> None:
    """Capitals in the script stress a word ("NOT"), unless it is an acronym: one the transcript
    writes in capitals too, though not every time ("AI" is also heard as "eye").
    """
    a, _, _ = detect(
        "# Test\n\nThe AI is NOT a fox. The AI jumps over the lazy dog.\n",
        [("The AI is not a fox. The eye jumps over the lazy dog.", 0.0)],
    )
    stressed = [a.transcript.words[k].text for k, m in sorted(cuts.marks(a).items()) if m.stress]
    assert stressed == ["not"], stressed


def test_misheard_before_a_pause() -> None:
    """Two misheard words before a pause are the script's words, substituted, and the run goes on:
    as off-script words with a new run after the pause, the take lost "AI slop" and its captions
    read "eyes lop". Words of the same shape that do not sound like the script's ("questions is
    what" for "without sweating") stay off-script.
    """
    a, _, _ = detect(
        "# Test\n\nWhen you put out AI slop, I don't blame the AI. I blame you.\n",
        [("When you put out the eyes lop,", 0.0), ("I don't blame the eye. I blame you.", 3.2)],
    )
    role = {
        t.token: (t.op, t.script_token is not None and a.script.tokens[t.script_token])
        for t in a.alignment[4:7]
    }
    assert role == {"the": ("ins", "out"), "eyes": ("sub", "ai"), "lop": ("sub", "slop")}, role
    assert len({t.run for t in a.alignment}) == 1, [(t.token, t.run) for t in a.alignment]
    a, _, _ = detect(
        "# Test\n"
        "\n"
        "If you can answer these five without sweating, congratulations. You are ready.\n",
        [
            ("If you can answer these five questions is what", 0.0),
            ("congratulations. You are ready.", 4.4),
        ],
    )
    assert [(t.token, t.script_token) for t in a.alignment[6:9]] == [
        ("questions", None),
        ("is", None),
        ("what", None),
    ], a.alignment[6:9]


def test_misheard_at_the_end() -> None:
    """Misheard words that end a take are the rest of its sentence where they sound like it, a word
    heard as two being one token: as off-script words, the take lost "a sweetheart" and its
    captions read "such as". A remark there ("oh well") stays off-script.
    """
    a, det, _ = detect(
        "# Test\n"
        "\n"
        "It just wants to agree with you, such a sweetheart.\n"
        "\n"
        "Pack my box with liquor jugs.\n",
        [
            ("It just wants to agree with you, such as with art.", 0.0),
            ("It just wants to agree with you, such oh well.", 6.0),
            ("Pack my box with liquor jugs.", 12.0),
        ],
    )
    role = [
        (t.token, t.word, t.word_to, t.op, a.script.tokens[t.script_token])
        for t in a.alignment[8:10]
    ]
    assert role == [("as", 8, None, "sub", "a"), ("withart", 9, 10, "near", "sweetheart")], role
    assert [(t.token, t.op) for t in a.alignment[18:20]] == [("oh", "off"), ("well", "off")], (
        a.alignment[18:20]
    )
    assert [c.coverage for c in det.groups[0].candidates] == [1.0, 0.8], det.groups[0].candidates


def test_last_word_heard_otherwise() -> None:
    """The last word of a sentence that nobody is heard to say (a name, which the user has put
    right in the script) stays in its scene, as it was heard: the only take ended before it. Beside
    a take that says it, all is as before, and so is a remark after a sentence said to its end.
    """
    fox = "The quick brown fox jumps over the lazy dog."
    box = "Pack my box with five dozen liquor jugs."
    crap = "Pack my box with five dozen liquor crap."
    for spoken in ([(crap, 8.0)], [(crap, 8.0), (box, 16.0)]):
        _, det, _ = detect(f"# Test\n\n{fox}\n\n{box} It doesn't care.\n", [(fox, 0.0), *spoken])
        assert [g.script_text for g in det.groups] == [fox, box], det.groups
        assert [c.text for c in det.groups[1].candidates] == [text for text, _ in spoken], (
            det.groups[1]
        )
        first = det.groups[1].candidates[0]
        assert (
            first.end == det.takes[1].end
            and "ends with unrecognised 'crap.' (kept: may be the missing 'jugs')" in first.flags
        ), first
    short = box[:34]  # "… liquor", and nothing in the place of its last word
    _, det, _ = detect(
        f"# Test\n\n{fox} It doesn't care.\n\n{box}\n", [(f"{fox} Okay.", 0.0), (short, 8.0)]
    )
    assert [(g.script_text, [c.text for c in g.candidates]) for g in det.groups] == [
        (fox, [fox]),
        (short, [short]),
    ], det.groups


def test_cuts() -> None:
    # 20 words; a 0.8 s pause inside a sentence after word 5, 1.0 s at a sentence end after word
    # 11; word 12 stressed
    words, t = [], 0.0
    for i in range(20):
        words.append(Word(i=i, text="word", start=t, end=t + 0.3, conf=1))
        t += 0.3 + (0.8 if i == 5 else 1.0 if i == 11 else 0.1)
    env = np.full(int((t + 1) / 0.01), -80.0)
    for w in words:
        env[int(round(w.start / 0.01)) : int(round(w.end / 0.01))] = -35.0
    # ... in a phrase that ends before word 15
    mk = {12: cuts.Mark(brk=2, stress=True), 15: cuts.Mark(brk=1)}
    clips, shots = cuts.plan(words, 0, 19, env, -60.0, mk)
    assert len(clips) == 3, clips  # the two pauses are cut out ...
    kept = [
        round(clips[i][1] - words[k].end + words[k + 1].start - clips[i + 1][0], 3)
        for i, k in ((0, 5), (1, 11))
    ]
    # ... leaving a natural gap: shorter inside a sentence
    assert kept == [cuts.KEEP_S, cuts.SENTENCE_S], kept
    # every word stays
    assert all(any(a <= (w.start + w.end) / 2 <= b for a, b in clips) for w in words)
    for c in shots[1:]:  # every cut falls between words, in silence
        assert env[int(c.start / 0.01)] < -60 and not any(
            w.start < c.start < w.end for w in words
        ), c
    # a punch-in on it, held through its phrase: not a zoom in and out at once
    beat = next(c for c in shots if c.beat)
    assert (
        beat.beat == "ecu"
        and beat.start == clips[2][0]
        and words[14].end < beat.end < words[15].start
    ), beat
    assert beat.end - beat.start >= cuts.HOLD_S, beat
    held = next(
        c
        for c in cuts.plan(
            words, 0, 19, env, -60.0, {12: cuts.Mark(brk=2), 14: cuts.Mark(stress=True)}
        )[1]
        if c.beat
    )
    # a cut that is near anyway ends it: no cut back out before
    assert held.beat == "tight" and held.end == clips[2][1], held
    # ... and none where it would leave a take's opening shorter than a hold ("Then... | after"
    # flashed by)
    assert not any(
        c.beat for c in cuts.plan(words, 0, 19, env, -60.0, {2: cuts.Mark(stress=True)})[1]
    )


def test_dots() -> None:
    """The silence after "…" stays longer than others, whichever marks close a quotation there."""
    for closing in ("", '"', "”", "“", "»", "«"):
        a, _, env = detect(
            f"The quick brown fox…{closing} jumps over the lazy dog.",
            [("The quick brown fox", 0.0), ("jumps over the lazy dog.", 2.5)],
        )
        words = a.transcript.words
        (_, left), (back, _) = cuts.plan(words, 0, 8, env, -60.0, cuts.marks(a))[0]
        kept = round(left - words[3].end + words[4].start - back, 3)
        assert kept == cuts.BEAT_S, (closing, kept)


def test_framing() -> None:
    fs = FramingSettings()
    shots = [
        cuts.UnframedShot(0, 2, "start"),
        cuts.UnframedShot(2, 4, "split"),
        cuts.UnframedShot(4, 6, "pause"),
        cuts.UnframedShot(6, 10, "pause"),
    ]
    still = framing.Faces(
        [FaceSample(t=k * 0.2, found=True, ex=0.45, ey=0.42, w=0.3) for k in range(51)]
    )
    out = framing.frame(shots, still, fs, 1080, 1920, 1.0, [])
    # opens wide, ends close: cuts between takes punch out
    assert out[0].level == "medium" and out[-1].level == "close", out
    # a cut inside a phrase reframes
    assert all(a.level != b.level for a, b in zip(out, out[1:]) if b.cut == "split")
    for p in out:  # the face at its level's size, the eyes on the eye line
        x, y, w = framing.lands(np.array([0.45, 0.42, 0.3]), p.crop, 1080, 1920)
        assert (
            abs(w - framing.FACE[p.level]) < 0.005
            and abs(y - fs.eye_y) < 0.005
            and x <= fs.eye_x + 0.005
        ), (p, x, y, w)
    # the same level keeps the very same crop: nothing moves at the cut
    for a, b in zip(out, out[1:]):
        assert a.level != b.level or a.crop == b.crop, (a, b)
    last = out[-1]  # a long last close shot pushes in over its last ZOOM_S, ending on the cut
    assert (
        last.crop_end
        and last.crop_end.zoom > last.crop.zoom * 1.1
        and last.zoom_from == 10 - framing.ZOOM_S
    )
    assert not framing.frame(
        shots[:3] + [cuts.UnframedShot(6, 7, "pause")], still, fs, 1080, 1920, 1.0, []
    )[-1].crop_end
    # the presenter shifts at 4 s: the next shot is reframed
    moved = framing.Faces(
        [
            FaceSample(t=k * 0.2, found=True, ex=0.45 if k < 20 else 0.6, ey=0.42, w=0.3)
            for k in range(51)
        ]
    )
    out2 = framing.frame(shots, moved, fs, 1080, 1920, 1.0, [])
    x, y, _ = framing.lands(np.array([0.6, 0.42, 0.3]), out2[2].crop, 1080, 1920)
    assert abs(y - fs.eye_y) < 0.005 and out2[2].crop != out2[1].crop, out2


def test_holds() -> None:
    """A framing is kept for a hold or not cut to: a short answer between two pauses ("… beings? |
    No... | not at all.") does not punch in and straight out again.
    """
    shots = [
        cuts.UnframedShot(0, 3.8, "start"),
        cuts.UnframedShot(3.8, 4.4, "pause"),
        cuts.UnframedShot(4.4, 6.0, "pause"),
        cuts.UnframedShot(6.0, 11.2, "pause"),
        cuts.UnframedShot(11.2, 14.3, "pause"),
    ]
    lv = framing.levels(shots)
    held = [
        sum(c.end - c.start for _, c in g)
        for _, g in itertools.groupby(zip(lv, shots), key=lambda p: p[0])
    ]
    assert lv[0] == "medium" and lv[-1] == "close" and min(held) >= cuts.HOLD_S, (lv, held)


def test_scenes() -> None:
    a, det, env = detect()
    rank_takes.rank(det.groups, det.takes, Settings().scoring)
    fs = FramingSettings()
    faces = [
        FaceSample(t=k * 0.2, found=True, ex=0.45, ey=0.42, w=0.3)
        for k in range(int(a.source.duration_s / 0.2))
    ]
    sc = scenes.build(a, faces, env, fs)
    s1, s2 = sc.scenes
    assert [[t.take for t in s.takes] for s in sc.scenes] == [["T02", "T03"], ["T04", "T05"]], (
        sc.scenes
    )
    assert [(t.take, t.reason) for t in s1.excluded] == [("T01", "false start")], s1.excluded
    assert all(s.auto == min(s.takes, key=lambda t: t.rank).take for s in sc.scenes)
    # the shots tile the clips, which hold the whole take
    for t in (t for s in sc.scenes for t in s.takes):
        assert t.clips[0][0] <= t.start and t.clips[-1][1] >= t.end, (t.take, t.clips)
        # how the render finds them
        assert runs(t.shots) == [tuple(c) for c in t.clips], (t.take, t.shots, t.clips)
    # speed: every scene is sped up (at most 1.2x) towards the references' pace
    assert (
        scenes.speed_for(language.pace() / 1.1) == 1.1
        and scenes.speed_for(2.0) == 1.2
        and scenes.speed_for(9.0) == 1.0
    )
    assert sc.max_speed == 1.2 and sc.pace_target == language.pace()
    assert all(
        t.speed == scenes.speed_for(t.pace) for s in sc.scenes for t in s.takes + s.excluded
    )
    # what select() accepts is checked in tests/shared; here, that re-analysis keeps the
    # user's choices
    other = next(t.take for t in s1.takes if t.take != s1.auto)
    with tempfile.TemporaryDirectory() as d:
        analysis, edit = Path(d) / "analysis", Path(d) / "edit"
        here = Reel(None, edit, analysis)
        read = lambda: Cut.model_validate_json((edit / "cut.json").read_text())
        scenes.write(a, faces, env, fs, here)
        assert [(c.by, c.speed_by) for c in read().scenes] == [("auto", "auto")] * 2 and (
            analysis / "scenes.json"
        ).exists()
        # the user picks a take and a speed
        user = select(sc, {s1.id: other, s2.id: s2.auto}, {s2.id: 1.15})
        save(edit / "cut.json", user)
        # re-running the analysis keeps both, with the take's shots
        scenes.write(a, faces, env, fs, here)
        cut = read()
        assert (cut.scenes[0].take, cut.scenes[0].by) == (other, "user"), cut
        assert cut.scenes[0].shots == next(t for t in s1.takes if t.take == other).shots
        assert (cut.scenes[1].speed, cut.scenes[1].speed_by) == (1.15, "user"), cut
        # a shot of your own, in the middle of the first planned one: cut.json is planned again,
        # shots.json stays
        s = cut.scenes[0].shots[0]
        third = (s.end - s.start) / 3
        mine = s.model_copy(
            update=dict(start=s.start + third, end=s.end - third, crop=Crop(zoom=3, x=0.5, y=0.5))
        )
        save(edit / "shots.json", Shots(shots=[mine]))
        reel = timeline(with_own_shots(read(), here.shots))
        assert [s.crop.zoom == 3 for s in reel.shots].index(True) == 1, reel.shots
        by_hand = read()
        by_hand.scenes[0].shots[0].crop = mine.crop
        save(edit / "cut.json", by_hand)
        scenes.write(a, faces, env, fs, here)
        assert read().scenes == cut.scenes and timeline(with_own_shots(read(), here.shots)) == reel
        cut.scenes[0].start, cut.scenes[0].end = 11.5, 12.2  # no take is there any more
        save(edit / "cut.json", cut)
        scenes.write(a, faces, env, fs, here)
        # backed up
        assert read().scenes[0].take == s1.auto and len(list(edit.glob("cut.*.json"))) == 1
        cut = read()
        cut.scenes[1].speed = 1.4  # saved under an older, higher limit
        save(edit / "cut.json", cut)
        time.sleep(1)  # backups are named by the second
        scenes.write(a, faces, env, fs, here)
        c = read().scenes[1]  # back to the automatic speed
        assert (c.speed_by, c.speed) == (
            "auto",
            next(t.speed for t in s2.takes if t.take == s2.auto),
        ), c
        assert len(list(edit.glob("cut.*.json"))) == 2  # backed up again
    from engine.analysis.stages import start_edit

    with tempfile.TemporaryDirectory() as d:
        edit = Path(d) / "edit"
        here = Reel(None, edit, Path(d) / "analysis")
        start_edit(a.source, here)  # a new edit starts with the house look
        assert Color.model_validate_json((edit / "color.json").read_text()) == house_look()
        # and none of your own shots
        assert Shots.model_validate_json((edit / "shots.json").read_text()) == Shots()
        save(edit / "color.json", Color(tint=0.2))
        save(edit / "shots.json", Shots(shots=s1.takes[0].shots))
        save(edit / "cut.json", select(sc, {s.id: s.auto for s in sc.scenes}))
        start_edit(a.source, here)  # the same recording: the edit stays as it is
        assert Color.model_validate_json((edit / "color.json").read_text()).tint == 0.2
        assert (
            Shots.model_validate_json((edit / "shots.json").read_text()).shots == s1.takes[0].shots
        )
        # another one: a new edit, the old one aside
        start_edit(a.source.model_copy(update={"path": "other.mov"}), here)
        aside = [p for p in Path(d).iterdir() if p.name.startswith("edit.")]
        assert (
            len(aside) == 1
            and (aside[0] / "cut.json").exists()
            and not (edit / "cut.json").exists()
        ), aside
        assert Color.model_validate_json((edit / "color.json").read_text()) == house_look()


FOX, CARE, BOX = (
    "The quick brown fox jumps over the lazy dog.",
    "It really does not care at all.",
    "Pack my box with five dozen liquor jugs.",
)


def analysed(reel: Reel, spoken: list[tuple[str, float]], *script: str) -> Cut:
    """The cut that an analysis writes. script: its paragraphs."""
    a, det, env = detect("# Test\n\n" + "\n\n".join(script), spoken)
    rank_takes.rank(det.groups, det.takes, Settings().scoring)
    scenes.write(a, [], env, FramingSettings(), reel)
    return load(reel.cut, Cut)


def test_choices_hold(tmp_path) -> None:
    """A sentence was put back in the script, and two of the three takes of a scene say it too now.
    What the user chose there before is still about the same takes.
    """
    spoken = [(f"{FOX} {CARE}", 0.0), (f"{FOX} {CARE}", 10.0), (FOX, 20.0), (BOX, 30.0)]
    out = [LeftOut(start=20, end=23.5)]
    for n, (take, by, speed, cuts_, want) in enumerate(
        (
            ("T02", "user", None, [], ("T02", "auto")),  # picked
            ("T01", "auto", 1.13, [], ("T01", "user")),  # only made faster
            # picked, and it lacks the sentence now: that is what the user wants to hear
            ("T03", "user", 1.13, [], ("T03", "user")),
            # left out, and it stays out
            ("T03", "auto", None, out, ("T03", "auto")),
            # only made faster: another take says more now, and what was there is kept aside
            ("T03", "auto", 1.13, [], ("T01", "auto")),
        )
    ):
        here = Reel(None, tmp_path / f"{n}" / "edit", tmp_path / f"{n}" / "analysis")
        analysed(here, spoken, FOX, BOX)
        plan = load(here.scenes, Scenes)
        cut = select(plan, {"G01": take, "G02": "T04"}, {"G01": speed} if speed else {})
        cut.scenes[0].by = by
        save(here.cut, cut)
        save(here.shots, Shots(cuts=cuts_))
        scene = analysed(here, spoken, FOX, CARE, BOX).scenes[0]
        assert (scene.take, scene.speed_by) == want, (take, by, scene)
        aside = [load(f, Cut) for f in here.edit.glob("cut.*.json")]
        assert aside == ([cut] if want == ("T01", "auto") else [])


def test_choice_for_a_scene_that_left_the_script(tmp_path) -> None:
    """It is not taken for another scene, though its take says some words of that one too."""
    price = "It was not the price, and it was not the product."
    email = "It reads every email, and it writes the answer in my own words."
    spoken = [(price, 0.0), (price, 8.0), (email, 16.0)]
    for n, (take, out) in enumerate((("T02", []), ("T01", [LeftOut(start=0, end=6)]))):
        here = Reel(None, tmp_path / f"{n}" / "edit", tmp_path / f"{n}" / "analysis")
        analysed(here, spoken, price, email)
        save(here.cut, select(load(here.scenes, Scenes), {"G01": take, "G02": "T03"}))
        save(here.shots, Shots(cuts=out))
        (scene,) = analysed(here, spoken, email).scenes
        assert " ".join(w.text for w in scene.words) == email, (take, scene)


def test_choices_outlive_a_full_disk(tmp_path) -> None:
    """A file of the edit cannot be written. The next analysis still finds what the user chose: a
    pick that holds, a speed whose scene leaves the script, and an end over a sentence that is put
    back.
    """
    last = "They do not agree."
    spoken = [(FOX, 0.0), (FOX, 8.0), (BOX, 16.0), (CARE, 21.5), (last, 30.0)]
    picks = {"G01": "T02", "G02": "T03", "G03": "T04"}
    for full in ("shots.tmp", "cut.tmp"):
        here = Reel(None, tmp_path / full / "edit", tmp_path / full / "analysis")
        assert analysed(here, spoken, FOX, BOX, last).scenes[0].take == "T01"
        save(here.cut, select(load(here.scenes, Scenes), picks, {"G03": 1.1}))
        save(here.shots, Shots(edges=[Played(start=16, end=24.5)]))
        (here.edit / full).mkdir()
        with pytest.raises(OSError, match=full):
            analysed(here, spoken, FOX, BOX, CARE)
        (here.edit / full).rmdir()
        cut = analysed(here, spoken, FOX, BOX, CARE)
        assert [c.take for c in cut.scenes] == ["T02", "T03", "T04"], (full, cut)
        assert load(here.shots, Shots).edges == [], full


def test_choices_of_two_scenes_that_become_one(tmp_path) -> None:
    """The first one holds. The other one is kept aside, as is a cut that cannot be read."""
    here = Reel(None, tmp_path / "edit", tmp_path / "analysis")
    short = "They do not agree."
    both = f"{short} {FOX}"
    spoken = [(f"{CARE} {short}", 0.0), (both, 10.0), (both, 20.0), (FOX, 30.0)]
    analysed(here, spoken, both)
    cut = select(load(here.scenes, Scenes), {"G01": "T02", "G02": "T03"})
    save(here.cut, cut)
    assert [c.take for c in analysed(here, spoken, CARE, both).scenes] == ["T01", "T02"]
    (aside,) = here.edit.glob("cut.*.json")
    assert load(aside, Cut) == cut
    aside.unlink()
    here.cut.write_text("{")
    analysed(here, spoken, both)
    assert [f.read_text() for f in here.edit.glob("cut.*.json")] == ["{"]
    # a pick goes before a scene that the user did not touch
    save(here.cut, select(load(here.scenes, Scenes), {"G01": "T03", "G02": "T02"}))
    assert analysed(here, spoken, CARE, both).scenes[1].take == "T03"


def test_edges_go_with_their_takes(tmp_path) -> None:
    """A scene was made shorter, and then a sentence that its take says too was put back in the
    script. The old end would cut that sentence off. The ends of the other takes stay.
    """
    here = Reel(None, tmp_path / "edit", tmp_path / "analysis")
    spoken = [(f"{FOX} {CARE}", 0.0), (BOX, 12.0), (BOX, 20.0)]
    analysed(here, spoken, FOX, BOX)
    (first,), boxes = (s.takes for s in load(here.scenes, Scenes).scenes)
    shorter, *longer = (
        Played(start=t.shots[0].start, end=t.shots[-1].end + more)
        for t, more in ((first, -0.4), *((t, 0.4) for t in boxes))
    )
    save(here.shots, Shots(edges=[shorter, *longer]))
    cut = with_own_shots(analysed(here, spoken, FOX, CARE, BOX), here.shots)
    assert [" ".join(w.text for w in c.words) for c in cut.scenes] == [f"{FOX} {CARE}", BOX]
    # also that of the take which does not play now, and what was there is kept aside
    assert len(longer) == 2 and load(here.shots, Shots).edges == longer
    (aside,) = here.edit.glob("shots.*.json")
    assert load(aside, Shots).edges == [shorter, *longer]
    here.shots.write_text("{")  # unreadable: it does not stop the analysis, and stays as it is
    analysed(here, spoken, FOX, BOX)
    assert here.shots.read_text() == "{"


def test_edges_go_where_a_sentence_came_back(tmp_path, caplog) -> None:
    """A scene was made longer for a sentence that was left out, at its end or at its start. Then
    the sentence was put back too, and played twice. A border between two scenes that both played
    before stays where the user moved it.
    """
    spoken = [(FOX, 0.0), (CARE, 5.5), (BOX, 10.5), (f"{FOX} {BOX}", 20.0)]
    for n, longer in enumerate((Played(start=0, end=8.4), Played(start=5.4, end=13.7))):
        here = Reel(None, tmp_path / f"{n}" / "edit", tmp_path / f"{n}" / "analysis")
        analysed(here, spoken, FOX, BOX)
        save(here.shots, Shots(edges=[longer]))
        cut = with_own_shots(analysed(here, spoken, FOX, CARE, BOX), here.shots)
        plays = [s for c in cut.scenes for s in c.shots]
        for said in (1.5, 7.0, 12.0):  # a moment of each sentence
            assert sum(s.start < said < s.end for s in plays) == 1, (longer, said, plays)
        assert load(here.shots, Shots).edges == []
        assert f"scene G0{n + 1} of the last cut plays as planned again" in caplog.text
        assert "scene G02 plays another take there now" in caplog.text
        caplog.clear()
    here = Reel(None, tmp_path / "edit", tmp_path / "analysis")
    spoken = [(f"{FOX} {BOX}", 0.0), (FOX, 10.0), (BOX, 20.0), (CARE, 30.0)]
    analysed(here, spoken, FOX, BOX)
    border = [Played(start=0, end=4.4), Played(start=4.4, end=6.9)]
    save(here.shots, Shots(edges=border))
    assert len(analysed(here, spoken, FOX, BOX, CARE).scenes) == 3
    assert load(here.shots, Shots).edges == border


def test_changed_take_stays(tmp_path) -> None:
    """The analysis would pick another take now, and what the user did to the one that played would
    be gone: a scene that they left out would play again.
    """
    here = Reel(None, tmp_path / "edit", tmp_path / "analysis")
    spoken = [(FOX, 0.0), (FOX, 8.0), (BOX, 16.0)]
    analysed(here, spoken, FOX, BOX)
    plan = load(here.scenes, Scenes)
    fox, box = plan.scenes
    played = next(t for t in fox.takes if t.take != fox.auto)
    cut = select(plan, {fox.id: played.take, box.id: box.auto})
    cut.scenes[0].by = "auto"  # as an older version of the app picked it
    when = dict(start=played.shots[0].start, end=played.shots[-1].end)
    for own in (
        Shots(cuts=[LeftOut(**when)]),
        Shots(edges=[Played(**when)]),
        Shots(keeps=[Played(**when)]),
        Shots(shots=played.shots),
    ):
        save(here.cut, cut)
        save(here.shots, own)
        assert analysed(here, spoken, FOX, BOX).scenes[0].take == played.take, own
    # an edge of the take that did not play: it is that one's, and stays when it plays again
    best = next(t for t in fox.takes if t.take == fox.auto)
    edge = Played(start=best.shots[0].start, end=best.shots[-1].end + 0.4)
    save(here.cut, cut)
    save(here.shots, Shots(edges=[edge]))
    assert analysed(here, spoken, FOX, BOX).scenes[0].take == best.take
    assert load(here.shots, Shots).edges == [edge]


def test_pick_says_most() -> None:
    """The automatic pick leaves out nothing that another take says, though it ranks lower: for a
    take without a pause, a short sentence was gone.
    """
    whole = f"{FOX} They do not agree. {BOX}"
    no_the, no_lazy = whole.replace("the ", ""), whole.replace("lazy ", "")
    slow = [(FOX, 0.0), (f"They do not agree. {BOX}", 4.9)]
    back = [(FOX[:-5], 0.0), (f"over the lazy dog. They do not agree. {BOX}", 4.0)]  # in itself
    for spoken, want in (
        ([*slow, (f"{FOX} {BOX}", 20.0)], whole),
        # one word that says something is enough
        ([*slow, (no_lazy, 20.0)], whole),
        # the recognition drops a small word now and then: the better one stays
        ([*slow, (no_the, 20.0)], no_the),
        # without "not", it says the opposite
        ([*slow, (whole.replace("not ", ""), 20.0)], whole),
        # and it stays for one word less than the other one says twice
        ([*back, (no_lazy, 20.0)], no_lazy),
        # or for one word, where the other one says something between that is in no script
        ([(whole.replace("dog", "sorry, let me see, dog"), 0.0), (no_lazy, 20.0)], no_lazy),
        # nor does it lose by what it says twice itself
        ([*back, *((text, t + 20) for text, t in slow)], f"{FOX[:-5]} over the {whole[35:]}"),
    ):
        a, det, env = detect(f"# Test\n\n{whole}\n", spoken)
        rank_takes.rank(det.groups, det.takes, Settings().scoring)
        (scene,) = scenes.build(a, [], env, FramingSettings()).scenes
        got = next(t for t in scene.takes if t.take == scene.auto)
        assert got.text == want, got


def test_grader() -> None:
    from shared import color_tables

    c = Color(temperature=0.6, tint=-0.3, contrast=0.2, saturation=1.0)
    # greys, BGR like the frames
    ramp = np.repeat(np.arange(256, dtype=np.uint8), 3).reshape(1, 256, 3)
    out, (r, g, b) = render.grader(c)(ramp), color_tables(c)[0]
    for ch, curve in ((2, r), (1, g), (0, b)):  # the renderer's frames are BGR
        assert np.array_equal(out[0, :, ch], np.round(np.array(curve) * 255).astype(np.uint8)), ch
    pixel = np.array([[[40, 120, 220]]], np.uint8)  # B, G, R
    grey = render.grader(Color(saturation=0))(pixel)[0, 0]
    assert (
        grey.max() - grey.min() <= 1
        and abs(int(grey[0]) - (0.2126 * 220 + 0.7152 * 120 + 0.0722 * 40)) <= 1
    )
    assert np.array_equal(render.grader(Color())(pixel), pixel)  # no correction: frames untouched


def test_skinner() -> None:
    assert render.skinner(Color()) is None  # no smoothing: frames untouched
    skin = render.skinner(Color(smoothing=1))
    grain = np.random.default_rng(0).normal(0, 3, (64, 64, 1))  # faint texture, as of pores
    patch = lambda bgr: np.clip(np.float64(bgr) + grain, 0, 255).astype(np.uint8)
    # the skin and the wall of our first test recording, BGR
    face, wall = patch((167, 125, 176)), patch((187, 130, 129))
    # the skin's texture fades
    assert (skin(face, 3).std(axis=(0, 1)) < 0.4 * face.std(axis=(0, 1))).all()
    assert np.array_equal(skin(wall, 3), wall)  # not skin: untouched
    edge = np.full((64, 64, 3), (167, 125, 176), np.uint8)
    edge[:, 32:] -= 60  # a strong edge on the skin, as of an eye or a lip, stays
    out = skin(edge, 3).astype(int)
    assert (abs(out[:, 31] - out[:, 32]) >= 58).all() and np.array_equal(out[:, :24], edge[:, :24])


def test_sound() -> None:
    from engine.analysis import voice_sound
    from shared import Sound, sound_filters

    rng = np.random.default_rng(1)
    x = rng.standard_normal(voice_sound.SR * 10) * 0.05
    e = dict(
        highpass=91.1,
        low_freq=204,
        low_gain=2.8,
        mid_freq=3730,
        mid_gain=-6.2,
        mid_q=2.48,
        high_freq=5050,
        high_gain=5.8,
    )
    # ratio 1: the compressor passes the sound as it is
    y = voice_sound.filtered(sound_filters(Sound(**e)), x)
    # the fit's maths is ffmpeg's
    assert (
        np.abs(
            voice_sound.bands(voice_sound.spectrum(y))
            - voice_sound.bands(voice_sound.spectrum(x) * voice_sound.eq_power(e))
        ).max()
        < 0.3
    )

    # a voice the shape of the references' (each third octave holds its TARGET power), then through
    # an EQ to undo
    voice = np.full(len(voice_sound._F), 1e-9)
    for t, m in zip(voice_sound.TARGET, voice_sound._IN):
        voice[m] = 10 ** (t / 10) / m.sum()
    off = dict(
        highpass=20,
        low_freq=300,
        low_gain=-5,
        mid_freq=2500,
        mid_gain=6,
        mid_q=1.5,
        high_freq=6000,
        high_gain=-5,
    )
    dull = voice * voice_sound.eq_power(off)
    eq, err = voice_sound.fit_eq(dull)
    start = np.sqrt(np.mean((voice_sound.bands(dull) - voice_sound.TARGET) ** 2))
    assert start > 3 and err < 1, (start, err, eq)
    eq, err = voice_sound.fit_eq(voice)
    # nothing to correct: (almost) no EQ
    assert all(abs(eq[k]) < 0.5 for k in voice_sound.EQ if k.endswith("_gain")), eq

    # speech whose 100 ms levels spread evenly over 24 dB, its peaks far further over its median
    # than the references': a compressor brings them closer
    flat = {k: v for k, v in Sound().model_dump().items() if k in voice_sound.EQ}
    uneven = rng.standard_normal(voice_sound.SR * 12) * np.repeat(
        10 ** (rng.uniform(-32, -8, 120) / 20), voice_sound.SR // 10
    )
    s, before, after = voice_sound.fit_compressor(uneven, flat)
    dist = lambda sp: sum((sp[k] - v) ** 2 for k, v in voice_sound.SPREAD.items())
    assert s.ratio > 1 and after["up"] < before["up"] - 1 and dist(after) < dist(before), (
        s,
        before,
        after,
    )

    # the gate: words come through whole, from their first millisecond; the room between them goes
    # down by the range
    n = voice_sound.SR
    t = np.arange(2 * n)
    # 2 words; a room at -80 dBFS
    x = (
        0.03 * np.sin(2 * np.pi * 220 * t / n) * (t % n < n // 2)
        + rng.standard_normal(2 * n) * 1e-4
    )
    off, on = (
        voice_sound.filtered(sound_filters(Sound(gate_threshold=-60, gate_range=r)), x)
        for r in (0, -18)
    )
    db = lambda a, b: 10 * np.log10(np.sum(on[a:b] ** 2) / np.sum(off[a:b] ** 2))
    assert abs(db(n, n + n // 50)) < 0.1 and abs(db(n // 20, n // 2)) < 0.01, (
        db(n, n + n // 50),
        db(n // 20, n // 2),
    )
    # once the gate has closed after the first word
    assert abs(db(int(0.7 * n), n) + 18) < 0.5, db(int(0.7 * n), n)

    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "sound.json"
        voice_sound.write(Sound(low_gain=1), f)
        assert load(f, Sound) == Sound(low_gain=1)
        voice_sound.write(Sound(low_gain=2), f)  # a new analysis replaces its own proposal ...
        assert load(f, Sound).low_gain == 2
        mine = Sound(by="user", low_gain=-3)
        save(f, mine)
        voice_sound.write(Sound(low_gain=2), f)  # ... but not what you saved in the page
        assert load(f, Sound) == mine
        f.write_text("{")
        voice_sound.write(Sound(low_gain=2), f)  # unreadable: kept aside, not lost
        assert (Path(d) / "sound.unreadable.json").read_text() == "{" and f.exists()
