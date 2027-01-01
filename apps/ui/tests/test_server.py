"""Checks of the page's server: byte ranges, who may ask, the page's files, round trips of the cut,
the colour and the sound on scratch analysis and edit folders, each answer against its example
(test_fixtures.py); and the page's ports of ffmpeg's compressor and gate against ffmpeg, and of the
captions against the pipeline's (need node).
"""

import errno
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
import wave
from array import array
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import pytest
from reel_ir import (
    SKIN_BLUR,
    CaptionWord,
    Color,
    Crop,
    Cut,
    CutScene,
    Faces,
    Overlays,
    PlannedShot,
    Scene,
    Scenes,
    SceneTake,
    Shots,
    Sound,
    Source,
    color_tables,
    house_look,
    skin_tables,
    sound_filters,
)
from reel_ui import server
from reel_ui.base import TEXT, Place, RequestError
from reel_ui.projects import single
from reel_ui.server import byte_range, make_server
from test_fixtures import fixture, same_shape

HERE = Path(__file__).parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="there is no node on this computer")
EXACT = Path(__file__).parents[1] / "web" / "src" / "exact"  # the page's ports


def test_byte_range() -> None:
    assert byte_range("bytes=0-99", 1000) == (0, 99) and byte_range("bytes=900-", 1000) == (
        900,
        999,
    )
    assert byte_range("bytes=-100", 1000) == (900, 999) and byte_range("bytes=0-5000", 1000) == (
        0,
        999,
    )
    assert byte_range(None, 1000) is None and byte_range("items=0-1", 1000) is None
    first, last = byte_range("bytes=2000-", 1000)
    assert first > last  # unsatisfiable: the server answers 416


def scratch(d: str) -> tuple[Path, Path]:
    """An analysis (scenes.json of one scene, its 'video' 1 KiB of bytes) and the edit's folder, in
    `d`.
    """
    analysis, edit = Path(d) / "analysis", Path(d) / "edit"
    analysis.mkdir()
    video = Path(d) / "rec.mov"
    video.write_bytes(bytes(range(256)) * 4)
    src = Source(
        path=str(video),
        size_bytes=1024,
        mtime=0,
        duration_s=10,
        fps=25,
        frame_count=250,
        width=1080,
        height=1920,
        video_codec="h264",
    )
    t = SceneTake(
        take="T01",
        start=1,
        end=6,
        text="hi",
        coverage=1,
        fidelity=1,
        score=1,
        rank=1,
        pace=4,
        speed=1.0,
        clips=[(1, 6)],
        shots=[
            PlannedShot(
                start=1, end=6, cut="start", level="close", crop=Crop(zoom=1, x=0.5, y=0.5)
            )
        ],
    )
    sc = Scenes(
        generated_at="2026-01-01T00:00:00+00:00",
        analysis="analysis.json",
        source=src,
        output=(720, 1280),
        eye_target=(0.5, 0.5),
        pace_target=4.0,
        max_speed=1.2,
        sound=Sound(low_gain=2.5),
        scenes=[
            Scene(
                id="G01",
                paragraphs=["P1"],
                sentences=["P1.S1"],
                script_text="hi",
                auto="T01",
                takes=[t],
                excluded=[],
            )
        ],
    )
    (analysis / "scenes.json").write_text(sc.model_dump_json())
    return analysis, edit


@contextmanager
def running(place: Place | None):
    """A server on a free port, as call(path, method, body, **headers) -> (status, answer)."""
    httpd = make_server(place, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(
        path: str, method: str = "GET", body: object = None, **headers: str
    ) -> tuple[int, bytes]:
        data = body if body is None or isinstance(body, bytes) else json.dumps(body).encode()
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url + path, data=data, headers=headers, method=method)
            ) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def close() -> None:
        httpd.shutdown()
        httpd.server_close()

    call.port, call.close = httpd.server_address[1], close
    try:
        yield call
    finally:
        close()


def refused(answer: tuple[int, bytes], status: int, code: str) -> str:
    """The error's sentence, once it is what every error has to be."""
    e = json.loads(answer[1])
    assert (
        answer[0] == status
        and e["code"] == code
        and e["error"]
        and e.keys() <= {"error", "code", "entries"}
    ), answer
    return e["error"]


def like(name: str, answer: tuple[int, bytes]) -> dict:
    """The answer's JSON, once it has its example's shape."""
    assert answer[0] in (200, 201, 202), answer
    real = json.loads(answer[1])
    same_shape(real, fixture(name), name)
    return real


