"""The reels (C3, C10 and C11 of docs/contracts.md).

The list, how each stage of one stands (worked out from its files alone), its script, its frames,
and the start of a new one: the recording that the page sends into input/, and `reel new`.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import unicodedata
from collections.abc import Iterable
from datetime import datetime
from itertools import count
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from reel_ir import SLUG, Language, Project, Scenes, input_dir, iso, now, projects_dir, put, system

from . import files, jobs
from .base import TEXT, Place, RequestError

log = logging.getLogger(__name__)

VIDEO_EXTS = (".mov", ".mp4", ".m4v", ".mkv")
SCRIPT_EXTS = (".md", ".markdown", ".txt", ".srt", ".vtt")
SINGLE = "Only for reels made in this page."
# bytes to leave free beside a recording: its analysis and an export need some
ROOM = 2_000_000_000
_writing = threading.Lock()  # of project.json: two requests would each write back what they read


def single(analysis: Path, edit: Path) -> Place:
    """The one reel of single mode, slug "edit".

    It is an analysis and its edit in folders of your own.
    """
    path = analysis / "scenes.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: run `reel analyze` (apps/pipeline) first")
    video = Path(Scenes.model_validate_json(path.read_text()).source.path)
    if not video.exists():
        raise FileNotFoundError(f"source video {video} not found")
    return Place("edit", video.stem[:80], edit.parent / "jobs", None, edit, analysis)


def place(slug: str) -> Place | None:
    """The reel of projects_dir() with that slug.

    The slug is checked before it is joined to a path.
    """
    if not re.fullmatch(SLUG, slug) or len(slug) > 60:
        return None
    root = projects_dir() / slug
    if not (root / "project.json").is_file():
        return None
    return Place(
        slug, Project.load(root).name, root / "jobs", root, root / "edit", root / "analysis"
    )


def existing(slug: str) -> Place:
    """The same. Fail when there is none."""
    if not (found := place(slug)):
        raise RequestError(404, "invalid", "There is no such reel.")
    return found


def _problem(place: Place, p: Project) -> tuple[str, str] | None:
    """What is wrong with the recording, or with the ordinary copy that the analysis made of it.

    The copy is a large file, so people delete it.
    """
    copy = place.analysis / "recording.mp4"
    if (
        (wrong := p.problem())
        or copy.is_file()
        or not (place.analysis / "recording.json").is_file()
    ):
        return wrong
    return "recording_moved", TEXT["recording_moved"].format(path=copy)


def recording(place: Place) -> Path:
    """The recording, to be read only; Fail when it is not there, or not the same any more.

    Of a phone's, the ordinary copy that the analysis has made (reel_pipeline/ordinary.py), once
    there is one: it has the same times, and every browser plays it.
    """
    if place.root:
        p = Project.load(place.root)
        if wrong := _problem(place, p):
            raise RequestError(409, *wrong)
        # recording.json is there only beside a copy that is whole, and of this recording
        return (
            place.analysis / "recording.mp4"
            if (place.analysis / "recording.json").is_file()
            else Path(p.recording.path)
        )
    video = Path(
        Scenes.model_validate_json((place.analysis / "scenes.json").read_text()).source.path
    )
    if not video.is_file():
        raise RequestError(409, "recording_moved", path=video)
    return video


def ready_for(place: Place, kind: str) -> None:
    """Fail with what a job still waits for: the analysis, the saved scenes, or the recording."""
    if place.root is None:
        return
    p = Project.load(place.root)
    if kind not in ("models", "analyze"):
        if not (place.edit / "cut.json").exists():
            raise RequestError(409, "not_analysed")
        if kind in ("creative", "export") and not p.scenes_saved_at:
            raise RequestError(409, "scenes_first")
    # an analysis makes the copy again
    if kind != "sfx" and (wrong := p.problem() if kind == "analyze" else _problem(place, p)):
        raise RequestError(409, *wrong)


# ---------- how a reel stands ----------


def _newest(*files: Path) -> float:
    """The time of the last change of any of them, 0 without any."""
    return max((f.stat().st_mtime for f in files if f.exists()), default=0)


def exports(place: Place) -> list[Path]:
    """The exported videos, the newest first (not the preview, exports/reel.mp4)."""
    if place.root is None:
        found = [place.edit.parent / "reel-4k.mp4"]
    else:
        found = [
            f
            for f in (place.root / "exports").glob("reel-*.mp4")
            if re.fullmatch(r"reel-(4k|1080)(-\d{8}-\d{6})?\.mp4", f.name)
        ]
    return sorted((f for f in found if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)


def stale(place: Place, video: Path) -> bool:
    """Whether the edit has changed since a video of it was begun.

    That is the time in its name, or else when it was finished.
    """
    m = re.search(r"\d{8}-\d{6}", video.name)
    begun = datetime.strptime(m[0], "%Y%m%d-%H%M%S").timestamp() if m else video.stat().st_mtime
    # the name has whole seconds: a save right before it is in it
    return int(_newest(*place.edit.glob("*.json"))) > begun


def undecided(place: Place) -> tuple[int, int]:
    """How many entries the overlays and the sounds have, and how many cards wait for a decision.

    The cards of the review, as the page counts them (doc.ts, `cards`): a picture with its sounds
    is one, and waits while any of them is `by: auto`.
    """
    every = []
    for name, part in (("overlays.json", "overlays"), ("sfx.json", "effects")):
        try:
            every += [
                (part, e if isinstance(e, dict) else {})
                for e in json.loads((place.edit / name).read_text())[part]
            ]
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError) as wrong:
            # a mistake made by hand: the review says it, the list goes on
            log.warning("%s: %s", place.edit / name, wrong)
    names = [e.get("text") or e.get("asset") for part, e in every if part == "overlays"]
    waits = set()
    for i, (part, e) in enumerate(every):
        # a sound goes with the nth overlay of the name it gives; one whose overlay is not in the
        # edit is a card of its own
        same = (
            [k for k, name in enumerate(names) if name == e.get("overlay")]
            if part == "effects" and e.get("overlay")
            else []
        )
        nth = e.get("nth", 1)
        if e.get("by") == "auto":
            waits.add(same[nth - 1] if isinstance(nth, int) and 0 < nth <= len(same) else i)
    return len(every), len(waits)


def script_source(place: Place) -> str:
    """Where the reel's script is from: "given", "generated" by the analysis, or "none" yet."""
    if place.root is None:
        return "none"
    if Project.load(place.root).script:
        return "given"
    return "generated" if (place.analysis / "script.generated.md").exists() else "none"


