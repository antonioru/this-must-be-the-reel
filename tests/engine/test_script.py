"""The script: the formats it comes in (script.to_markdown), the one made from the recording when
none is given (write_script.py), and that another recording's audio is never reused. Needs ffmpeg
for the last one.
"""

import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pytest
from made_up import recording

from engine import language, script
from engine.analysis import stages, write_script
from engine.analysis.evaluate import evaluate
from engine.analysis.match_script import similarity
from engine.config import Inputs, Settings
from shared import AudioAnalysis, Reel, Shot, Sound, Transcript, VisualAnalysis, Word

TEXT = """The baker's cat sleeps on the oven. It doesn't mind the heat, does it? [Cat on screen]

# 1 rule of the shop: never wake the cat before 7.

On Mondays she sells bread & jam at 2,000 markets...
"""
SRT = """1
00:00:01,000 --> 00:00:02,000
The baker's cat <i>sleeps

2
00:00:02,100 --> 00:00:03,500 X1:10 X2:20
on</i> the oven. It doesn't

3
00:00:03,500 --> 00:00:05,000
{\\an8}mind the heat,

does it? [Cat on screen]

4
00:00:07,000 --> 00:00:08,000
# 1 rule of the shop: never
5
00:00:08,000 --> 00:00:09,000
wake the cat before 7.

6
00:00:09,000 --> 00:00:09,500

7
00:00:09,500 --> 00:00:11,000
On Mondays she sells bread & jam at 2,000 markets...
"""
VTT = """WEBVTT - a title
Kind: captions

STYLE
::cue { color: red }

NOTE this is not said
nor this

intro
00:01.000 --> 00:02.000 align:start position:0%
<v Ann>The baker's <c.loud>cat</c> <00:01.500>sleeps

00:02.000 --> 00:05.000
on the oven. It doesn't mind the heat, does it? [Cat on screen]

00:07.000 --> 00:09.000
# 1 rule of the shop: never
wake the cat before 7.

00:11.500 --> 00:12.000
On Mondays she sells bread &amp; jam at 2,000 markets...
"""


def load(name: str, data: str | bytes) -> script.Script:
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / name
        f.write_bytes(data.encode() if isinstance(data, str) else data)
        return script.load(f, ["sources"])


def same(a: script.Script, b: script.Script) -> None:
    assert (a.tokens, a.raw, a.breaks) == (b.tokens, b.raw, b.breaks), (a.raw, b.raw)
    assert [p.text for p in a.paragraphs] == [p.text for p in b.paragraphs], (
        a.paragraphs,
        b.paragraphs,
    )


def test_formats() -> None:
    md = load("a.md", TEXT.replace("# 1", "\\# 1"))
    assert len(md.paragraphs) == 3 and md.paragraphs[1].text.startswith("# 1 rule"), md.paragraphs
    for name, data in (("a.txt", TEXT), ("a.SRT", SRT), ("a.vtt", VTT)):
        same(load(name, data), md)
        same(load(name, b"\xef\xbb\xbf" + data.replace("\n", "\r\n").encode()), md)
    assert [p.section for p in load("a.md", "\ufeff# Title\n\nSaid.").paragraphs] == ["Title"]
    assert load("a.txt", "Caf\xe9 \x93noir\x94".encode("latin-1")).raw == ["Café", "“noir”"]
    with pytest.raises(ValueError, match="^a.pdf is not a .md, .txt, .srt or .vtt file.$"):
        load("a.pdf", TEXT)


def test_rolling() -> None:
    """Captions that stay while the next line comes in, as YouTube writes them, are said once."""

    def srt(*cues: str) -> str:
        return "\n\n".join(
            f"{i}\n00:00:{i:02},000 --> 00:00:{i + 1:02},000\n{c}" for i, c in enumerate(cues, 1)
        )

    for cues in (
        ["one two", "one two", "three four"],
        ["one two", "one two\nthree four", "three four"],
        ["one two\nthree four", "one two\nthree four"],
    ):
        assert load("a.srt", srt(*cues)).tokens == ["one", "two", "three", "four"], cues
    assert load("a.srt", srt("one two", "three", "one two")).tokens == [
        "one",
        "two",
        "three",
        "one",
        "two",
    ]
    for name, data in (
        ("a.md", ""),
        ("a.txt", ""),
        ("a.srt", ""),
        ("a.vtt", ""),
        ("a.srt", srt("", "", "")),
        ("a.srt", "1\n\n2\n\n3\n"),
        ("a.vtt", "WEBVTT\n\nNOTE only this\n"),
    ):
        with pytest.raises(ValueError, match="No spoken text"):
            load(name, data)