def test_who_may_ask() -> None:
    with tempfile.TemporaryDirectory() as d, running(single(*scratch(d))) as call:
        for path in ("/", "/api/color/default", "/api/projects/edit/video"):
            # a page reaching us through another name
            refused(call(path, Host="evil.example"), 403, "invalid")
        before = sorted(Path(d).rglob("*"))
        for method, path in (
            ("PUT", "cut"),
            ("PUT", "color"),
            ("PUT", "sound"),
            ("POST", "exports/reel-4k.mp4/reveal"),
            ("DELETE", "exports/reel-4k.mp4"),
            ("PUT", "creative"),
            ("PUT", "cover"),
            ("POST", "cover/reveal"),
            ("PUT", "shots"),
            ("PUT", "links"),
            ("POST", "links/show"),
            ("POST", "cover/auto"),
        ):
            for origin in ("http://evil.example", "null", "http://127.0.0.1:1", ""):
                refused(
                    call(f"/api/projects/edit/{path}", method, {"exposure": 1}, Origin=origin),
                    403,
                    "invalid",
                )
            refused(
                call(f"/api/projects/edit/{path}", method, {"exposure": 1}, Host="evil.example"),
                403,
                "invalid",
            )
        for path in ("page", "claude/look", "claude/wait", "claude/wish", "claude/ideas"):
            refused(call(f"/api/{path}", "POST", {}, Origin="http://evil.example"), 403, "invalid")
        assert sorted(Path(d).rglob("*")) == before
        for slug in ("..", "../edit", "%2e%2e", "edit%2f..", "Edit", "other", ""):
            for rest in ("scenes", "cut", "video", "creative", "exports/x.mp4", "media/sfx/x.wav"):
                refused(call(f"/api/projects/{slug}/{rest}"), 404, "invalid")
        assert "1.0 MB" in refused(
            call("/api/projects/edit/color", "PUT", b" " * 1_000_001), 413, "too_large"
        )
        refused(call("/api/projects/edit/color", "PUT", b"not json"), 400, "invalid")
        refused(call("/api/projects/edit/color", "PUT", b"[" * 100_000), 400, "invalid")
        refused(call("/api/nothing"), 404, "invalid")
        refused(call("/api/projects/edit/video", "PUT"), 404, "invalid")
        refused(call("/", "PATCH"), 501, "invalid")
        for method, path in (
            ("GET", "projects/edit/creative/x"),
            ("PUT", "projects/edit/exports"),
            ("DELETE", "library"),
            ("POST", "library/logos/a.svg"),
            ("GET", "library/logos"),
            ("POST", "projects/edit/exports/reel.mp4"),
        ):
            refused(call(f"/api/{path}", method), 404, "invalid")


def test_burst() -> None:
    """A page's requests arrive together: those the server has not come to yet wait, and none is
    let go of.
    """
    httpd = make_server(None, port=0)
    at, socks = httpd.server_address, []
    try:
        for _ in range(48):  # all before the first is taken
            socks.append(socket.create_connection(at, timeout=5))
            socks[-1].sendall(
                f"GET /api/sound/schema HTTP/1.0\r\nHost: 127.0.0.1:{at[1]}\r\n\r\n".encode()
            )
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        assert all(s.recv(100).startswith(b"HTTP/1.0 200") for s in socks)
        httpd.shutdown()
    finally:
        [s.close() for s in socks]
        httpd.server_close()


@mock.patch.object(server.tell, "projects_dir", lambda: HERE)
def test_open_already() -> None:
    """A second start shows the app that is open; another program at the port is said."""
    httpd, seen, was = make_server(None, port=0), [], server.webbrowser.open
    port, thread = httpd.server_address[1], threading.Thread(target=httpd.serve_forever)
    thread.start()
    server.webbrowser.open = seen.append
    # a company's: it does not know this computer's pages
    proxy, os.environ["http_proxy"] = os.environ.get("http_proxy"), "http://127.0.0.1:9"
    # the tests before this one asked without it, and Python keeps what it asked with
    urllib.request.install_opener(None)
    try:
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.dict(os.environ, REEL_DESK=f"{d}/desk", REEL_DATA=""),
        ):
            server.serve(None, port)
            assert Path(f"{d}/desk/port").read_text() == str(port), (
                "Claude finds it again, also when another one was open meanwhile"
            )
        assert seen == [f"http://127.0.0.1:{port}/"]
    finally:
        os.environ.pop("http_proxy") if proxy is None else os.environ.update(http_proxy=proxy)
        httpd.shutdown()
        thread.join()
        httpd.server_close()
        server.webbrowser.open = was
    # it hangs up, it is no web server, or it is an editor of before, which does not say whose
    # reels it has
    for says in (b"", b"SSH-2.0-OpenSSH_9.9\r\n", b'HTTP/1.0 200 OK\r\n\r\n{"projects": []}'):
        with socket.create_server(("127.0.0.1", 0)) as other:
            other.settimeout(5)
            port = other.getsockname()[1]

            def answer() -> None:
                with other.accept()[0] as c:
                    c.recv(1000)
                    c.sendall(says)

            threading.Thread(target=answer).start()
            try:
                server.serve(None, port, False)
                raise AssertionError("it started on a port that is taken")
            except OSError as e:
                assert str(port) in str(e) and "--port" in str(e), e

    # on Windows, where another program has the port for itself alone
    def alone(*_: object) -> None:
        raise PermissionError(
            errno.EACCES,
            "An attempt was made to access a socket in a way forbidden by its access permissions",
        )

    was, server.make_server = server.make_server, alone
    try:
        server.serve(None, port, False)
        raise AssertionError("it started on a port that is taken")
    except OSError as e:
        assert str(port) in str(e) and "--port" in str(e), e
    finally:
        server.make_server = was