def _stages(place: Place) -> dict:
    """The table of C11, the first row that fits."""

    def is_(state: str, note: str = "") -> dict:
        return {"state": state, "note": note}

    done = exports(place)
    export = jobs.read(place, "export")["state"]
    ex = (
        is_("running", "Exporting")
        if export == "running"
        else is_("attention", "The export failed")
        if export == "failed"
        else is_("ready", "Not exported yet")
        if not done
        else is_("attention", "Changed since the last export")
        if stale(place, done[0])
        else is_("done")
    )
    if place.root is None:  # its scenes are what it is for: it opens there
        return {
            "analysis": is_("blocked", SINGLE),
            "scenes": is_("ready", "Choose the takes"),
            "creative": is_("blocked", SINGLE),
            "export": ex,
        }
    saved, found = Project.load(place.root).scenes_saved_at, place.analysis / "scenes.json"
    job = jobs.read(place, "analyze")
    wrong = {
        "failed": "The analysis failed",
        "stopped": "The analysis was stopped",
        "interrupted": "The analysis was cut off",
    }
    late = (
        found.exists()
        and job["ended"]
        and datetime.fromisoformat(job["ended"]).timestamp() < int(found.stat().st_mtime)
    )
    an = (
        is_("running", "Analysing")
        if job["state"] == "running"
        else is_("attention", wrong[job["state"]])
        if job["state"] in wrong and not late
        else is_("ready", "Not analysed yet")
        if not found.exists()
        else is_("attention", "Script not confirmed")
        if script_source(place) == "generated"
        else is_("done")
    )
    sc = (
        is_("blocked", TEXT["not_analysed"])
        if not found.exists()
        else is_("done")
        if saved
        else is_("ready", "Choose the takes")
    )
    creative, (every, todo) = jobs.read(place, "creative")["state"], undecided(place)
    wait = is_("blocked", TEXT["scenes_first"])
    cr = (
        is_("running", "Claude is at work")
        if creative == "running"
        else wait
        if not saved
        else is_("attention", f"{todo} to review")
        if todo
        else is_("attention", "The creative analysis failed")
        if creative == "failed"
        else is_("done")
        if every or (place.root / "creative" / "report.json").exists()
        else is_("ready", "Not run yet")
    )
    return {
        "analysis": an,
        "scenes": sc,
        "creative": cr,
        "export": ex if saved or export == "running" else wait,
    }