CAT = "The baker's cat sleeps on the oven. It does not mind the heat at all."
BREAD = "On Mondays she sells warm bread to everyone in the village."
SONG = "In the evening they close the shop and sing one very old song."


def spoken(*said: tuple[str, float]) -> list[Word]:
    """(text, start) with words 0.3 s long, 0.1 s apart."""
    words: list[Word] = []
    for text, t in said:
        for k, w in enumerate(text.split()):
            words.append(
                Word(i=len(words), text=w, start=t + 0.4 * k, end=t + 0.4 * k + 0.3, conf=0.9)
            )
    return words


def apart(*said: str) -> list[Word]:
    """These, one after the other, each 20 s after the one before."""
    return spoken(*((text, 20 * k) for k, text in enumerate(said)))


TAKES = spoken(
    ("The baker's cat sleeps on", 0),
    ("The baker's cat sleep on the oven. It does not mind the heat at all.", 5),
    ("Okay, one more time.", 14),
    (CAT, 18),
    ("On Mondays she sells warm bread to everyone in the village.", 28),
    ("On Mondays she", 36),
    ("On Mondays she sells warm bread to everyone in the village.", 40),
    ("In the evening they close the", 50),
    ("In the evening they close the shop and sing one very old song", 55),
    (SONG, 66),
)


@pytest.fixture(autouse=True)
def every_word_stands(monkeypatch) -> None:
    """In each recording of these tests, every word that was said stands in the script or in the
    list of what was left out. One that was heard a little differently counts as the same.
    """
    make = write_script.make

    def checked(words: list[Word], gap_s: float) -> str:
        md = make(words, gap_s)
        there = script.normalize(re.sub(r"<!--.*?-->|\[Left out at [\d:]+:", "", md))
        said = script.normalize(" ".join(w.text for w in words))
        nowhere = [t for t in said if max(similarity(t, x) for x in there) < 0.8]
        assert not nowhere, (nowhere, md)
        return md

    monkeypatch.setattr(write_script, "make", checked)


def passages(md: str) -> list[str]:
    return [p.text for p in script.parse(md, Path("x"), []).paragraphs]


def test_make() -> None:
    md = write_script.make(TAKES, 1.5)
    remark = "[Left out at 0:14: Okay, one more time.]"
    assert md == "\n\n".join([write_script.HEAD, CAT, remark, BREAD, SONG]) + "\n", md
    assert passages(md) == [CAT, BREAD, SONG]


def test_make_left_out() -> None:
    """A line of the script that reads as a remark: it stands where it was said, once however often
    that was, and is in the script without its brackets.
    """
    line, okay = "So [much] for the cat.", "Okay."
    said = [(CAT, 0), (CAT, 55), (line, 69.7), (okay, 73), (BREAD, 80), (okay, 93), (BREAD, 95)]
    md = write_script.make(spoken(*said), 1.5)
    shown = "So (much) for the cat."
    out = [f"[Left out at 1:10: {shown}]", "[Left out at 1:13: Okay.]"]
    assert md == "\n\n".join([write_script.HEAD, CAT, *out, BREAD]) + "\n", md
    assert passages(md) == [CAT, BREAD]
    assert passages(md.replace(out[0], shown)) == [CAT, shown, BREAD]
    # right after the last attempt
    good = ("That one was good.", 27)
    md = write_script.make(spoken((CAT, 0), (CAT, 10), (CAT, 20), good), 1.5)
    assert passages(md) == [CAT] and "[Left out at 0:27: That one was good.]" in md, md
    # alike, but said in one breath: each is listed
    alike = spoken((CAT, 0), (CAT, 10), ("Nobody owns the plan. Nobody reads the plan.", 20))
    md = write_script.make(alike, 1.5)
    assert ": Nobody owns the plan.]" in md and ": Nobody reads the plan.]" in md, md


