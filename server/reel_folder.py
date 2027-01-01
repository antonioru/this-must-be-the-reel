"""Where a reel is, as the server knows it."""

from __future__ import annotations

from pathlib import Path

from shared import Reel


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