def card(place: Place) -> dict:
    """A reel as the list shows it."""
    if place.root is None:
        src = Scenes.model_validate_json((place.analysis / "scenes.json").read_text()).source
        problem, seconds, at = None, src.duration_s, place.edit
        if not Path(src.path).is_file():
            problem = "recording_moved", TEXT["recording_moved"].format(path=src.path)
        changed = _newest(*at.glob("*.json"), place.analysis / "scenes.json")
    else:
        p = Project.load(place.root)
        problem, seconds = _problem(place, p), p.recording.duration_s
        changed = _newest(
            place.root / "project.json",
            place.analysis / "scenes.json",
            *place.edit.glob("*.json"),
            *place.jobs.glob("*.json"),
            *(place.root / "creative").glob("*.json"),
        )
    return {
        "slug": place.slug,
        "name": place.name,
        "duration_s": seconds,
        "changed_at": iso(changed),
        "problem": problem and dict(zip(("code", "text"), problem)),
        "stages": _stages(place),
    }


def cards() -> list[dict]:
    """Every reel, the newest change first.

    A folder that is none is passed over: one broken file does not hide the rest.
    """
    out = []
    for f in projects_dir().iterdir() if projects_dir().is_dir() else ():
        try:
            if p := place(f.name):
                out.append(card(p))
        except (ValueError, OSError) as e:
            log.warning("%s is left out of the list: %s", f, e)
    return sorted(out, key=lambda c: c["changed_at"], reverse=True)


def detail(place: Place) -> dict:
    """A reel as its own page shows it: its card, its script and its recording."""
    summary = None
    # the page analyses a reel without scenes again
    if sc := files.made(place.analysis / "scenes.json", Scenes):
        summary = {
            "scenes": len(sc.scenes),
            "takes": sum(len(s.takes) for s in sc.scenes),
            "left_out": sum(len(s.excluded) for s in sc.scenes),
            "analysed_at": sc.generated_at,
        }
    p = Project.load(place.root) if place.root else None
    r = p.recording if p else sc and sc.source
    assert r  # single mode has an analysis (single)
    return card(place) | {
        "single": place.root is None,
        "script": script_source(place),
        "summary": summary,
        "language": p.language if p else "en",
        "language_sure": p is None or p.language_sure,
        "recording": {"path": r.path, "width": r.width, "height": r.height, "fps": r.fps},
    }


def frame(place: Place, at: float) -> Path:
    """The recording's picture at a second, small, kept once it is made."""
    at = round(max(0.0, min(at, 1e6)), 1)
    f = place.home / "frames" / f"{at:.1f}.jpg"
    if not f.is_file():
        video = recording(place)
        f.parent.mkdir(exist_ok=True)
        part = f.with_name(f".{f.stem}-{threading.get_ident()}.jpg")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-ss",
                str(at),
                "-i",
                str(video),
                "-frames:v",
                "1",
                "-vf",
                "scale=300:-2",
                "-q:v",
                "4",
                str(part),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
        )
        if not part.is_file():
            raise RequestError(404, "invalid", "There is no picture there.")
        put(part, f)
    return f


# ---------- what the server changes in project.json ----------


def _change(place: Place, **what: str | bool) -> None:
    assert place.root  # in single mode, nobody comes here
    with _writing:
        Project.load(place.root).model_copy(update=what).save(place.root)


def scenes_saved(place: Place) -> None:
    """The user has said yes to the scenes: Creative and Export open."""
    if place.root:
        _change(place, scenes_saved_at=now())


def set_language(place: Place, language: Language) -> dict:
    """What the user answered when the analysis asked which one it is."""
    if place.root is None:
        raise RequestError(409, "invalid", SINGLE)
    _change(place, language=language, language_sure=True)
    return detail(place)


def script(place: Place) -> dict:
    """The reel's script and where it is from: the one to edit."""
    source = script_source(place)
    f = {
        "given": place.analysis.parent / "script.md",
        "generated": place.analysis / "script.generated.md",
    }.get(source)
    return {"text": f.read_text() if f else "", "source": source}


def save_script(place: Place, text: str) -> dict:
    """The user's script, or the generated one confirmed: from now on it is the reel's own."""
    if place.root is None:
        raise RequestError(409, "invalid", SINGLE)
    # ponytail: roughly what the pipeline takes for spoken (script.parse): not comments, headings
    # and [directions]
    if not re.search(
        r"[^\W_]", re.sub(r"<!--.*?-->|^\s*#{1,6}\s.*?$|\[[^\]]*\]", " ", text, flags=re.S | re.M)
    ):
        raise RequestError(400, "bad_script", name="the script")
    tmp = place.root / "script.tmp"
    tmp.write_text(text)
    put(tmp, place.root / "script.md")
    _change(place, script="script.md")
    return script(place)


# ---------- a new reel ----------


