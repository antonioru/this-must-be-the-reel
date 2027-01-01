"""The step Scenes for Claude: what it reads of the scenes, and which changes it can make there.

claude_requests.py asks here. RULES tells Claude what the step is for and what each change does. A
ScenesStep has a reel's scenes as they stand: `told` puts them into words, and `fit` says whether
a change can be made.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence

from engine.analysis.cuts import HOLD_S
from engine.video.render import reel_time, timeline
from shared import (
    About,
    CaptionWord,
    Color,
    Cut,
    CutScene,
    Model,
    Reel,
    Scenes,
    Shots,
    Sound,
    Spelled,
    Word,
    load,
    read,
    respelled,
    with_own_shots,
)

from .brief import around

ZOOM = 2.5  # as close as a picture may come
NEXT_TO_S = 4  # the words of the recording this close to a scene are told with it
REACH_S = 10  # a scene's edge moves this far from its take at the most
CUT_S = 1e-3  # two shots this far apart have a cut between them: less is a rounding

RULES = """In this step the scenes are set: which take of each scene plays, where it is cut, how \
close the picture is, the colour and the voice. Icons, emojis, memes and sound effects are added \
in the next step, Creative (look at "step": "creative" for those), and the video is saved in the \
last one, Export.

Each scene is given as it plays: every word after the second it starts at, and every cut inside \
it. All times, in what you read and in your changes, are seconds of the recording, unless they \
are called seconds of the video.

The changes, by their "do":
- trim: {scene, start, end}: where a scene starts or ends; give only the one that moves. The only \
way to change where one scene meets the next. What it adds is what the recording has there: look \
at the words just before and after the scene.
- pause: {start, end}: plays that part of a silence that was left out at a cut inside a scene. \
From the silence's start, what is before the cut goes on for longer; up to its end, what is after \
it starts sooner.
- cut: {start, end}: leaves a stretch out: a silence, a word, a sentence, or a whole scene, from \
its start to its end.
- back: {start, end}: brings back what the user had left out there.
- take: {scene, take}: plays another take of the scene.
- speed: {scene, speed}: 1 is as recorded, 1.2 the fastest.
- frame: {start, end, zoom, zoom_end}: how close the picture is during that stretch. 1 is as wide \
as recorded, 1.3 close, 1.6 very close. With zoom_end it comes slowly closer, from zoom to \
zoom_end.
- smoothness: {values}, color: {values}, sound: {values}: settings of the whole video, listed \
below; give only those that change.
- word: {wrong, right}: a word or a name that the captions write wrong, exactly as it stands in \
the video's words, and as it should be. It is corrected everywhere, which can take a minute.
- undo: {}: takes back the last change.