def test_whose_reels() -> None:
    """The editor that is open is the one to show only when it has the same reels, in whatever way
    their folder is written.
    """
    with tempfile.TemporaryDirectory() as d:
        for place, its, same in (
            (None, HERE, True),
            (None, HERE / ".." / HERE.name, True),
            (None, HERE.parent, False),
            (None, HERE / "gone", False),
            # that one shows one edit alone
            (single(*scratch(d)), HERE, False),
        ):
            httpd = make_server(place, port=0)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:  # the second start asks from this thread, and the editor answers from others
                with mock.patch.object(
                    server.tell,
                    "projects_dir",
                    lambda: HERE if threading.current_thread() is threading.main_thread() else its,
                ):
                    assert (
                        server.tell.is_open(f"http://127.0.0.1:{httpd.server_address[1]}/") is same
                    ), (place, its)
            finally:
                httpd.shutdown()
                httpd.server_close()


def test_dropped() -> None:
    """The page drops a request, as the player does on every seek: nothing for the log.

    Windows has an error of its own for it.
    """

    def gone(*_: object) -> None:
        raise ConnectionAbortedError(
            10053, "An established connection was aborted by the software in your host machine"
        )

    def refuse(*_: object) -> None:
        raise RequestError(404, "invalid", "There is nothing at this address.")

    h, said = object.__new__(server.Handler), []
    h.path, h.command, h.json = "/", "GET", gone
    server.log.addFilter(lambda r: said.append(r.getMessage()))
    for h._answer in (gone, refuse):
        h._handle()
    server.log.filters.clear()
    assert not said, said


def test_kept_out() -> None:
    """This computer does not let us into the user's folder, or its disk is full: the start says
    so, before the page opens, and later the page, in words with a way out.
    """
    with (
        tempfile.TemporaryDirectory() as d,
        mock.patch.dict(os.environ, REEL_PROJECTS_DIR=d, REEL_INPUT_DIR=f"{d}/input"),
    ):
        lock = Path(d) / ".lock"
        lock.touch()
        lock.chmod(0o400)
        opened = AssertionError("it opened, but there is no place for the user's video")
        try:
            # the first is what Windows says for the videos
            for number, words in (
                (errno.ENOENT, TEXT["not_readable"].format(name=d)),
                (errno.ENOSPC, TEXT["disk_full"]),
            ):
                no = OSError(number, os.strerror(number), str(Path(d) / ".making-x"))
                with (
                    mock.patch.object(server.system, "making", side_effect=no),
                    mock.patch.object(server.webbrowser, "open", side_effect=opened),
                ):
                    try:
                        server.serve(None, 0)
                    except OSError as e:
                        assert str(e) == words, e
            with running(None) as call:
                assert refused(call("/api/models", "POST", {}), 403, "not_readable") == TEXT[
                    "not_readable"
                ].format(name=d)
        finally:
            lock.chmod(0o600)  # Windows deletes no file that we may not write


def test_full_disk() -> None:
    """Whatever the system calls it: what the page sends could not be saved, and there is something
    to do. Not when the text only speaks of it.
    """
    h, said = object.__new__(server.Handler), []
    h.path = "/"
    h.command = "PUT"
    h.json = lambda answer, status, **_: said.append((status, answer["code"], answer["error"]))
    windows = [
        OSError(0, "voll", "x", n)
        if hasattr(OSError, "winerror")
        else OSError(f"[WinError {n}] voll: 'x'")
        for n in (39, 112)
    ]
    for e in (
        OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), "x"),
        *windows,
        ValueError("No space left on device"),
    ):
        h._answer = mock.Mock(side_effect=e)
        h._handle()
    assert said == [(507, "disk_full", TEXT["disk_full"])] * 3 + [
        (400, "invalid", "No space left on device")
    ], said