def _video(path: str) -> str:
    """A recording's path as it may go on a command line.

    It is absolute, of a regular file with a video's extension.
    """
    p = Path(path.strip())
    if path.strip().startswith("~/"):
        p = p.expanduser()
    try:
        there = p.is_absolute() and p.is_file()
    except PermissionError:
        raise RequestError(403, "not_readable", name=p.name) from None
    if not there:
        raise RequestError(400, "no_file", path=p)
    if p.suffix.lower() not in VIDEO_EXTS:
        raise RequestError(400, "not_video", name=p.name)
    return str(p)


def _reel_new(*args: str) -> dict:
    """The answer of `reel new`: one JSON object."""
    r = subprocess.run(
        [*jobs.PIPELINE, "new", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )
    try:
        if r.returncode == 0:
            return json.loads(r.stdout)
    except ValueError:
        pass
    raise RequestError(500, "invalid", jobs.said(r.stderr)["error"])


def _plain(name: str) -> str:
    """A file's name as the page sends it, without its folders.

    And with nothing that a disk or a command line minds.
    """
    last = (
        unicodedata.normalize("NFKD", re.split(r"[/\\]", name)[-1])
        .encode("ascii", "ignore")
        .decode()
    )
    stem, _, ext = re.sub(r"[^A-Za-z0-9._-]+", "-", last).strip(".-").rpartition(".")
    return f"{stem[:80].strip('.-') or 'video'}.{ext.lower()}"


def upload(called: str, size: int, chunks: Iterable[bytes]) -> dict:
    """Put a recording into input/, in a folder of its own that is named after it.

    Returns what `reel new --check` says of it. One that is no good, or did not arrive whole,
    leaves nothing behind.
    """
    name = _plain(called)
    if Path(name).suffix not in VIDEO_EXTS:
        raise RequestError(400, "not_video", name=called or "That")
    top = input_dir()
    top.mkdir(parents=True, exist_ok=True)
    # when the app ends in the middle, nobody clears up: what stays then has no name yet, and goes
    # the next time, before the room is measured
    with system.making(top) as d:
        free, part = shutil.disk_usage(top).free, Path(d) / name
        if size > free - ROOM:
            raise RequestError(
                400, "no_room", free=f"{free / 1e9:.1f} GB", needed=f"{(size + ROOM) / 1e9:.1f} GB"
            )
        with part.open("wb") as f:
            for chunk in chunks:
                f.write(chunk)
        if part.stat().st_size != size or not size:
            raise RequestError(400, "invalid", "The video did not arrive whole. Try again.")
        for n in count(1):
            folder = top / (Path(name).stem + (f"-{n}" if n > 1 else ""))
            try:
                folder.mkdir()
                break
            except FileExistsError:  # there is one of that name: this may be another
                continue
        good = False
        try:
            put(part, folder / name)
            told = _reel_new("--video", str(folder / name), "--check")
            good = told["ok"]
            return told
        finally:
            if not good:
                shutil.rmtree(folder, ignore_errors=True)


class _Script(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    text: str


class New(BaseModel):
    """What makes a new reel: a recording that is on this computer, and maybe its script."""

    model_config = ConfigDict(extra="forbid")
    video: str
    name: str | None = Field(None, max_length=80)
    script: _Script | None = None
    language: Language = "en"


def decoded(text: bytes) -> str:
    """A text file's words, as the page reads one (decode in start.ts)."""
    try:
        return text.decode("utf-8-sig")
    except UnicodeDecodeError:
        return text.decode("cp1252", "replace")


def create(new: New) -> dict:
    """Makes the reel's folder and starts nothing.

    Its name and its script's name are the user's words: they are put into project.json and the
    messages here, never on the command line.
    """
    args = ["--video", _video(new.video), "--language", new.language]
    with tempfile.TemporaryDirectory() as d:
        if new.script:
            ext = Path(new.script.name).suffix.lower()
            if ext not in SCRIPT_EXTS:
                raise RequestError(400, "script_type", name=new.script.name)
            f = Path(d) / f"script{ext}"
            f.write_text(new.script.text)
            args += ["--script", str(f)]
        made = _reel_new(*args)
        home = Path(new.video).parent
        if (
            new.script
            and made.get("ok", True)
            and home.parent == input_dir()
            and not (to := home / _plain(new.script.name)).exists()
        ):
            shutil.copyfile(f, to)  # beside its recording
    if problems := made.get("problems"):
        code, text = problems[0]["code"], problems[0]["text"]
        # it knows the temporary file's name only
        if new.script and code in ("bad_script", "script_type"):
            text = TEXT[code].format(name=new.script.name)
        raise RequestError(400, code, text)
    if name := " ".join((new.name or "").split()):
        _change(existing(made["slug"]), name=name)
    return card(existing(made["slug"]))