@pytest.mark.parametrize(("name", "most"), [("en", 15), ("it", 10)])
def test_make_longest_remark(monkeypatch, name: str, most: int) -> None:
    """Where most is said again, what is said only once is a remark, by itself or beside a longer
    line that two others say without it: up to so many words.
    """
    monkeypatch.setattr(language, "current", name)
    roof = "It does not mind the heat and it purrs when it rains on the old roof".split()
    flour = "Every day at six she takes the flour up to the top and counts each sack of it twice."
    for n in (most, most + 1):
        it = " ".join(roof[:n]) + "."
        its = [it] if n > most else []
        for said, want in (
            ([BREAD, BREAD, SONG, SONG, it], [BREAD, SONG, *its]),
            ([BREAD, BREAD, flour, flour, f"{it} {flour}"], [BREAD, " ".join([*its, flour])]),
        ):
            md = write_script.make(apart(*said), 1.5)
            assert passages(md) == want, md


def test_make_said_through_again() -> None:
    """Who says the whole video once more, also minutes later: each sentence stands there once, and
    none of them is a remark.
    """
    through = [(CAT, 0), (BREAD, 10), (SONG, 20)]
    okay = [("Okay.", 30 + 2 * k) for k in range(16)]
    md = write_script.make(spoken(*through, *okay, *((s, t + 70) for s, t in through)), 1.5)
    assert passages(md) == [CAT, BREAD, SONG], md


def test_make_remark_again() -> None:
    """A remark that is made again and again, after one sentence and then another, is none of the
    script, and stands in the list once.
    """
    good = "This one was pretty good."
    md = write_script.make(apart(CAT, good, BREAD, BREAD, good, SONG), 1.5)
    want = [write_script.HEAD, CAT, f"[Left out at 0:20: {good}]", BREAD, SONG]
    assert md == "\n\n".join(want) + "\n", md


def test_make_sentence_again() -> None:
    """A sentence that comes back is no remark: after the same one as before, or before the same
    one, where a shorter one does not count. Nor is it one when no other has come and gone in the
    meantime, or only one that was also said with it.
    """
    # too long for remarks, where they are said only once
    flour = "Every day at six she takes the flour up to the top and counts each sack of it twice."
    oven = "Nobody who comes in from the cold ever forgets how warm it is beside the old oven."
    roof = "It does not mind the heat and it purrs when it rains on the old roof."
    for said in (
        [roof, BREAD, oven, roof, BREAD, flour],  # the video once more
        [roof, BREAD, oven, "Once more.", BREAD, flour],
        [roof, BREAD, oven, flour, BREAD, oven],  # a part of it once more, at the end
        [roof, BREAD, oven, flour, BREAD, "That is it."],
        [oven, roof, BREAD, oven, BREAD, roof],  # the other one was there before
        [roof, BREAD, oven, BREAD, roof, oven],  # the other one comes again
        [roof, f"{BREAD} {oven}", BREAD, roof],
    ):
        md = write_script.make(apart(*said), 1.5)
        assert BREAD in passages(md), md


def test_make_order() -> None:
    """The sentences stand as they were first said, also where the last attempt at one of them has
    another one beside it, or says one between two only in part. What was forgotten at first stands
    where the last attempt says it.
    """
    cat, heat = CAT.split(". ")
    for said, want in (
        ([CAT, BREAD, BREAD, f"{SONG} {CAT}"], [CAT, BREAD, SONG]),  # the opening again at the end
        ([CAT, BREAD, BREAD, SONG, f"{CAT} {SONG}"], [CAT, BREAD, SONG]),
        ([CAT, f"{cat}. It does not mind. {BREAD}"], [f"{cat}.", heat, BREAD]),
        ([f"{CAT} {SONG}", f"{CAT} {BREAD} {SONG}"], [f"{CAT} {BREAD} {SONG}"]),
    ):
        md = write_script.make(apart(*said), 1.5)
        assert passages(md) == want, md


def test_make_alike() -> None:
    """Sentences that are alike on purpose, a pause apart, count as one said again. Those that are
    not in the script are in the list, before or after the one that is, as they were said: also
    where other sentences have the words that they lose, as this "not". One that says nothing more
    than another in the list is not listed.
    """
    no, yes, lamp = "You do not need a studio.", "You do need a studio.", "You need a lamp."
    camera = no.replace("studio", "camera")
    said = [(CAT, 0), ("You do not", 8), (camera, 10), (no, 13), (yes, 16), (lamp, 19)]
    md = write_script.make(spoken(*said, (BREAD, 25)), 1.5)
    before = [f"[Left out at 0:10: {camera}]", f"[Left out at 0:13: {no}]"]
    want = [write_script.HEAD, CAT, *before, yes, f"[Left out at 0:19: {lamp}]", BREAD]
    assert md == "\n\n".join(want) + "\n", md


