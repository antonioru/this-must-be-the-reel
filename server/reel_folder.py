"""Where a reel is, as the server knows it."""

from __future__ import annotations

from pathlib import Path

from shared import Reel


class Place(Reel):
    """A reel as the server knows it: where its files are, what it is called, and its jobs."""

    root: Path  # the project's folder

    def __init__(self, slug: str, name: str, root: Path, jobs: str = "jobs") -> None:
        super().__init__(root, root / "edit", root / "analysis")
        self.slug = slug
        self.name = name
        self.exports = root / "exports"
        self.jobs = root / jobs  # state and logs of its jobs
