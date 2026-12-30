"""The page's server: every reel of projects/, from its recording to its exports.

    reel-ui                                                  → http://127.0.0.1:8765/, for the reels of projects/
    reel-ui --analysis output/analysis --edit output/edit    → for one edit ("single mode"): its scenes and its 4K export

The page is what `pnpm build` makes of apps/ui/web (dist/). All else is JSON under /api/ (ROUTES; the formats are in
roadmap/dev/00-contracts.md, C10). A reel's analysis is only read: scenes.json, and voice.wav for the sound's level. The takes
go out with your own shots (the edit's shots.json) in them, as the reel shows them (reel_ir.with_own_shots). Of the edit the
server saves the picks to cut.json (with the picked takes' shots, checked by reel_ir.select), what the user cut, put back and framed
to shots.json, the colour correction and skin smoothing to color.json and the sound to sound.json. What they write to Claude, in the
conversation that opened the page, comes here as changes for the page to make (claude.py). The page previews them with the tables the renderer uses
(/api/color/tables, from reel_ir.color_tables and reel_ir.skin_tables), and the sound with the renderer's filters at the
reel's loudness: …/sound-level measures it on the speech the analysis fitted the sound on (voice.wav), through
reel_ir.sound_filters. It draws the captions from each take's words (scenes.json) in the render's font (/api/caption-font).
The recording is served with byte ranges, so the player can seek. Listens on 127.0.0.1 only.
"""

from __future__ import annotations

import errno
import json
import logging
import re
import signal
import subprocess
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from typing import get_args
from urllib.parse import parse_qsl, unquote

from pydantic import BaseModel, ConfigDict

from reel_ir import (ROOT, SKIN_BLUR, CaptionWord, Color, Cut, Language, Scenes, Shots, Sound, color_tables, house_look, input_dir, projects_dir, save,
                     select, skin_tables, sound_filters, system, understands, with_own_shots)

from . import claude, jobs, projects, review, tell
from .jobs import TEXT, Fail, Place

log = logging.getLogger(__name__)

DIST = Path(__file__).with_name("dist")  # the built page
TYPES = {".css": "text/css", ".html": "text/html", ".js": "text/javascript", ".png": "image/png", ".svg": "image/svg+xml"}  # its files. Windows'
# own list, which `mimetypes` reads, can call a script text, and then no browser runs it
CHUNK = 1 << 20
BODY = 1_000_000  # the largest JSON body, in bytes
# ponytail: the captions' font is the pipeline's (reel_pipeline/assets, captions.FONT), found without importing the
# pipeline, which the server doesn't depend on; without it the page draws the captions in a bold system font
_pipeline = find_spec("reel_pipeline")
FONT = Path(_pipeline.origin).with_name("assets") / "Geist-ExtraBold.ttf" if _pipeline and _pipeline.origin else None


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    picks: dict[str, str]  # scene id -> take id
    speeds: dict[str, float] = {}  # scene id -> speed, where the user set one
    draft: bool = False  # kept as the user goes, before they say that the scenes are good


class ScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class LanguageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Language


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """First and last byte of a single `Range: bytes=a-b` request; None means the whole file."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not m or not (m[1] or m[2]):
        return None
    if not m[1]:  # suffix: the last n bytes
        return max(0, size - int(m[2])), size - 1
    return int(m[1]), min(int(m[2]), size - 1) if m[2] else size - 1


def level(wav: Path, af: str) -> float:
    """Integrated loudness (LUFS, EBU R128) of the mono `wav` through the ffmpeg filters `af`, on both
    channels as in the reel."""
    r = subprocess.run(["ffmpeg", "-nostats", "-i", str(wav), "-af", f"pan=stereo|c0=c0|c1=c0,{af},ebur128=framelog=quiet",
                        "-f", "null", "-"], capture_output=True, text=True)
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    if r.returncode or not found:
        raise ValueError(f"ffmpeg could not measure {wav.name}: {r.stderr.strip()[-300:]}")
    return float(found[-1])


def kept_out(e: OSError) -> Fail:
    """This computer does not let us into a folder: in words for the user. The system's own are for the log."""
    at = Path(e.filename).parent if e.filename else projects_dir()  # none: it was the lock, on Windows
    return Fail(403, "not_readable", name=at.parent if at.name.startswith(".making-") else at)  # system.making's is hidden, and gone by now


