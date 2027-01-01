"""What the server's parts share: a reel's Place, and RequestError with its sentences.

The sentences are those of docs/ux.md ("Errors").
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

# A full disk: in the words of Python and ffmpeg; by the numbers of Windows, whose words are in the
# user's language; and by ffmpeg's exit status, -28, where nobody kept its words
FULL = re.compile(r"No space left on device|\[WinError (39|112)\]|exit status (228|4294967268)\.")

# The sentences of docs/ux.md ("Errors"), by code: those that the server says itself (the rest
# come from the pipeline).
TEXT = {
    "no_file": "There is no file at {path}.",
    "not_video": "{name} is not a video that can be opened here. A MOV or MP4 file works best.",
    "no_ffmpeg": (
        "The tool that reads videos is missing. Ask Claude to open the editor again: that "
        "fetches it."
    ),
    "no_room": "Not enough room on the disk: {free} free, about {needed} needed.",
    "disk_full": "The disk is full. Make room on it, then try again.",
    "not_readable": (
        "This computer did not let the app open {name}. Ask Claude to help you allow it."
    ),
    "bad_script": "There are no spoken words in {name}.",
    "script_type": "{name} is not a .md, .txt, .srt or .vtt file.",
    "recording_moved": "The recording is not where it was: {path}. Put it back there to go on.",
    "busy": '{job} of "{project}" is running. One job at a time: wait for it, or stop it.',
    "interrupted": "It was cut off when the app closed. Start it again.",
    "cut_off": "It was cut off before the end. Close other programs, then start it again.",
    "not_analysed": "The analysis has not run yet.",
    "scenes_first": "Save the scenes first: that is the button Next in the step Scenes.",
    "too_large": "{name} is too large ({size}; at most {most}).",
    # for Claude to read (claude.py)
    "no_page_open": (
        "The editor is ready, and no page shows it now. Open {url} in the browser pane, as the "
        "skill says, then ask again."
    ),
    "page_busy": "The page is still at work on something. Ask again in a moment.",
    "page_silent": "The page did not answer in time. Look at what it shows, then ask again.",
    "nothing_left": "At least one scene has to stay in the video.",
    "refused": "Not saved. {entry}: {why}",
    "changed_elsewhere": (
        "The edit was changed somewhere else since you opened it. Reload to see it; your last "
        "change was not saved."
    ),
    "library_type": "{name} does not work here. Use {types}.",
    "no_page": (
        "This copy of the editor has no page. Get the complete one, as "
        "https://github.com/antonioru/this-must-be-the-reel says, or build the page in a "
        "terminal: cd apps/ui/web && pnpm install && pnpm build"
    ),
}


class RequestError(Exception):
    """A request that is refused: the server answers {error, code} and `more`, with this status.

    `more` is such as "entries". The error is the code's own sentence, filled in with `words`,
    unless another is given.
    """

    def __init__(
        self,
        status: int,
        code: str,
        error: str | None = None,
        more: dict | None = None,
        **words: object,
    ) -> None:
        self.status = status
        self.code = code
        self.error = error or TEXT[code].format(**words)
        self.more = more or {}
        super().__init__(self.error)


class Place(NamedTuple):
    """Where a reel is.

    In single mode (`reel-ui --analysis A --edit E`) there is no project: `root` is None.
    """

    slug: str
    name: str
    jobs: Path  # state and logs of its jobs
    root: Path | None
    edit: Path
    analysis: Path  # read only

    @property
    def home(self) -> Path:
        """The folder of the reel; in single mode, the one that the edit is in."""
        return self.root or self.edit.parent