def test_page() -> None:
    was = server.DIST
    try:
        with tempfile.TemporaryDirectory() as d, running(single(*scratch(d))) as call:
            server.DIST = Path(d) / "dist"
            for path in ("/", "/p/edit/scenes"):
                assert call(path) == (503, TEXT["no_page"].encode())
            (server.DIST / "assets").mkdir(parents=True)
            (server.DIST / "index.html").write_text("the page")
            (server.DIST / "assets" / "a-1.js").write_text("js")
            (Path(d) / "secret").write_text("no")
            # a file may have this name here; on Windows it is a file of another computer, which is
            # not to be asked for
            if os.sep == "/":
                (server.DIST / "\\\\other\\x").write_text("no")
            for path in (
                "/",
                "/p/edit/scenes",
                "/new",
                "/..%2fsecret",
                "/../secret",
                "/assets",
                "/%5c%5cother%5cx",
            ):
                assert call(path) == (200, b"the page"), path
            assert call("/assets/a-1.js") == (200, b"js")
            for path in ("/assets/no.js", "/assets/../../secret", "/assets/%2e%2e/%2e%2e/secret"):
                refused(call(path), 404, "invalid")
    finally:
        server.DIST = was


def test_edit() -> None:
    with tempfile.TemporaryDirectory() as d:
        analysis, edit = scratch(d)
        with running(single(analysis, edit)) as call:
            check_edit(call, "/api/projects/edit", analysis, edit)