class Handler(BaseHTTPRequestHandler):
    single: Place | None  # single mode's reel; None: the reels of projects_dir()
    hosts: frozenset[str]
    # of the request:
    route: str
    query: dict[str, str]
    place: Place | None = None  # the reel it is about
    unread = 0  # bytes of its body

    def log_message(self, fmt: str, *args: object) -> None:
        log.debug(fmt, *args)

    # ---------- a request in, an answer out ----------

    def _handle(self) -> None:
        self.route, _, query = self.path.partition("?")
        self.query = dict(parse_qsl(query))
        try:
            self._answer()
        except Fail as e:
            self._refuse(e)
        except ConnectionError:
            pass  # the page dropped the request (the player does on every seek)
        except PermissionError as e:
            log.error("%s %s: %s", self.command, self.route, e)
            self._refuse(kept_out(e))
        except Exception as e:  # a broken file of the edit, a full disk...: said, and the server goes on
            # what a save is told of its content is the sender's mistake (pydantic's ValidationError is a ValueError)
            mine = self.command == "GET" or not isinstance(e, ValueError)
            if mine:
                log.error("%s %s: %s", self.command, self.route, e, exc_info=not isinstance(e, (ValueError, OSError)))
            gone, full = isinstance(e, FileNotFoundError) and jobs.tools_gone(), isinstance(e, OSError) and jobs.FULL.search(str(e))
            self._refuse(Fail(503, "no_ffmpeg") if gone else Fail(507, "disk_full") if full else
                         Fail(500 if mine else 400, "invalid", str(e) or type(e).__name__))

    do_GET = do_POST = do_PUT = do_DELETE = _handle

    def _answer(self) -> None:
        if self.headers.get("Host") not in self.hosts:  # a page that reaches us through another name (DNS rebinding)
            raise Fail(403, "invalid", "This address is not reel-ui's.")
        if self.command != "GET":
            length = self.headers.get("Content-Length") or "0"
            if not re.fullmatch(r"\d{1,15}", length):
                raise Fail(400, "invalid", "The request has no valid length.")
            self.unread = int(length)
            origin = self.headers.get("Origin")  # a page of another site may send here too: not it
            if origin is not None and origin.partition("://")[2] not in self.hosts:
                raise Fail(403, "invalid", "Only reel-ui's own page may do that.")
        elif not self.route.startswith("/api/") and self.route != "/api":
            return self._page()
        for method, pattern, do in ROUTES:
            if method in (self.command, "*") and (m := re.fullmatch(pattern, self.route)):
                found = m.groupdict()
                if "slug" in found:
                    self.place = self._place(found.pop("slug"))
                return do(self, **found)
        raise Fail(404, "invalid", "There is nothing at this address.")

    def _place(self, slug: str) -> Place:
        if self.single and slug == self.single.slug:
            return self.single
        if not self.single and (place := projects.place(slug)):
            return place
        raise Fail(404, "invalid", "There is no such reel.")

    def _refuse(self, e: Fail) -> None:
        try:
            while self.unread > 0 and (chunk := self.rfile.read(min(CHUNK, self.unread))):
                self.unread -= len(chunk)  # closed with the body unread, the connection would lose the answer
            self.json({"error": e.error, "code": e.code, **e.more}, e.status)
        except ConnectionError:
            pass

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """What http.server itself refuses (a method we do not have, a malformed line), as JSON too."""
        self.json({"error": message or "Bad request.", "code": "invalid"}, code)

    def body(self, limit: int = BODY) -> bytes:
        if self.unread > limit:
            raise Fail(413, "too_large", name="What was sent", size=f"{self.unread / 1e6:.1f} MB", most=f"{limit / 1e6:.0f} MB")
        n, self.unread = self.unread, 0
        return self.rfile.read(n)

    def model[M: BaseModel](self, kind: type[M]) -> M:
        """The body, checked."""
        return kind.model_validate_json(self.body())

    def send(self, status: int, body: bytes, ctype: str, **headers: str) -> None:
        """`headers` by their names, _ for -."""
        self.send_response(status)
        for k, v in ({"Content-Type": ctype, "Content-Length": str(len(body)), "Cache-Control": "no-store"}
                     | {k.replace("_", "-"): v for k, v in headers.items()}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json(self, answer: object, status: int = 200, **headers: str) -> None:
        self.send(status, answer if isinstance(answer, bytes) else answer.model_dump_json().encode()
                  if isinstance(answer, BaseModel) else json.dumps(answer).encode(), "application/json", **headers)

    def file(self, path: Path, ctype: str, **headers: str) -> None:
        """A file with byte ranges, so that a player can seek in it."""
        with path.open("rb") as f:  # before anything is sent
            size = path.stat().st_size
            rng = byte_range(self.headers.get("Range"), size)
            bad = rng is not None and rng[0] > rng[1]
            first, last = rng or (0, size - 1)
            self.send_response(416 if bad else 206 if rng else 200)
            if rng:
                self.send_header("Content-Range", f"bytes */{size}" if bad else f"bytes {first}-{last}/{size}")
            if bad:
                return self.end_headers()
            for k, v in {"Content-Type": ctype, "Accept-Ranges": "bytes", "Content-Length": str(last - first + 1)}.items():
                self.send_header(k, v)
            for k, v in headers.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            f.seek(first)
            left = last - first + 1
            while left > 0 and (chunk := f.read(min(CHUNK, left))):
                self.wfile.write(chunk)
                left -= len(chunk)

    # ---------- the page ----------

    def _page(self) -> None:
        """A file of dist/; any other path is one of the page's own screens: index.html."""
        path = unquote(self.route).lstrip("/")
        # no \\: on Windows \\host\x is a file of another computer, and any web site could have us ask for it, with the user's sign-in
        if "\\" not in path and (f := (DIST / path).resolve()).is_relative_to(DIST.resolve()) and f.is_file():
            kept = {"Cache_Control": "max-age=31536000, immutable"} if self.route.startswith("/assets/") else {}  # named by content
            return self.send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"), **kept)
        if self.route.startswith("/assets/"):
            raise Fail(404, "invalid", "There is nothing at this address.")
        if not (DIST / "index.html").is_file():
            return self.send(503, TEXT["no_page"].encode(), "text/plain; charset=utf-8")
        # in no frame of another site, which could lead a click to our buttons
        self.send(200, (DIST / "index.html").read_bytes(), "text/html; charset=utf-8", X_Frame_Options="DENY")

    # ---------- the reels ----------

    def get_projects(self) -> None:
        whose = {} if self.single else {"Reels_Folder": tell.reels()}  # for tell.is_open, not for the page
        self.json({"projects": [projects.card(self.single)] if self.single else projects.cards(),
                   "output": (ROOT / "output/edit/cut.json").exists(), "running": jobs.running(),
                   "languages": {x: understands(x) for x in get_args(Language)}}, **whose)

    def _many(self) -> None:
        if self.single:
            raise Fail(409, "invalid", projects.SINGLE)

    def post_project(self) -> None:
        self._many()
        self.json(projects.create(self.model(projects.New)), 201)

    def post_upload(self) -> None:
        self._many()

        def chunks():
            while self.unread > 0 and (chunk := self.rfile.read(min(CHUNK, self.unread))):
                self.unread -= len(chunk)
                yield chunk
        self.json(projects.upload(self.query.get("name", ""), self.unread, chunks()), 201)

    def get_project(self) -> None:
        self.json(projects.detail(self.place))

    def get_thumb(self) -> None:
        f = self.place.root and self.place.root / "thumb.jpg"
        if not (f and f.is_file()):
            raise Fail(404, "invalid", "There is no picture of this reel.")
        self.send(200, f.read_bytes(), "image/jpeg")

    def get_script(self) -> None:
        self.json(projects.script(self.place))

    def put_script(self) -> None:
        self.json(projects.save_script(self.place, self.model(ScriptRequest).text))

    def put_language(self) -> None:
        self.json(projects.set_language(self.place, self.model(LanguageRequest).language))

    # ---------- the scenes: what the analysis offers, and the edit ----------

    def _scenes(self) -> Scenes:
        f = self.place.analysis / "scenes.json"
        if not f.exists():
            raise Fail(409, "not_analysed")
        return Scenes.model_validate_json(f.read_text())

    def get_scenes(self) -> None:
        sc = self._scenes()
        if (self.place.edit / "shots.json").exists():
            return self.json(with_own_shots(sc, self.place.edit))
        self.json((self.place.analysis / "scenes.json").read_bytes())

    def get_cut(self) -> None:
        f = self.place.edit / "cut.json"
        if not f.exists():
            raise Fail(404, "not_analysed")
        self.json(f.read_bytes())

    def put_cut(self) -> None:
        req = self.model(SaveRequest)
        cut, f = select(self._scenes(), req.picks, req.speeds), self.place.edit / "cut.json"
        try:
            was = Cut.model_validate_json(f.read_text())
        except (FileNotFoundError, ValueError):  # none yet, or one of another version
            was = None
        if was and was.model_copy(update={"saved_at": cut.saved_at}) == cut:
            cut = was  # the same cut stays as it was saved: what was checked on it still holds
        else:
            save(f, cut)
            log.info("cut saved: %s", ", ".join(f"{c.scene}={c.take}@{c.speed}x" for c in cut.scenes))
        if not req.draft:
            projects.scenes_saved(self.place)
        self.json(cut)

    def get_shots(self) -> None:
        self.json(self._saved("shots.json", Shots) or Shots())

    def put_shots(self) -> None:
        """What the user cut, put back and framed. What is said in the time that it adds is filled in here, from the transcript."""
        new, sc, f = self.model(Shots), self._scenes(), self.place.analysis / "transcript.json"
        said = json.loads(f.read_text())["data"]["words"] if f.exists() else []
        for p in new.edges:
            p.words = [CaptionWord(text=w["text"], start=w["start"], end=w["end"]) for w in said if p.start <= (w["start"] + w["end"]) / 2 < p.end]
        plans = [sc] + ([Cut.model_validate_json(c.read_text())] if (c := self.place.edit / "cut.json").exists() else [])
        with tempfile.TemporaryDirectory() as d:  # a mistake is found before it is saved
            save(Path(d) / "shots.json", new)
            for plan in plans:
                try:
                    plan = with_own_shots(plan, Path(d))
                except ValueError as e:
                    raise Fail(400, "nothing_left" if "leave nothing" in str(e) else "invalid", None if "leave nothing" in str(e) else str(e)) from None
        self._put("shots.json", new)

    def get_frame(self) -> None:  # ?at=12.4: a small picture of the recording at that second
        try:
            at = float(self.query.get("at", ""))
        except ValueError:
            raise Fail(400, "invalid", "at is a second of the recording.") from None
        self.send(200, projects.frame(self.place, at).read_bytes(), "image/jpeg", Cache_Control="max-age=86400")

    def _saved[M: BaseModel](self, name: str, kind: type[M]) -> M | None:
        f = self.place.edit / name
        try:
            return kind.model_validate_json(f.read_text()) if f.exists() else None
        except ValueError as e:
            raise ValueError(f"{f}: {e}") from None

    def get_color(self) -> None:  # as saved; none yet: the house look
        self.json(self._saved("color.json", Color) or house_look())

    def put_color(self) -> None:
        self._put("color.json", self.model(Color))

    def get_sound(self) -> None:  # as saved; none yet: the analysis's proposal (scenes.json)
        self.json(self._saved("sound.json", Sound) or self._scenes().sound)

    def put_sound(self) -> None:
        self._put("sound.json", self.model(Sound))

    def _put(self, name: str, what: Color | Sound | Shots) -> None:
        save(self.place.edit / name, what)
        log.info("%s saved: %s", self.place.edit / name, what.model_dump())
        self.json(what)

    def get_sound_level(self) -> None:  # ?highpass=91&...: the gains (dB) that bring the preview to its loudness
        wav = self.place.analysis / "voice.wav"
        if not wav.exists():
            raise Fail(404, "not_analysed")
        try:
            s = Sound.model_validate(self.query)
            on, off = level(wav, sound_filters(s)), level(wav, "anull")
        except ValueError as e:
            raise Fail(400, "invalid", str(e)) from None
        # with the settings, and without them (the recording as it is, as loud)
        self.json({"on": round(s.loudness - on, 2), "off": round(s.loudness - off, 2)})

    def get_video(self) -> None:
        f = projects.recording(self.place)
        # ponytail: .mov from OBS is MP4-compatible; labelled video/mp4 so Chrome and Firefox play it too
        ext = f.suffix.lower()
        self.file(f, "video/mp4" if ext in (".mov", ".m4v", ".mp4") else f"video/{ext[1:]}")

    # ---------- its jobs ----------

    def get_jobs(self) -> None:
        self.json({"jobs": {k: jobs.read(jobs.models_place() if k == "models" else self.place, k) for k in jobs.OPTIONS},
                   "running": jobs.running(), "claude": claude.heard(), "news": claude.news(self.place)})

    def _options(self) -> dict:
        options = json.loads(self.body() or b"{}")
        if not isinstance(options, dict):
            raise ValueError("The options are an object.")
        return options

    def post_job(self, kind: str) -> None:
        options = self._options()
        self._job(kind)
        jobs.command(kind, self.place, options)  # what is not in the lists, before what the reel still waits for
        projects.ready_for(self.place, kind)
        self.json(jobs.start(self.place, kind, options), 202)

    def delete_job(self, kind: str) -> None:
        self._job(kind)
        self.json(jobs.stop(self.place, kind))

    def _job(self, kind: str) -> None:
        if kind not in jobs.OPTIONS or kind == "models":  # its own address: it is about no reel
            raise Fail(400, "invalid", f"There is no job {kind!r} of a reel.")
        if self.place.root is None and kind != "export":
            raise Fail(409, "invalid", projects.SINGLE)

    def get_models(self) -> None:
        self.json(jobs.read(jobs.models_place(), "models"))

    def post_models(self) -> None:
        self.json(jobs.start(jobs.models_place(), "models", self._options()), 202)

    def delete_models(self) -> None:
        self.json(jobs.stop(jobs.models_place(), "models"))

    # ---------- the same for every reel ----------

    def get_color_default(self) -> None:  # the house look (packages/defaults/color.json)
        self.json(house_look())

    def get_color_schema(self) -> None:  # each control's range, neutral value and meaning
        self.json(Color.model_json_schema())

    def get_sound_schema(self) -> None:  # each setting's range, unit and meaning
        self.json(Sound.model_json_schema())

    def get_color_tables(self) -> None:  # ?exposure=0.1&...: what that look does to each 8-bit level, and to the skin
        try:
            c = Color.model_validate(self.query)
            (curves, matrix), (removal, mask) = color_tables(c), skin_tables(c)
        except ValueError as e:
            raise Fail(400, "invalid", str(e)) from None
        self.json({"curves": curves, "matrix": matrix, "removal": removal, "mask": mask, "blur": SKIN_BLUR})

    def get_caption_font(self) -> None:  # the font the render draws the captions in
        if not (FONT and FONT.exists()):
            raise Fail(404, "invalid", "The captions' font is the pipeline's, which is not installed here.")
        self.send(200, FONT.read_bytes(), "font/ttf")

    def review(self) -> None:
        if not review.handle(self):
            raise Fail(404, "invalid", "There is nothing at this address.")


_P = "/api/projects/(?P<slug>[^/]+)"
ROUTES = [  # method, path, what answers it; a slug is looked up first (Handler.place)
    ("GET", "/api/projects", Handler.get_projects),
    ("POST", "/api/projects", Handler.post_project),
    ("GET", _P, Handler.get_project),
    ("GET", f"{_P}/thumb.jpg", Handler.get_thumb),
    ("POST", "/api/uploads", Handler.post_upload),
    ("GET", f"{_P}/script", Handler.get_script),
    ("PUT", f"{_P}/script", Handler.put_script),
    ("PUT", f"{_P}/language", Handler.put_language),
    ("GET", f"{_P}/scenes", Handler.get_scenes),
    ("GET", f"{_P}/cut", Handler.get_cut),
    ("PUT", f"{_P}/cut", Handler.put_cut),
    ("GET", f"{_P}/shots", Handler.get_shots),
    ("PUT", f"{_P}/shots", Handler.put_shots),
    ("GET", f"{_P}/frame", Handler.get_frame),
    ("GET", f"{_P}/links", claude.get_links),
    ("PUT", f"{_P}/links", claude.put_links),
    ("POST", f"{_P}/links/show", claude.show_links),
    ("POST", "/api/page", claude.page),
    ("POST", "/api/claude/(?P<word>look|wait|wish|ideas)", claude.tell),
    ("GET", f"{_P}/color", Handler.get_color),
    ("PUT", f"{_P}/color", Handler.put_color),
    ("GET", f"{_P}/sound", Handler.get_sound),
    ("PUT", f"{_P}/sound", Handler.put_sound),
    ("GET", f"{_P}/sound-level", Handler.get_sound_level),
    ("GET", f"{_P}/video", Handler.get_video),
    ("GET", f"{_P}/jobs", Handler.get_jobs),
    ("POST", f"{_P}/jobs/(?P<kind>[^/]+)", Handler.post_job),
    ("DELETE", f"{_P}/jobs/(?P<kind>[^/]+)", Handler.delete_job),
    ("GET", "/api/models", Handler.get_models),
    ("POST", "/api/models", Handler.post_models),
    ("DELETE", "/api/models", Handler.delete_models),
    ("GET", "/api/color/default", Handler.get_color_default),
    ("GET", "/api/color/schema", Handler.get_color_schema),
    ("GET", "/api/color/tables", Handler.get_color_tables),
    ("GET", "/api/sound/schema", Handler.get_sound_schema),
    ("GET", "/api/caption-font", Handler.get_caption_font),
    ("*", f"{_P}/(?:creative|media|exports|cover)(?:/.*)?", Handler.review),
    ("*", "/api/library(?:/.*)?", Handler.review),
]


class Server(ThreadingHTTPServer):
    request_queue_size = 64  # the standard 5 lets go of some of a page's requests that arrive together
    allow_reuse_address = not system.WINDOWS  # where it lets a second editor listen at the port of the first


def make_server(place: Place | None, port: int = 8765) -> ThreadingHTTPServer:
    """The server on 127.0.0.1 (port 0: any free port), for one edit (projects.single) or, with None, every reel of
    projects_dir(), where nothing has to exist yet."""
    handler = type("PageHandler", (Handler,), {"single": place})
    httpd = Server(("127.0.0.1", port), handler)
    port = httpd.server_address[1]
    handler.hosts = frozenset({f"127.0.0.1:{port}", f"localhost:{port}"})
    return httpd


def serve(place: Place | None, port: int = 8765, open_browser: bool = True) -> None:
    url = f"http://127.0.0.1:{port}/"
    try:
        httpd = make_server(place, port)
    except OSError as e:
        if e.errno not in (errno.EADDRINUSE, errno.EACCES):  # EACCES: on Windows, when the other one has it for itself alone, or Windows does
            raise
        if place or not tell.is_open(url):
            raise OSError(f"another program is using port {port}: choose another one, as in --port {port + 1}") from None
        tell.opened(port)  # another one can have been open meanwhile, at a port of its own
        log.info("it is open already, at %s", url)
        if open_browser:
            webbrowser.open(url)
        return
    if not place:
        try:  # now, not when their video has gone up: Windows' protection against ransomware keeps programs that it does not know out of the videos
            for d in (projects_dir(), input_dir()):  # and what an upload left there that was cut off goes now
                d.mkdir(parents=True, exist_ok=True)
                with system.making(d):
                    pass
        except OSError as e:
            log.error("%s", e)
            raise OSError(TEXT["disk_full"] if jobs.FULL.search(str(e)) else kept_out(e).error) from None
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    if not place:
        claude.open_desk(httpd.server_address[1], open_browser)
    log.info("%s, at %s (Ctrl+C to stop)", f"editing {place.edit}" if place else "your reels", url)
    if open_browser:
        webbrowser.open(url)

    def stop(*_: object) -> None:  # SIGTERM: the same clean end as Ctrl+C
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for s in (signal.SIGINT, signal.SIGTERM):  # a second one does not cut the end short
            signal.signal(s, signal.SIG_IGN)
        httpd.server_close()
        jobs.close()
