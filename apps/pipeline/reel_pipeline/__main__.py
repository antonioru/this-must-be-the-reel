"""Command line of the pipeline app (`reel`, or `python -m reel_pipeline`).

  reel download-models             fetch the ASR + face models (once per machine)
  reel new --video REC.mov         make a reel of its own for a recording: its folder in projects/
  reel analyze [INPUT_DIR]         the stages probe, audio, sound, asr, visual, detect and report
  reel analyze --until asr         stop after a stage (cached stages are reused)
  reel analyze --force asr,visual  recompute cached stages
  reel evaluate --truth FILE       compare detected takes with a ground truth
  reel sfx                         propose sound effects for the edit, from library/sfx/
  reel render                      the edit as a video: output/reel.mp4
  reel render --4k                 the same at 2160x3840, to post: output/reel-4k.mp4
  reel render --1080               the same at 1080x1920: output/reel-1080.mp4
  reel cover                       the still for its post, as output/cover/cover.json has it
  reel ask --project rec           what Claude asks for beside the page: JSON in, JSON out
  reel analyze --project rec       any of these for one project, in its own folder

`reel analyze` writes what it finds into output/analysis/, replacing the previous run's files, and
starts the edit in output/edit/: cut.json (the take, speed and framing of each scene), color.json
(the house look), sound.json (the proposed sound) and three empty files that you or an agent fill
in: shots.json (shots to frame another way than planned, see README.md), overlays.json (the icons,
texts and memes to show, see OVERLAYS.md) and sfx.json (once the overlays are there, `reel sfx`
proposes sounds to go with them, see SFX.md). The page (`reel-ui`, apps/ui) changes the edit; `reel
render` reads output/edit/ and nothing else. `reel analyze` and `reel sfx` both write
output/sounds.json, which says what each sound of library/sfx/ goes with. A new analysis of the
same recording keeps what you saved there; for another recording, the old edit is moved aside
(output/edit.<time>/) and a new one starts.

With --project, a folder or its name in projects/, a command takes the project's recording and
script, reads and writes the project's analysis/, edit/ and exports/ in place of output/, and keeps
what the sounds go with in its analysis/sounds.json. An option that names a file or folder still
wins.
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import subprocess
import sys
from pathlib import Path
from typing import get_args

import numpy as np
from reel_ir import (
    Color,
    Cover,
    Cut,
    Faces,
    IconStyle,
    Language,
    Model,
    Overlays,
    Project,
    Sound,
    SoundEffects,
    Source,
    library_dir,
    models_dir,
    read,
    speech_model,
    with_own_shots,
)

from . import language
from .config import find_inputs, load_settings
from .pipeline import STAGES

log = logging.getLogger("reel")


def _stages(text: str) -> frozenset[str]:
    """The value of --force."""
    named = frozenset(s.strip() for s in text.split(",") if s.strip())
    if unknown := named - set(STAGES):
        raise argparse.ArgumentTypeError(f"unknown stage(s): {', '.join(sorted(unknown))}")
    return named


def parser() -> argparse.ArgumentParser:
    """The command line.

    Each command names its function (run), and those with rules of their own what to call when they
    are broken (misused).
    """
    ap = argparse.ArgumentParser(
        prog="reel", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    dl = sub.add_parser("download-models", help="download the ASR and face-detection models")
    dl.set_defaults(run=_download_models)
    dl.add_argument("--config", type=Path, help="TOML settings file")
    dl.add_argument(
        "--language",
        choices=get_args(Language),
        default="en",
        help=(
            "the language to understand (default: en). One speech model is for English, and one "
            "for all the others"
        ),
    )

    nw = sub.add_parser(
        "new", help="make a project, a reel's own folder, for a recording; prints JSON"
    )
    nw.set_defaults(run=_new)
    nw.add_argument(
        "--video",
        type=Path,
        required=True,
        help="the recording: read where it is, never copied or changed",
    )
    nw.add_argument("--script", type=Path, help="its script: .md, .txt, .srt or .vtt")
    nw.add_argument("--name", help="what the reel is called (default: the recording's file name)")
    nw.add_argument(
        "--language",
        choices=get_args(Language),
        default="en",
        help="what is spoken in it (default: en)",
    )
    nw.add_argument(
        "--check",
        action="store_true",
        help="only say whether the recording and the script can be used",
    )

    of = argparse.ArgumentParser(add_help=False)
    of.add_argument(
        "--project",
        metavar="PROJECT",
        help="the project it is for: its folder, or its name in projects/",
    )

    an = sub.add_parser(
        "analyze", parents=[of], help="detect shots, speech, takes and script associations"
    )
    an.set_defaults(run=_analyze)
    an.add_argument(
        "input_dir",
        nargs="?",
        type=Path,
        help="folder with one video and one Markdown script (default: input)",
    )
    an.add_argument("--video", type=Path, help="raw recording (overrides discovery)")
    said = an.add_mutually_exclusive_group()
    said.add_argument(
        "--script", type=Path, help="its script: .md, .txt, .srt or .vtt (overrides discovery)"
    )
    said.add_argument(
        "--no-script",
        action="store_true",
        help="make the script from what is said in the recording",
    )
    an.add_argument(
        "--analysis", type=Path, help="where the analysis writes (default: output/analysis)"
    )
    an.add_argument("--edit", type=Path, help="the edit it starts (default: output/edit)")
    an.add_argument("--config", type=Path, help="TOML settings file (see README)")
    an.add_argument("--until", choices=STAGES, default="report", help="last stage to run")
    an.add_argument(
        "--force",
        type=_stages,
        default="",
        help=f"comma-separated stages to recompute ({', '.join(STAGES[1:5])})",
    )

    ev = sub.add_parser(
        "evaluate", parents=[of], help="score analysis.json against a ground-truth file"
    )
    ev.set_defaults(run=_evaluate)
    ev.add_argument("--truth", type=Path, required=True)
    ev.add_argument(
        "--analysis", type=Path, help="folder containing analysis.json (default: output/analysis)"
    )
    ev.add_argument(
        "--tolerance", type=float, default=0.5, help="boundary match tolerance in seconds"
    )

    fx = sub.add_parser(
        "sfx", parents=[of], help="propose sound effects for the edit, into its sfx.json"
    )
    fx.set_defaults(run=_sfx)
    fx.add_argument("--edit", type=Path, help="the edit (default: output/edit)")
    fx.add_argument(
        "--library",
        type=Path,
        help=(
            "folder with the sounds, each named for what it goes with, see SFX.md (default: "
            "library/sfx)"
        ),
    )

    rd = sub.add_parser("render", parents=[of], help="render the edit to a video")
    rd.set_defaults(run=_render)
    rd.add_argument(
        "--edit",
        type=Path,
        help=(
            "folder with cut.json, shots.json, color.json, sound.json, overlays.json, faces.json "
            "and sfx.json, the only files read (default: output/edit)"
        ),
    )
    rd.add_argument(
        "--out",
        type=Path,
        help="video to write (default: output/reel.mp4, with --4k output/reel-4k.mp4, "
        "with --1080 output/reel-1080.mp4)",
    )
    size = rd.add_mutually_exclusive_group()
    size.add_argument(
        "--4k",
        dest="short",
        action="store_const",
        const=2160,
        help=(
            "draw it at 4K, 2160 px on its short side (2160x3840), to post on Instagram and TikTok"
        ),
    )
    size.add_argument(
        "--1080",
        dest="short",
        action="store_const",
        const=1080,
        help="draw it at 1080 px on its short side (1080x1920)",
    )

    cv = sub.add_parser(
        "cover", parents=[of], help="draw the reel's cover, the still for its post; prints JSON"
    )
    cv.set_defaults(run=_cover)
    cv.add_argument("--edit", type=Path, help="the edit (default: output/edit)")
    cv.add_argument(
        "--auto",
        action="store_true",
        help="only propose plain covers for a --project: prints their settings, writes nothing",
    )
    cv.add_argument(
        "--from",
        dest="settings",
        type=Path,
        help="its settings (default: cover/cover.json beside the edit)",
    )
    cv.add_argument(
        "--out", type=Path, help="picture to write (default: cover/cover.jpg beside the edit)"
    )

    ak = sub.add_parser(
        "ask",
        parents=[of],
        help=(
            "what Claude asks for (a JSON list on stdin): prints the answers as JSON, changes "
            "nothing of the edit"
        ),
    )
    ak.set_defaults(run=_ask)
    ak.add_argument(
        "--work", type=Path, help="the folder where `creative run` waits for the ideas"
    )

    cr = sub.add_parser("creative", help="the creative analysis: icons, texts, memes and sounds")
    do = cr.add_subparsers(dest="do", required=True)
    bf = do.add_parser("brief", parents=[of], help="write what a creative analysis starts from")
    bf.set_defaults(run=_creative_brief)
    ck = do.add_parser("check", parents=[of], help="check the overlays and sounds")
    ck.set_defaults(run=_creative_check, misused=ck.error)
    for one in (bf, ck):
        one.add_argument("--edit", type=Path, help="the edit (default: output/edit)")
    ck.add_argument(
        "--candidate",
        type=Path,
        metavar="FILE",
        help=(
            'check this file, {"overlays": […], "effects": […]}, in place of the edit\'s two: '
            "writes nothing, and needs --json --frames none"
        ),
    )
    ck.add_argument(
        "--frames",
        choices=("auto", "none"),
        default="auto",
        help="draw the frames that are missing or out of date, or none (default: auto)",
    )
    ck.add_argument(
        "--json",
        action="store_true",
        help=(
            "print the check as JSON, and exit with 0 also when it refuses an entry, as with "
            "--project"
        ),
    )
    rn = do.add_parser(
        "run",
        parents=[of],
        help="wait for the overlays and sounds that Claude proposes in the conversation",
    )
    rn.set_defaults(run=_creative_run, misused=rn.error)
    rn.add_argument(
        "--icons",
        choices=get_args(IconStyle),
        default="hand",
        help="the style of the icons (default: hand, the hand-drawn one)",
    )
    return ap


def fill_in(args: argparse.Namespace) -> None:
    """Fill in the files and folders that no option named.

    They are the project's or, without --project, those in input/, output/ and library/.
    """
    from .project import find

    p = find(args.project) if getattr(args, "project", None) else None
    at = p or Path("output")
    size = {None: "", 2160: "-4k", 1080: "-1080"}[getattr(args, "short", None)]
    defaults: dict[str, Path | None] = {
        "analysis": at / "analysis",
        "edit": at / "edit",
        "library": Path("library/sfx"),
        "input_dir": Path("input"),
        "out": (p / "exports" if p else at) / f"reel{size}.mp4",
    }
    args.sounds = p / "analysis/sounds.json" if p else Path("output/sounds.json")
    if args.cmd == "analyze":
        args.library = None
    if p:
        project = Project.load(p)
        language.of(project)
        if args.cmd in ("analyze", "render", "cover") and (wrong := project.problem()):
            raise ValueError(wrong[1])
        if getattr(args, "input_dir", None):
            raise ValueError("give a folder with a recording, or --project, not both")
        defaults |= {"library": library_dir() / "sfx", "video": Path(project.recording.path)}
        if args.cmd == "analyze" and not args.script:
            script = None if args.no_script else project.script
            args.no_script = not script
            defaults["script"] = p / script if script else None
    args.project = p
    if args.cmd == "cover":
        defaults["out"] = (p or (args.edit or at / "edit").parent) / "cover/cover.jpg"
    for name, value in defaults.items():
        if getattr(args, name, ...) is None:
            setattr(args, name, value)


def _part[M: Model](edit: Path, name: str, model: type[M]) -> M:
    """A file of the edit. Every part of it is needed: none is made up here."""
    f = edit / name
    if not f.exists():
        raise FileNotFoundError(
            f"{f} not found: `reel analyze` starts the edit, the page saves it"
        )
    return model.model_validate_json(f.read_text())


def _draw_cover(edit: Path, folder: Path, settings: Path) -> tuple[np.ndarray, list[float]]:
    from . import cover

    cut = _part(edit, "cut.json", Cut)
    color = _part(edit, "color.json", Color)
    faces = _part(edit, "faces.json", Faces)
    try:
        return cover.draw(
            Cover.model_validate_json(settings.read_text()), cut, color, faces, edit, folder
        )
    except ValueError as e:
        raise ValueError(f"the cover: {e}") from None


# ---------- the commands: each gives its exit status ----------


def _download_models(args: argparse.Namespace) -> int:
    from .models import download_models

    download_models(
        models_dir(), load_settings(args.config).asr_model or speech_model(args.language)
    )
    return 0


def _new(args: argparse.Namespace) -> int:
    from . import project

    # a script in any alphabet has words, also where English was left chosen: the analysis asks
    # then
    language.current = ""
    print(
        json.dumps(
            project.check_recording(args.video, args.script)
            if args.check
            else project.new(args.video, args.script, args.name, args.language)
        )
    )
    return 0


def _same_recording(a: Source, b: Source) -> bool:
    """Whether the two are the recording of one project.

    Its time is new when a copy was put back, its path when a link leads to it.
    """
    return (Path(a.path).resolve(), a.size_bytes) == (Path(b.path).resolve(), b.size_bytes)


def _analyze(args: argparse.Namespace) -> int:
    from .pipeline import run, same_file

    run(
        find_inputs(args.input_dir, args.video, args.script, args.no_script),
        args.analysis,
        args.edit,
        load_settings(args.config),
        args.until,
        args.force,
        args.sounds,
        args.library,
        _same_recording if args.project else same_file,
    )
    return 0


def _evaluate(args: argparse.Namespace) -> int:
    from .evaluate import evaluate

    print(evaluate(args.analysis / "analysis.json", args.truth, args.tolerance))
    return 0


def _sfx(args: argparse.Namespace) -> int:
    from .sfx import write

    write(args.edit, args.library, args.sounds)
    return 0


def _render(args: argparse.Namespace) -> int:
    from . import cover
    from .overlays import Drawer
    from .render import render, timeline
    from .sfx import Mixer

    edit = args.edit
    ovl, sfx = read(edit / "overlays.json", Overlays), read(edit / "sfx.json", SoundEffects)
    cut = with_own_shots(_part(edit, "cut.json", Cut), edit)
    if args.short:  # the same edit, every frame drawn at that many px on its short side
        cut.output = tuple(round(x * args.short / min(cut.output) / 2) * 2 for x in cut.output)
    tl = timeline(cut, _part(edit, "color.json", Color), _part(edit, "sound.json", Sound))
    render(
        tl,
        args.out,
        Drawer(tl, ovl, _part(edit, "faces.json", Faces), edit) if ovl.overlays else None,
        Mixer(tl, sfx, ovl, edit) if sfx.effects else None,
    )
    own = cover.files(edit, args.project) / "cover.json"
    try:  # its cover comes last: whatever is wrong with that, the video is there
        # not beside a preview
        if args.short and own.exists() and Cover.model_validate_json(own.read_text()).with_video:
            cover.write(_draw_cover(edit, own.parent, own)[0], args.out.with_suffix(".jpg"))
            log.info("its cover is in %s", args.out.with_suffix(".jpg"))
    except Exception as e:
        log.warning("%s. The video is made without its cover", e)
    return 0


def _cover(args: argparse.Namespace) -> int:
    from . import cover

    if args.auto:
        if not args.project:
            raise ValueError("say which project: --project")
        print(
            json.dumps({"covers": [c.model_dump(mode="json") for c in cover.plain(args.project)]})
        )
        return 0
    folder = cover.files(args.edit, args.project)
    img, heights = _draw_cover(args.edit, folder, args.settings or folder / "cover.json")
    cover.write(img, args.out)
    print(json.dumps({"heights": heights}))
    return 0


def _ask(args: argparse.Namespace) -> int:
    from . import ask

    if not args.project:
        raise ValueError("say which project: --project")
    print(
        json.dumps(
            ask.answers(
                args.project, library_dir(), args.sounds, json.loads(sys.stdin.read()), args.work
            )
        )
    )
    return 0


def _creative_folders(args: argparse.Namespace) -> tuple[Path, Path]:
    """Where the creative analysis writes, and the library it takes from."""
    return (
        args.project or args.edit.parent
    ) / "creative", library_dir() if args.project else Path("library")


def _creative_brief(args: argparse.Namespace) -> int:
    from . import creative

    out, library = _creative_folders(args)
    creative.brief(args.edit, out, library, args.sounds, args.project)
    return 0


def _creative_check(args: argparse.Namespace) -> int:
    from . import creative

    if args.candidate and not (args.json and args.frames == "none"):
        args.misused("--candidate needs --json --frames none")
    log.info("step check 1/1")
    out, library = _creative_folders(args)
    found = creative.check(
        args.edit,
        out,
        library,
        args.project,
        args.frames == "auto",
        args.candidate,
        (lambda _: None) if args.json else print,
    )
    if args.json:
        print(found.model_dump_json(indent=1))
    # a project's: what is refused is a result, in check.json
    return 0 if found.ok or args.json or args.project else 1


def _creative_run(args: argparse.Namespace) -> int:
    from . import creative_run

    if not args.project:
        args.misused("it needs --project")
    creative_run.run(args.project, args.sounds, args.icons)
    return 0


def _stopped(*_: object) -> None:
    """End the command as an error does, so that what it was making is cleaned up.

    The page's Stop sends SIGTERM.
    """
    signal.signal(signal.SIGTERM, signal.SIG_IGN)  # a second one must not cut the cleaning short
    sys.exit(128 + signal.SIGTERM)


def main(argv: list[str] | None = None) -> int:
    """Runs one command. What goes wrong is one ERROR line in the log, and exit status 1."""
    signal.signal(signal.SIGTERM, _stopped)
    args = parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        fill_in(args)
        return args.run(args)
    except subprocess.CalledProcessError as e:
        # ffmpeg. "exit status N." is what jobs.py looks for
        why = " ".join(
            (
                e.stderr
                if isinstance(e.stderr, str)
                else (e.stderr or b"").decode(errors="replace")
            ).split()
        )
        # without a word, or by a signal, something outside ended it, such as a computer without
        # memory: no ERROR, so the page says that it was cut off
        log.log(
            logging.ERROR if why and e.returncode > 0 else logging.INFO,
            "%s ended with exit status %d. %s",
            e.cmd[0],
            e.returncode,
            why[-2000:],
        )
    except (ValueError, OSError, RuntimeError) as e:
        log.error("%s", e)
    return 1


if __name__ == "__main__":
    sys.exit(main())