def check_edit(call, reel: str, analysis: Path, edit: Path) -> None:
    """The scenes, the cut, the colour, the sound and the video of a reel, on the folders that
    scratch makes.
    """
    t = Scenes.model_validate_json((analysis / "scenes.json").read_text()).scenes[0].takes[0]
    color = edit / "color.json"

    def put(what: str, body: dict) -> tuple[int, bytes]:
        return call(f"{reel}/{what}", "PUT", body)

    assert call(f"{reel}/video", Range="bytes=10-19") == (206, bytes(range(10, 20)))
    assert (
        call(f"{reel}/video", Range="bytes=5000-")[0] == 416
        and len(call(f"{reel}/video")[1]) == 1024
    )
    assert call(f"{reel}/cut")[0] == 404  # nothing picked yet
    code, err = put("cut", {"picks": {"G01": "T01"}, "speeds": {"G01": 1.21}})
    assert code == 400 and b"outside 1-1.2" in err and not (edit / "cut.json").exists()
    like("cut", put("cut", {"picks": {"G01": "T01"}, "speeds": {"G01": 1.2}}))
    c = Cut.model_validate_json((edit / "cut.json").read_text()).scenes[0]
    assert (c.take, c.speed, c.speed_by, c.shots) == ("T01", 1.2, "user", t.shots), c
    assert Cut.model_validate_json(call(f"{reel}/cut")[1]).scenes[0] == c
    # the same cut again is not written:
    old = (edit / "cut.json").read_text().replace('"saved_at": "20', '"saved_at": "19')
    (edit / "cut.json").write_text(old)  # what was checked on it still holds
    assert json.loads(put("cut", {"picks": {"G01": "T01"}, "speeds": {"G01": 1.2}})[1])[
        "saved_at"
    ].startswith("19")
    assert (edit / "cut.json").read_text() == old
    assert (
        put("cut", {"picks": {"G01": "T01"}})[0] == 200
        and '"saved_at": "20' in (edit / "cut.json").read_text()
    )
    # your own shots: in the takes the page plays, not in the cut it saves, which leaves them alone
    scenes, own = (analysis / "scenes.json").read_bytes(), edit / "shots.json"
    # none: as the analysis wrote it
    assert call(f"{reel}/scenes") == (200, scenes) and like("scenes", (200, scenes))
    mine = t.shots[0].model_copy(update=dict(start=2, end=3, crop=Crop(zoom=2, x=0.5, y=0.5)))
    own.write_text(Shots(shots=[mine]).model_dump_json())
    kept = own.read_bytes()
    shown = Scenes.model_validate_json(call(f"{reel}/scenes")[1]).scenes[0].takes[0].shots
    assert [(s.start, s.end, s.crop.zoom) for s in shown] == [(1, 2, 1), (2, 3, 2), (3, 6, 1)], (
        shown
    )
    assert put("cut", {"picks": {"G01": "T01"}, "speeds": {"G01": 1.2}})[0] == 200
    assert Cut.model_validate_json((edit / "cut.json").read_text()).scenes[0].shots == t.shots
    assert (own.read_bytes(), (analysis / "scenes.json").read_bytes()) == (kept, scenes)
    # a mistake in it: said, by its place
    own.write_text(Shots(shots=[mine]).model_dump_json().replace('"end":3', '"end":1'))
    assert "shots.0" in refused(call(f"{reel}/scenes"), 500, "invalid")
    own.unlink()
    # the page's own: what is said in the time that they add comes from the transcript, and nothing
    # that cannot play is saved
    assert like("shots", call(f"{reel}/shots")) == Shots().model_dump() and not own.exists()
    heard = analysis / "transcript.json"
    heard.write_text(
        json.dumps(
            {
                "data": {
                    "words": [
                        {"i": i, "text": t, "start": a, "end": a + 0.4, "conf": 1}
                        for i, (t, a) in enumerate((("hi", 1), ("so", 6.2), ("far", 7)))
                    ]
                }
            }
        )
    )
    longer = {
        "edges": [
            {"start": 1, "end": 6.8, "words": [{"text": "a lie", "start": 6.3, "end": 6.5}]}
        ],
        "cuts": [{"start": 2, "end": 3}],
    }
    saved = like("shots", put("shots", longer))
    assert [w["text"] for w in saved["edges"][0]["words"]] == ["hi", "so"] and json.loads(
        call(f"{reel}/shots")[1]
    ) == saved
    shown = Scenes.model_validate_json(call(f"{reel}/scenes")[1]).scenes[0].takes[0]
    assert ([(s.start, s.end) for s in shown.shots], [w.text for w in shown.words]) == (
        [(1, 2), (3, 6.8)],
        ["so"],
    ), shown
    kept = own.read_bytes()
    refused(put("shots", {"cuts": [{"start": 0, "end": 9}]}), 400, "nothing_left")
    for bad in ({"cuts": [{"start": 3, "end": 2}]}, {"smoothness": {"zooms": 9}}, {"more": 1}):
        refused(put("shots", bad), 400, "invalid")
    assert own.read_bytes() == kept
    own.unlink()
    heard.unlink()
    for at in ("", "?at=", "?at=x"):
        refused(call(f"{reel}/frame{at}"), 400, "invalid")
    refused(call(f"{reel}/frame?at=2"), 404, "invalid")  # these bytes are no video
    # nothing saved yet: the house look
    assert like("color", call(f"{reel}/color")) == house_look().model_dump()
    assert like("color-default", call("/api/color/default")) == house_look().model_dump()
    code, err = put("color", {"saturation": 2.5})
    assert code == 400 and b"saturation" in err and not color.exists()
    like("color", put("color", {"exposure": 0.25, "saturation": 1.1, "smoothing": 0.3}))
    c = Color(exposure=0.25, saturation=1.1, smoothing=0.3)
    assert Color.model_validate_json(color.read_text()) == c
    assert json.loads(call(f"{reel}/color")[1])["exposure"] == 0.25
    (curves, matrix), (removal, mask) = color_tables(c), skin_tables(c)
    assert like(
        "color-tables", call("/api/color/tables?exposure=0.25&saturation=1.1&smoothing=0.3")
    ) == {"curves": curves, "matrix": matrix, "removal": removal, "mask": mask, "blur": SKIN_BLUR}
    refused(call("/api/color/tables?brightness=1"), 400, "invalid")
    refused(call("/api/color/tables?smoothing=2"), 400, "invalid")
    schema = like("color-schema", call("/api/color/schema"))["properties"]
    assert schema["saturation"]["maximum"] == 2 and schema["smoothing"]["maximum"] == 1
    # nothing saved: the proposal
    assert like("sound", call(f"{reel}/sound")) == Sound(low_gain=2.5).model_dump()
    code, err = put("sound", {"ratio": 30})
    assert code == 400 and b"ratio" in err and not (edit / "sound.json").exists()
    like("sound", put("sound", {"by": "user", "ratio": 2, "threshold": -40}))
    assert Sound.model_validate_json((edit / "sound.json").read_text()) == Sound(
        by="user", ratio=2, threshold=-40
    )
    # the analysis is only read
    assert sorted(p.name for p in analysis.iterdir()) == ["scenes.json"]
    assert (
        like("sound-schema", call("/api/sound/schema"))["properties"]["threshold"]["unit"]
        == "dBFS"
    )
    refused(call(f"{reel}/sound-level"), 404, "not_analysed")  # no voice.wav: no analysis yet
    rnd = random.Random(1)
    # 3 s of noise at about -30 dBFS: quieter than a reel
    with wave.open(str(analysis / "voice.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(array("h", (int(rnd.gauss(0, 1000)) for _ in range(144000))).tobytes())
    # no EQ, no compression: as loud with the sound on as off
    g = like("sound-level", call(f"{reel}/sound-level"))
    assert abs(g["on"] - g["off"]) < 0.1 and g["off"] > 0, g
    g = json.loads(call(f"{reel}/sound-level?low_gain=6&high_gain=6&mid_gain=6")[1])
    assert g["on"] < g["off"] - 3, g  # a louder EQ: less gain to the same loudness
    refused(call(f"{reel}/sound-level?ratio=30"), 400, "invalid")
    # a virus scanner can take ffmpeg away while the page is open
    path, os.environ["PATH"] = os.environ["PATH"], ""
    refused(call(f"{reel}/sound-level"), 503, "no_ffmpeg")
    os.environ["PATH"] = path


def test_frame() -> None:
    with tempfile.TemporaryDirectory() as d, running(single(*scratch(d))) as call:
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=s=540x960:d=2",
                f"{d}/rec.mov",
            ],
            check=True,
        )
        code, pic = call("/api/projects/edit/frame?at=1.04")
        assert (
            code == 200
            and pic[:3] == b"\xff\xd8\xff"
            and [f.name for f in Path(d, "frames").iterdir()] == ["1.0.jpg"]
        )
        assert call("/api/projects/edit/frame?at=1.0") == (200, pic)
        refused(call("/api/projects/edit/frame?at=99"), 404, "invalid")


