"""What the server's parts share: a reel's Place, and RequestError with its sentences.

The sentences are those of docs/ux.md ("Errors").
"""

from __future__ import annotations

import re
from pathlib import Path

from reel_ir import PROBLEMS, Reel

# A full disk: in the words of Python and ffmpeg; by the numbers of Windows, whose words are in the
# user's language; and by ffmpeg's exit status, -28, where nobody kept its words
FULL = re.compile(r"No space left on device|\[WinError (39|112)\]|exit status (228|4294967268)\.")

# The sentences of docs/ux.md ("Errors"), by code: those of both apps, and those that only the
# server says
TEXT = PROBLEMS | {
    "disk_full": "The disk is full. Make room on it, then try again.",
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


class Place(Reel):
    """A reel as the server knows it: where its files are, what it is called, and its jobs.

    In single mode (`reel-ui --analysis A --edit E`) there is no project: `root` is None.
    """

    def __init__(
        self, slug: str, name: str, jobs: Path, root: Path | None, edit: Path, analysis: Path
    ) -> None:
        super().__init__(root, edit, analysis)
        self.slug = slug
        self.name = name
        self.jobs = jobs  # state and logs of its jobs
