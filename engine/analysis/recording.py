"""What is known of a recording once its words are paired with the script.

takes.py and its parts (attempts.py, passages.py, boundaries.py) work on one Recording. A token is
a spoken word as the aligner compared it with the script (AlignedToken); it goes by its number
here, `k`. Its place is the number of the script's word that it says.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence

import numpy as np

from shared import AlignedToken, AudioAnalysis, FaceSample, Script, Source, VisualAnalysis, Word

from . import loudness
from .match_script import SAID


class Recording:
    """The words of a recording, each paired with the script, and its sound and picture.

    env: how loud it is, 100 times a second (loudness.py).
    """

    def __init__(
        self,
        script: Script,
        words: list[Word],
        tokens: list[AlignedToken],
        env: np.ndarray,
        audio: AudioAnalysis,
        source: Source,
        visual: VisualAnalysis,
    ) -> None:
        self.script, self.words, self.tokens = script, words, list(tokens)
        self.env, self.audio, self.source, self.visual = env, audio, source, visual
        # the sentence of each word of the script
        self.sentence = {
            place: s for s in script.sentences for place in range(s.tokens[0], s.tokens[1] + 1)
        }
        self._face_times = [f.t for f in visual.faces]

    # ---- the words of a token ----

    def first_word(self, k: int) -> Word:
        """The word that token k starts with."""
        return self.words[self.tokens[k].word]

    def last_word(self, k: int) -> Word:
        """The word that token k ends with."""
        return self.words[self.last_index(k)]

    def last_index(self, k: int) -> int:
        """The number of token k's last word (a merged token like "chatgpt" spans two words)."""
        t = self.tokens[k]
        return t.word if t.word_to is None else t.word_to

    def pause(self, k0: int, k1: int) -> float:
        """Longest pause between the words of two tokens (0 inside one word).

        Words spoken in between (chatter, ad-libs) split it: what matters is how long the presenter
        was silent.
        """
        a, b = self.last_index(k0), self.tokens[k1].word
        return max(
            (max(0.0, self.words[i + 1].start - self.words[i].end) for i in range(a, b)),
            default=0.0,
        )

    def text(self, first: int, last: int) -> str:
        """What was heard from one word to another, by their numbers."""
        return " ".join(w.text for w in self.words[first : last + 1])

    # ---- the script ----

    def said(self, k: int) -> bool:
        """Whether token k says a word of the script."""
        return self.tokens[k].op in SAID

    def place(self, k: int) -> int:
        """The place in the script of a token that says a word of it."""
        place = self.tokens[k].script_token
        assert place is not None  # it says one
        return place

    def places(self, tokens: Iterable[int]) -> set[int]:
        """All places in the script that these tokens say."""
        return {self.place(k) for k in tokens if self.said(k)}

    def first_place(self, tokens: Iterable[int]) -> int:
        """The place that the first of these tokens says that says one."""
        return next(self.place(k) for k in tokens if self.said(k))

    def last_place(self, tokens: Sequence[int]) -> int:
        """The place that the last of these tokens says that says one."""
        return self.first_place(reversed(tokens))

    def written(self, first: int, last: int) -> str:
        """The script's text from one place to another."""
        raw = self.script.raw
        return " ".join(
            [raw[first] or self.script.tokens[first]] + [r for r in raw[first + 1 : last + 1] if r]
        )

    def leave_out(self, tokens: Iterable[int]) -> None:
        """Make these tokens off-script: they say nothing of the script after all."""
        for k in tokens:
            self.tokens[k] = self.tokens[k].model_copy(
                update={"op": "off", "script_token": None, "run": None}
            )

    def take_in(self, tokens: Iterable[int]) -> None:
        """Make these tokens extra words of a delivery, which the script does not have."""
        for k in tokens:
            self.tokens[k] = self.tokens[k].model_copy(update={"op": "ins", "script_token": None})

    # ---- the sound and the picture ----

    def silence(self, start: float, end: float) -> float:
        """The longest silence from start to end, in seconds."""
        if end <= start:
            return 0.0
        return loudness.longest_silence(self.env, start, end, self.audio.speech_threshold_db)

    def faces(self, start: float, end: float) -> list[FaceSample]:
        """What was seen of the face from start to end."""
        times = self._face_times
        return self.visual.faces[bisect_left(times, start) : bisect_right(times, end)]

    def face_near(self, t: float) -> FaceSample | None:
        """What was seen of the face at a moment, or next after it."""
        if not self._face_times:
            return None
        return self.visual.faces[min(len(self._face_times) - 1, bisect_left(self._face_times, t))]

    def camera_cuts(self, start: float, end: float) -> list[float]:
        """The physical cuts between start and end."""
        return [shot.start for shot in self.visual.shots[1:] if start < shot.start < end]

    def motion(self, start: float, end: float) -> float | None:
        """How much the picture moves from start to end; None when that is not known."""
        f0, f1 = self.source.frame_at(start), self.source.frame_at(end)
        if f1 <= f0 or not self.visual.motion:
            return None
        return float(np.mean(self.visual.motion[f0:f1]))