@needs_node
def test_compressor() -> None:
    """The page's AudioWorklet port of ffmpeg's acompressor, run in node, against ffmpeg on the
    same samples.
    """
    port = (EXACT / "acompressor.js").read_text()
    levels = [-60, -45, -30, -20, -10, -35, -50, -25, -15, -40]  # dBFS, 0.25 s each
    x = array(
        "f",
        (
            10 ** (levels[i // 12000] / 20) * math.sin(2 * math.pi * 220 * i / 48000)
            for i in range(120000)
        ),
    )
    run = """const sampleRate = 48000; let P;
class AudioWorkletProcessor { constructor() { this.port = {}; } }
const registerProcessor = (name, c) => { P = c; };
%s
const x = new Float32Array(require("fs").readFileSync(0).buffer.slice(0)), p = new P(), y = new Float32Array(x.length);
p.set({threshold: -30, ratio: 4, attack: 5, release: 100});
for (let i = 0; i < x.length; i += 128) {  // the browser's blocks of 128, the same samples left and right
  const l = x.subarray(i, i + 128), o = new Float32Array(l.length);
  p.process([[l, l]], [[o]]);
  y.set(o, i);
}
process.stdout.write(Buffer.from(y.buffer));""".replace("%s", port)  # noqa: E501
    mine = array(
        "f",
        subprocess.run(
            [NODE, "-e", run], input=x.tobytes(), capture_output=True, check=True
        ).stdout,
    )
    ffmpeg = array(
        "f",
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "f32le",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-i",
                "-",
                "-af",
                "acompressor=threshold=0.0316228:ratio=4:attack=5:release=100",
                "-f",
                "f32le",
                "-",
            ],
            input=x.tobytes(),
            capture_output=True,
            check=True,
        ).stdout,
    )
    assert (
        len(mine) == len(ffmpeg) == len(x) and max(abs(a - b) for a, b in zip(mine, ffmpeg)) < 1e-5
    )
    # -10 dBFS (0.32) squeezed: the compressor did work
    assert max(abs(v) for v in mine[50000:60000]) < 0.2


@needs_node
def test_gate() -> None:
    """The page's AudioWorklet port of ffmpeg's agate, run in node, against the agate of
    reel_ir.sound_filters (its slope and timing, reel_ir.GATE) in ffmpeg, on the same samples.
    """
    port = (EXACT / "agate.js").read_text()
    gate = re.search(r"agate=[^,]+", sound_filters(Sound(gate_threshold=-40, gate_range=-18)))[0]
    # dBFS, 0.25 s each: over, around and under the threshold
    levels = [-60, -45, -30, -42, -38, -50, -20, -70, -35, -44]
    x = array(
        "f",
        (
            10 ** (levels[i // 12000] / 20) * math.sin(2 * math.pi * 220 * i / 48000)
            for i in range(120000)
        ),
    )
    run = """const sampleRate = 48000; let P;
class AudioWorkletProcessor { constructor() { this.port = {}; } }
const registerProcessor = (name, c) => { P = c; };
%s
const x = new Float32Array(require("fs").readFileSync(0).buffer.slice(0)), p = new P(), y = new Float32Array(x.length);
p.set({threshold: -40, range: -18});
for (let i = 0; i < x.length; i += 128) {  // the browser's blocks of 128, the same samples left and right
  const l = x.subarray(i, i + 128), o = new Float32Array(l.length);
  p.process([[l, l]], [[o]]);
  y.set(o, i);
}
process.stdout.write(Buffer.from(y.buffer));""".replace("%s", port)  # noqa: E501
    mine = array(
        "f",
        subprocess.run(
            [NODE, "-e", run], input=x.tobytes(), capture_output=True, check=True
        ).stdout,
    )
    ffmpeg = array(
        "f",
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "f32le",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-i",
                "-",
                "-af",
                gate,
                "-f",
                "f32le",
                "-",
            ],
            input=x.tobytes(),
            capture_output=True,
            check=True,
        ).stdout,
    )
    assert (
        len(mine) == len(ffmpeg) == len(x) and max(abs(a - b) for a, b in zip(mine, ffmpeg)) < 1e-5
    )
    # -70 dBFS down by the range: the gate did work
    assert max(abs(v) for v in mine[90000:96000]) < 10 ** ((-70 - 17) / 20)