def test_make_pieces() -> None:
    """Passages tried whole and in halves; a remark in one breath with a take, a slip, and an end
    that only the last take has.
    """
    a, b = CAT.split(". ")
    a += "."
    md = write_script.make(
        spoken(
            (CAT, 0),
            (a, 10),
            (b, 20),
            (f"No, not good. {CAT} Let's do it again.", 30),
            (CAT, 50),
            (BREAD, 60),
            (
                "On Mondays she sells warm On Mondays she sells warm bread to everyone in the "
                "village.",
                70,
            ),
            (f"{BREAD} Come and see us.", 80),
        ),
        1.5,
    )
    assert passages(md) == [CAT, f"{BREAD} Come and see us."], md
    assert (
        "[Left out at 0:30: No, not good.]" in md
        and "Let's do it again.]" in md
        and md.count("Left out") == 2
    ), md


def test_make_broken_off() -> None:
    """Who breaks off and begins again makes no full stop. What they begin is a sentence of its own
    all the same: after a short pause, in the same breath, or where only a comma was heard. So is
    what they say after a pause instead.
    """
    shop = f"{BREAD[:-1]}, {SONG}"
    for said, want in (
        ([("On Mondays she sells", 0), (BREAD, 2.1)], [BREAD]),
        ([(f"On Mondays she sells {BREAD}", 0)], [BREAD]),
        ([(f"It likes the heat, {BREAD}", 0), (shop, 20)], ["It likes the heat,", shop]),
        ([("On Mondays she", 0), (CAT, 5)], [CAT]),
    ):
        md = write_script.make(spoken(*said), 1.5)
        assert passages(md) == want, md


def test_make_one_breath() -> None:
    """A line that comes back in one breath makes no remarks of the sentences beside it. Nor does
    one that only one other attempt says, or a short one that somebody always adds.
    """
    back, more = "It smells so good.", f"There is more to it. {BREAD}"
    md = write_script.make(spoken((f"{back} {BREAD} {back} {SONG} {back} {CAT}", 0)), 1.5)
    assert "Left out" not in md and all(said in md for said in (BREAD, SONG, CAT)), md
    md = write_script.make(spoken((CAT, 0), (CAT, 10), (BREAD, 20), (more, 30)), 1.5)
    assert passages(md) == [CAT, more], md
    md = write_script.make(apart(*(f"{said} And that's it." for said in (CAT, BREAD, SONG))), 1.5)
    assert "Left out" not in md, md


def test_make_first_word_missed() -> None:
    """An attempt without the first word: that word stays with the others."""
    md = write_script.make(spoken((BREAD.removeprefix("On "), 0), (BREAD, 20), (BREAD, 40)), 1.5)
    assert md == f"{write_script.HEAD}\n\n{BREAD}\n", md


def test_make_two_words() -> None:
    """Two words by themselves are in many sentences: they make no one line of two of them, neither
    between the two nor after both. They are no remark either.
    """
    bread, song = [(BREAD, 0), (BREAD, 10)], [(SONG, 25), (SONG, 35)]
    for said in ([*bread, ("In the", 20), *song], [*bread, *song, ("In the", 45)]):
        md = write_script.make(spoken(*said), 1.5)
        assert passages(md) == [BREAD, SONG] and "Left out" not in md, md


def test_make_goes_back() -> None:
    """Somebody who goes back in themselves says some of it twice. An attempt that says the line
    whole, and once, goes first.
    """
    for last in (
        "to everyone she sells warm bread",
        "she sells warm bread to everyone in the village.",
    ):
        said = [(BREAD, 0), (f"On Mondays she sells warm bread {last}", 20)]
        md = write_script.make(spoken(*said), 1.5)
        assert passages(md) == [BREAD], md


def test_make_one_word_less() -> None:
    """Said again with one word more or less, the last attempt goes, as with any other: also where
    it corrects a sentence between two others. Not one that broke off before the last word, or
    lacks more than one.
    """
    whole, less = "She sells warm bread.", "She sells bread."
    for said, want in (
        ([(CAT, 0), (less, 10), (whole, 20)], [CAT, whole]),
        ([(CAT, 0), (whole, 10), (less, 20)], [CAT, less]),
        ([(f"{CAT} {less}", 0), (f"{whole} {SONG}", 8)], [CAT, f"{whole} {SONG}"]),
        ([(CAT, 0), (whole, 10), ("She sells warm", 20)], [CAT, whole]),
        ([(CAT, 0), (whole, 10), ("Warm bread.", 20)], [CAT, whole]),
    ):
        md = write_script.make(spoken(*said), 1.5)
        assert passages(md) == want, md