How an editor does it:
- "This cut comes too early": what plays before it goes on for longer, by 0.3 to 0.8 s. Between \
two scenes that is a trim of the first one's end, inside a scene a pause.
- "Remove the silence between these scenes": trim the first to 0.06 s after its last word has \
ended, and the second to 0.06 s before its first word starts.
- A cut feels smooth when it falls in a silence, 0.15 to 0.25 s after the last word and just \
before the next one, and when the picture then changes clearly (1.2 times closer or wider, or \
more) or not at all: a small change looks like a mistake.
- Never start or end inside a word. A take is only changed when the user asks for another one, or \
says that this one is bad.
- "A bit" of colour is a step of about 0.1, "a lot" about 0.3.
"""


def _settings(now: Model) -> str:
    """The numbers of a part of the edit: what each does, how far it goes and how it stands."""
    out = []
    for name, field in type(now).model_json_schema()["properties"].items():
        if field.get("type") == "number":
            what = (
                field.get("description")
                or {
                    "closeups": (
                        "how much closer the closer shots come: 1 as planned, 0 all as wide as "
                        "the widest"
                    ),
                    "zooms": "how far the slow zooms go: 1 as planned, 0 none",
                    "pauses": "seconds more (below 0: less) that each pause keeps",
                }[name]
            )
            out.append(
                f"  {name} = {getattr(now, name):g} ({field['minimum']:g} to "
                f"{field['maximum']:g}): {what}"
            )
    return "\n".join(out)


def _words(words: Sequence[Word | CaptionWord], start: float, end: float) -> str:
    return " ".join(
        f"{w.start:.2f} {w.text}" for w in words if start <= (w.start + w.end) / 2 < end
    )


class ScenesStep:
    """The scenes of a reel as they stand, for Claude to read and to change."""

    def __init__(self, reel: Reel) -> None:
        self.plan = load(reel.scenes, Scenes)
        self.cut = with_own_shots(load(reel.cut, Cut), reel.shots)
        self.own = read(reel.shots, Shots)  # what the user changed
        self.heard = [
            Word.model_validate(w)
            for w in json.loads(reel.transcript.read_text())["data"]["words"]
        ]
        self.timeline = timeline(self.cut)
        self.color, self.sound = read(reel.color, Color), read(reel.sound, Sound)
        self.scenes = {s.id: s for s in self.plan.scenes}
        # where each take starts and ends, as it was planned
        self.planned = {
            t.take: (t.start, t.end) for s in self.plan.scenes for t in s.takes + s.excluded
        }
        # what the user left out of the take that each scene plays
        self.left_out = {
            s.scene: [
                c
                for c in self.own.cuts
                if c.end > self.planned[s.take][0] and c.start < self.planned[s.take][1]
            ]
            for s in self.cut.scenes
        }
        # the takes that each scene could play instead
        self.others = {
            s.scene: [
                t
                for t in self.scenes[s.scene].takes + self.scenes[s.scene].excluded
                if t.take != s.take
            ]
            for s in self.cut.scenes
        }

    # ---- what Claude reads ----

    def told(self, about: About) -> str:
        """Put them into words, with what the user has in front of them."""
        seconds = sum(shot.frames for shot in self.timeline.shots) / self.timeline.fps
        out = [f"THE VIDEO: {len(self.cut.scenes)} scenes, {seconds:.0f} s."]
        for n, scene in enumerate(self.cut.scenes, 1):
            out += self._scene(n, scene)
        out.append(f"\nsmoothness:\n{_settings(self.own.smoothness)}")
        out.append(f"\ncolor:\n{_settings(self.color)}")
        out.append(f"\nsound:\n{_settings(self.sound)}")
        out += self._in_front(about)
        return "\n".join(out)

    def _scene(self, n: int, scene: CutScene) -> list[str]:
        """The n-th scene: what plays and what is said there, and what else there is for it."""
        out = [f"\nSCENE {n} (scene {scene.scene}, take {scene.take}, speed {scene.speed:g})"]
        if scene.shots:
            start, end = scene.shots[0].start, scene.shots[-1].end
            out[0] += (
                f": seconds {reel_time(self.timeline, start) or 0:.1f} to "
                f"{(reel_time(self.timeline, end - 0.05) or 0):.1f} of the video, {start:.2f} to "
                f"{end:.2f} of the recording"
            )
            before = _words(self.heard, start - NEXT_TO_S, start)
            after = _words(self.heard, end, end + NEXT_TO_S)
            out += [
                f"  just before it in the recording: {before or 'nothing is said'}",
                *self._shots(scene),
                f"  it ends at {end:.2f}; just after it in the recording: "
                f"{after or 'nothing is said'}",
            ]
        else:
            out.append("  the user has left it out")
        if gone := self.left_out[scene.scene]:
            out.append(
                "  left out by the user: "
                + ", ".join(f"{c.start:.2f} to {c.end:.2f}" for c in gone)
            )
        for take in self.others[scene.scene]:
            out.append(
                f"  another take, {take.take}: {take.end - take.start:.0f} s"
                f"{f' ({take.reason})' if take.reason else ''}: {take.text[:240]}"
            )
        return out

    def _shots(self, scene: CutScene) -> list[str]:
        """What is said in each shot of a scene, and what is between two of them."""
        out = []
        for i, shot in enumerate(scene.shots):
            if i:
                before = scene.shots[i - 1].end
                out.append(
                    f"  | CUT: the silence from {before:.2f} to {shot.start:.2f} is left out"
                    if shot.start - before > CUT_S
                    else f"  | the picture changes at {shot.start:.2f}"
                )
            last = max(
                (w.end for w in scene.words if shot.start <= w.start < shot.end), default=None
            )
            closer = f" slowly to {shot.crop_end.zoom:.2f}" if shot.crop_end else ""
            ends = f" (the last word ends at {last:.2f})" if last else ""
            said = _words(scene.words, shot.start, shot.end)
            out.append(f"  zoom {shot.crop.zoom:.2f}{closer}: {said}{ends}")
        return out

    def _in_front(self, about: About) -> list[str]:
        """Where the user looks, the cut that is nearest to it, and the scene they have open."""
        out, tl = [], self.timeline
        called = {s.scene: f"scene {n} ({s.scene})" for n, s in enumerate(self.cut.scenes, 1)}
        if about.at is not None and (looks := reel_time(tl, about.at)) is not None:
            out.append(
                f"\nTHE USER LOOKS AT second {looks:.1f} of the video, {about.at:.2f} of the "
                f"recording: {around(tl, looks)}"
            )
            cuts, frames = [], 0
            for old, new in zip(tl.shots, tl.shots[1:]):
                frames += old.frames
                if old.scene != new.scene or new.start - old.end > CUT_S:
                    cuts.append((frames / tl.fps, old, new))
            if cuts:
                when, old, new = min(cuts, key=lambda c: abs(c[0] - looks))
                out.append(
                    f"The cut nearest to it is {abs(when - looks):.1f} s "
                    f"{'before' if when <= looks else 'after'} it, "
                    + (
                        f"where {called[old.scene]} ends, at {old.end:.2f}, and "
                        f"{called[new.scene]} starts, at {new.start:.2f}"
                        if old.scene != new.scene
                        else f"inside {called[old.scene]}: the silence from {old.end:.2f} to "
                        f"{new.start:.2f} is left out"
                    )
                )
        if about.scene in self.scenes:
            out.append(f"THE USER HAS OPEN: {called[about.scene]}")
        return out

    # ---- what it may change ----

    def fit(self, change: dict) -> dict:
        """Return the change as the page makes it. A ValueError says why it cannot be made."""
        do, duration = change["do"], self.plan.source.duration_s
        if "scene" in change and change["scene"] not in self.scenes:
            raise ValueError(
                f"there is no scene {change['scene']!r}: they are {', '.join(self.scenes)}"
            )
        if do == "take":
            scene = self.scenes[change["scene"]]
            if change["take"] not in [t.take for t in scene.takes + scene.excluded]:
                raise ValueError(f"{change['scene']} has no take {change['take']!r}")
        if do == "speed" and not 1 <= change["speed"] <= self.plan.max_speed:
            raise ValueError(f"a speed is from 1 to {self.plan.max_speed}")
        if do == "word":
            return self._word(change)
        if do in ("smoothness", "color", "sound"):
            starts: dict[str, Model] = {
                "smoothness": self.own.smoothness,
                "color": Color(),
                "sound": Sound(),
            }
            type(starts[do]).model_validate(starts[do].model_dump() | change["values"])
        if do == "trim":
            self._trim(change)
        elif "start" in change and not 0 <= change["start"] < change["end"] <= duration:
            raise ValueError(
                "a stretch goes from a start to a later end, within the recording's "
                f"{duration:.1f} s"
            )
        return self._frame(change) if do == "frame" else change

    def _word(self, change: dict) -> dict:
        """The correction of a word, as the user's own spelling when the script lacks the word."""
        wrong, right = change["wrong"], change["right"]
        # it goes into the script, where brackets, a # and a new line are no words
        if not re.fullmatch(r"[^\[\]<>#\n]*\w[^\[\]<>#\n]*", right):
            raise ValueError(f"{right!r} is not a word")

        # and not right already: the "700" of a script's "700 dollars" lacks no dollars
        def written(text: str) -> bool:
            text = text.replace(right, " ") if wrong in right else text
            return bool(re.search(rf"(?<!\w){re.escape(wrong)}(?!\w)", text))

        if any(written(s.script_text) for s in self.plan.scenes):
            return change
        # heard, not written: the script has no such word to correct, so the captions get a
        # spelling of the user's own
        own = [Spelled(wrong=wrong, right=right)]
        if all(respelled(s.words, own) == s.words for s in self.cut.scenes):
            raise ValueError(
                f"the captions do not write {wrong!r}, nor does the script: give the wrong words "
                "exactly as the video's words above have them"
            )
        return change | {"own": True}

    def _trim(self, change: dict) -> None:
        """Make sure that a scene's new edge is near its take, and its start before its end."""
        take = next(s.take for s in self.cut.scenes if s.scene == change["scene"])
        begins, ends = self.planned[take]
        start, end = change.get("start"), change.get("end")
        if start is None and end is None:
            raise ValueError("a trim needs a start or an end")
        last = min(ends + REACH_S, self.plan.source.duration_s)
        if (start is not None and not max(0, begins - REACH_S) <= start < ends) or (
            end is not None and not begins < end <= last
        ):
            raise ValueError(
                f"{change['scene']} plays {begins:.2f} to {ends:.2f} of the recording: its start "
                "and its end stay near these"
            )

    def _frame(self, change: dict) -> dict:
        """The framing, up to a shot's own ends when less than HOLD_S of the shot would be left."""
        if not all(1 <= zoom <= ZOOM for zoom in (change["zoom"], change.get("zoom_end") or 1)):
            raise ValueError(f"a zoom is from 1 to {ZOOM:g}")
        change = dict(change)
        for shot in (shot for s in self.cut.scenes for shot in s.shots):
            if shot.start < change["start"] < min(shot.start + HOLD_S, shot.end):
                change["start"] = shot.start
            if max(shot.end - HOLD_S, shot.start) < change["end"] < shot.end:
                change["end"] = shot.end
        if change["end"] - change["start"] < HOLD_S:
            raise ValueError(
                f"the picture stays as close as it is for at least {HOLD_S:g} s: take what is "
                "around it too"
            )
        return change