@needs_node
def test_captions() -> None:
    """The page's port of the captions (render.placed, captions.pages and Painter's numbers), run
    in node, against the pipeline's, on a cut with a clause, a sentence, a word too long to share a
    page, a pause, a word in a pause the cut shortened, one past the cut, one outside it, a second
    scene at another speed, and two scenes of one take without a pause between them.
    """
    from reel_pipeline import captions, render

    def scene(
        sid: str,
        speed: float,
        spans: list[tuple[float, float]],
        words: list[tuple[str, float, float]],
    ) -> CutScene:
        return CutScene(
            scene=sid,
            take="T01",
            start=spans[0][0],
            end=spans[-1][1],
            by="auto",
            speed=speed,
            shots=[
                PlannedShot(
                    start=a, end=b, cut="start", level="close", crop=Crop(zoom=1, x=0.5, y=0.5)
                )
                for a, b in spans
            ],
            words=[CaptionWord(text=t, start=a, end=b) for t, a, b in words],
        )

    src = Source(
        path="rec.mov",
        size_bytes=1,
        mtime=0,
        duration_s=20,
        fps=25,
        frame_count=500,
        width=1080,
        height=1920,
        video_codec="h264",
    )
    # clips on the frame grid
    cut = Cut(
        source=src,
        output=(720, 1280),
        analysed_at="",
        saved_at="",
        scenes=[
            scene(
                "G01",
                1.0,
                [(1.0, 3.0), (3.4, 5.0)],
                [
                    ("Hello", 1.05, 1.3),
                    ("there,", 1.3, 1.6),
                    ("my", 1.62, 1.8),
                    ("friend.", 1.8, 2.2),
                    ("This", 2.3, 2.45),
                    ("is", 2.45, 2.55),
                    ("extraordinarily", 2.55, 2.95),
                    ("long", 3.2, 3.35),
                    ("pause", 3.45, 3.8),
                    ("after", 4.4, 4.6),
                    ("here", 4.6, 5.1),
                    ("gone", 6.0, 6.2),
                ],
            ),
            # "Next" would join "after here" but for the change of scene
            scene(
                "G02",
                1.2,
                [(10.0, 10.96), (11.2, 12.16)],
                [
                    ("Next", 10.02, 10.3),
                    ("scene", 10.3, 10.6),
                    ("goes", 10.6, 10.9),
                    ("faster", 11.22, 11.6),
                    ("now!", 11.6, 12.3),
                ],
            ),
            scene("G03", 1.0, [(14.0, 15.0)], [("Without", 14.1, 14.5), ("any", 14.6, 15.04)]),
            scene("G04", 1.0, [(15.0, 16.0)], [("pause", 15.1, 15.5), ("here.", 15.5, 15.9)]),
        ],
    )
    want = render.timeline(cut).pages
    clips = [
        {
            "scene": s.scene,
            "start": a,
            "end": b,
            "speed": s.speed,
            "words": [w.model_dump() for w in s.words],
        }
        for s in cut.scenes
        for a, b in render.runs(s.shots)
    ]
    run = f"""import({json.dumps((EXACT / "captions.ts").as_uri())}).then(({{captionPages, CAPTION}}) => process.stdout.write(
JSON.stringify([captionPages(JSON.parse(require("fs").readFileSync(0, "utf8"))), CAPTION])));"""  # noqa: E501
    got, c = json.loads(
        subprocess.run(
            [NODE, "-e", run], input=json.dumps(clips), capture_output=True, text=True, check=True
        ).stdout
    )
    assert len(want) >= 10 and [p["text"] for p in got] == [p.text for p in want], (got, want)
    assert all(
        abs(p["start"] - q.start) < 2e-3 and abs(p["end"] - q.end) < 2e-3
        for p, q in zip(got, want)
    ), (got, want)
    painter = captions.Painter
    mine = [
        c[k]
        for k in (
            "words",
            "chars",
            "gap",
            "page",
            "lead",
            "bridge",
            "tail",
            "min",
            "cap",
            "baseline",
            "outline",
            "capEm",
            "grow",
            "wide",
            "anim",
            "slide",
        )
    ]
    theirs = [
        captions.MAX_WORDS,
        captions.MAX_CHARS,
        captions.GAP_S,
        captions.MAX_PAGE_S,
        captions.LEAD_S,
        captions.BRIDGE_S,
        captions.TAIL_S,
        captions.MIN_PAGE_S,
        painter.CAP,
        painter.BASELINE,
        painter.OUTLINE,
        captions.CAP_EM,
        captions.GROW,
        captions.WIDE,
        captions.ANIM_S,
        captions.SLIDE,
    ]
    assert all(math.isclose(a, b) for a, b in zip(mine, theirs)), (mine, theirs)