def test_make_once() -> None:
    """Nothing repeats: whatever is long enough is a passage, also sentences that are alike, and
    the short is listed.
    """
    alike = (
        "Nobody owns the plan for it. Nobody reads the plan for it. It works. It works for you."
    )
    md = write_script.make(
        spoken((CAT, 0), ("Okay.", 10), (BREAD, 15), (alike, 25), ("And then we ate.", 35)), 1.5
    )
    assert passages(md) == [CAT, BREAD, alike, "And then we ate."] and "0:10: Okay.]" in md, md
    remarks = spoken(("Okay.", 0), ("One more time.", 10), ("That was good.", 20))
    for few in ([], spoken(("One two three four", 0)), remarks):
        with pytest.raises(ValueError) as e:
            write_script.make(few, 1.5)
        assert str(e.value) == write_script.NO_SPEECH


def test_analysis() -> None:
    """The analysis writes the script it makes, and finds the same takes with it once it is given
    back unchanged.
    """
    end = TAKES[-1].end + 1
    env = np.full(int(end / 0.01), -80.0)
    for w in TAKES:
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
    vis = VisualAnalysis(
        analysis_size=(270, 480),
        shot_detector="none",
        faces=[],
        motion=[],
        brightness=[],
        shots=[Shot(id="S1", start=0, end=end, start_frame=0, end_frame=int(end * 25))],
    )
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        (d / "edit").mkdir()

        def detect(given: Path | None):
            p = stages.StageRunner(
                Inputs(video=d / "x.mov", script=given),
                Reel(None, d / "edit", d / "analysis"),
                Settings(),
                set(),
            )
            heard = Transcript(model="none", chunks=[], words=TAKES)
            a = p.detect(recording(end), env, aud, heard, vis, Sound())
            return a.takes, a.groups, a.off_script

        made = detect(None)
        assert [g.script_text for g in made[1]] == [CAT, BREAD, SONG] and len(made[0]) == 9, made
        assert detect(None) == made
        (d / "script.md").write_text((d / "analysis/script.generated.md").read_text())
        assert detect(d / "script.md") == made
        # one run against another
        itself = evaluate(d / "analysis/analysis.json", d / "analysis/analysis.json")
        assert (
            "Passages: 3, 3 in the other" in itself
            and "9 detected, 9 in truth, 9 matched" in itself
        ), itself


def test_result_of_another_version(tmp_path) -> None:
    """A stage's result that cannot be read, such as one that another version of the app wrote, is
    made again. It stopped every analysis of that recording.
    """
    saved = tmp_path / "voice.json"
    for text in ('{"key": "a", "data": {"no_such_field": 1}}', '{"key": "a"}', '{"key": "a', ""):
        saved.write_text(text)
        assert stages._load(saved, "a", Sound) is None and not saved.exists(), text
    stages._save(saved, "a", Sound())
    assert stages._load(saved, "a", Sound) == Sound()


def test_another_recording() -> None:
    """Another recording in the same analysis folder is heard anew, also after a run that was
    stopped while it was heard.
    """
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        for name, seconds in (("a", 1), ("b", 2)):
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc=s=64x64:r=25",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine",
                    "-t",
                    str(seconds),
                    "-pix_fmt",
                    "yuv420p",
                    str(d / f"{name}.mov"),
                ],
                check=True,
            )

        def heard(name: str) -> int:
            p = stages.StageRunner(
                Inputs(video=d / f"{name}.mov", script=None),
                Reel(None, d / "edit", d / "analysis"),
                Settings(),
                set(),
            )
            samples, sr, env, _ = p.audio(p.look()[0])
            assert abs(len(env) * 0.01 - len(samples) / sr) < 0.05, (
                "the envelope is another recording's"
            )
            return round(len(samples) / sr)

        assert (heard("a"), heard("b"), heard("a")) == (1, 2, 1)
        was = (d / "analysis/audio16k.wav").stat().st_mtime_ns
        assert heard("a") == 1 and (d / "analysis/audio16k.wav").stat().st_mtime_ns == was, (
            "not reused"
        )
        # b's wav is there, and then it stops
        envelope, stages.loudness.envelope_db = stages.loudness.envelope_db, None
        try:
            heard("b")
        except TypeError:
            pass
        finally:
            stages.loudness.envelope_db = envelope
        assert heard("a") == 1
