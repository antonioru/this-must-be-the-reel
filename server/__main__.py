"""Command line of the server (`reel-ui`, or `python -m server`)."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
from pathlib import Path

from . import install_ffmpeg, tell
from .projects import single
from .routes import serve


def _stopped(*_: object) -> None:
    """End the start as an error does: curl goes, and what it got.

    SIGTERM comes while ffmpeg does, as Claude ends a background command.
    """
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # a second one must not cut the cleaning short
    sys.exit(128 + signal.SIGTERM)


def main(argv: list[str] | None = None) -> int:
    """Open the editor, or say something to the one that is open (`tell`)."""
    # of Claude, to the editor that is open
    if (argv := sys.argv[1:] if argv is None else argv)[:1] == ["tell"]:
        return tell.main(argv[1:])
    ap = argparse.ArgumentParser(
        prog="reel-ui",
        description="Make reels in the browser: upload a recording, "
        "review its scenes, add pictures and sounds, export.",
    )
    ap.add_argument(
        "--analysis",
        type=Path,
        help="one edit alone: what `reel analyze` found for it, scenes.json and "
        "voice.wav (with --edit only: output/analysis)",
    )
    ap.add_argument(
        "--edit",
        type=Path,
        help="one edit alone: the folder that `reel render` reads (with --analysis only: "
        "output/edit). With neither, the page shows every reel of projects/",
    )
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="don't open the page")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        if not (args.analysis or args.edit):
            tell.opens()
        if data := os.environ.get("REEL_DATA"):  # from start.sh or start.ps1
            signal.signal(signal.SIGTERM, _stopped)  # `serve` has its own, later
            install_ffmpeg.ready(Path(data))
        place = (
            single(args.analysis or Path("output/analysis"), args.edit or Path("output/edit"))
            if args.analysis or args.edit
            else None
        )
        serve(place, args.port, not args.no_browser)
    except (ValueError, OSError) as e:
        logging.getLogger("server").error("%s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