@needs_node
def test_overlays() -> None:
    """The page's port of where the overlays are and how far they push the picture
    (overlays.Drawer's pose and _make_room), run in node, against the pipeline's: each entrance,
    over a head that moves under a zoom, along a path, and two top-half memes, the second of which
    takes over from the first.
    """
    from reel_pipeline import overlays, render

    src = Source(
        path="rec.mov",
        size_bytes=1,
        mtime=0,
        duration_s=20,
        fps=25,
        frame_count=500,
        width=1080,
        height=1920,
        video_codec="h264",
    )
    cut = Cut(
        source=src,
        output=(720, 1280),
        analysed_at="",
        saved_at="",
        scenes=[
            CutScene(
                scene="G01",
                take="T01",
                start=10,
                end=14,
                by="auto",
                speed=1,
                words=[],
                shots=[
                    PlannedShot(
                        start=10,
                        end=12,
                        cut="start",
                        level="close",
                        crop=Crop(zoom=1, x=0.5, y=0.5),
                        crop_end=Crop(zoom=1.4, x=0.5, y=0.5),
                    ),
                    PlannedShot(
                        start=12,
                        end=14,
                        cut="beat",
                        level="tight",
                        crop=Crop(zoom=1.6, x=0.5, y=0.5),
                    ),
                ],
            )
        ],
    )
    icon = dict(type="icon", asset="red.svg", width=0.3, dur=1.5)
    meme = dict(type="meme", asset="red.png", dur=1)
    entries = [
        icon | dict(at=10, side="left"),
        icon | dict(at=10.2, position="tracking", enter="fade-in", exit_dur=0.3),
        icon | dict(at=11.4, side="top", offset=[0.1, 0.1]),
        icon | dict(at=10, side="bottom", path=[[10, 0.2, 0.2], [11, 0.8, 0.4]]),
        meme | dict(at=12, layout="top-half"),
        meme | dict(at=13, layout="top-half", exit_dur=0.2),
        meme | dict(at=10.5, layout="centred", side="right"),
        meme | dict(at=11, layout="full-screen", enter="fade-in"),
    ]
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "red.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><rect width="40" '
            'height="20" fill="red"/></svg>'
        )
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=red:s=40x30",
                "-frames:v",
                "1",
                f"{d}/red.png",
            ],
            check=True,
        )
        draw = overlays.Drawer(
            render.timeline(cut),
            Overlays.model_validate({"overlays": entries}),
            Faces(faces=[(9 + k / 5, 0.35 + 0.01 * k, 0.5, 0.2, 0.2) for k in range(31)]),
            Path(d),
        )
    want = []
    for i, p in enumerate(draw.shown):
        for t in (p.start, p.start + 0.12, (p.start + p.end) / 2, p.end - 0.04):
            (x, y, _, a), (w, h), moved = draw.pose(p, t), draw._rest(p, t)[2:4], 0.0
            if getattr(p.o, "layout", "") == "top-half":
                u, e = draw._motion(p, t)
                moved = (1 - (1 - u) ** 3) * e
            want.append(
                [i, t, x, y, w, h, a, moved and moved * draw._room(p, t), moved * overlays.SEAM]
            )
    shown = [
        {
            "entry": p.o.model_dump(mode="json"),
            "at": {"key": "", "start": p.start, "end": p.end, "track": draw.track(p)},
        }
        for p in draw.shown
    ]
    run = f"""import({json.dumps((EXACT / "overlays.ts").as_uri())}).then(({{poseAt}}) => {{ const [all, at] = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(at.map(([i, t]) => {{ const p = poseAt(all[i], all, t); return p && [p.x, p.y, p.w, p.h, p.opacity, p.down, p.up]; }}))); }});"""  # noqa: E501
    got = json.loads(
        subprocess.run(
            [NODE, "-e", run],
            input=json.dumps([shown, [w[:2] for w in want]]),
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    assert len(got) == 4 * len(entries) and any(w[7] for w in want), want
    for g, (i, t, *w) in zip(got, want):
        assert g and max(abs(a - b) for a, b in zip(g, w)) < 2e-3, (entries[i], t, g, w)
