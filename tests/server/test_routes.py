"""Checks of the page's server: byte ranges, who may ask, the page's files, round trips of the cut,
the colour and the sound on scratch analysis and edit folders, each answer against its example
(test_fixtures.py).
"""

import errno
import json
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
from made_up import recording, shot
from test_fixtures import fixture, same_shape

from server import routes
from server.errors import TEXT, RequestError
from server.projects import single
from server.reel_folder import Place
from server.routes import byte_range, make_server
from shared import (
    ROOT,
    SKIN_BLUR,
    Color,
    Crop,
    Cut,
    Scene,
    Scenes,
    SceneTake,
    Shots,
    Sound,
    color_tables,
    house_look,
    skin_tables,
)

HERE = Path(__file__).parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="there is no node on this computer")
EXACT = Path(__file__).parents[2] / "ui/src/preview"  # the page's ports


def test_sentences() -> None:
    """What the server says of an error is what docs/ux.md lists."""
    listed = dict(re.findall(r"^\| `(\w+)` \| (.+) \|$", (ROOT / "docs/ux.md").read_text(), re.M))
    assert {code: listed.get(code) for code in TEXT} == TEXT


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
        shots=[shot(1, 6)],
    )
    sc = Scenes(
        generated_at="2026-01-01T00:00:00+00:00",
        analysis="analysis.json",
        source=recording(10, path=str(video)),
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


@mock.patch.object(routes.tell, "projects_dir", lambda: HERE)
def test_open_already() -> None:
    """A second start shows the app that is open; another program at the port is said."""
    httpd, seen, was = make_server(None, port=0), [], routes.webbrowser.open
    port, thread = httpd.server_address[1], threading.Thread(target=httpd.serve_forever)
    thread.start()
    routes.webbrowser.open = seen.append
    # a company's: it does not know this computer's pages
    proxy, os.environ["http_proxy"] = os.environ.get("http_proxy"), "http://127.0.0.1:9"
    # the tests before this one asked without it, and Python keeps what it asked with
    urllib.request.install_opener(None)
    try:
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.dict(os.environ, REEL_DESK=f"{d}/desk", REEL_DATA=""),
        ):
            routes.serve(None, port)
            assert Path(f"{d}/desk/port").read_text() == str(port), (
                "Claude finds it again, also when another one was open meanwhile"
            )
        assert seen == [f"http://127.0.0.1:{port}/"]
    finally:
        os.environ.pop("http_proxy") if proxy is None else os.environ.update(http_proxy=proxy)
        httpd.shutdown()
        thread.join()
        httpd.server_close()
        routes.webbrowser.open = was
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
            with pytest.raises(OSError, match=f"{port}.*--port"):
                routes.serve(None, port, False)

    # on Windows, where another program has the port for itself alone
    alone = PermissionError(
        errno.EACCES,
        "An attempt was made to access a socket in a way forbidden by its access permissions",
    )
    with (
        mock.patch.object(routes, "make_server", side_effect=alone),
        pytest.raises(OSError, match=f"{port}.*--port"),
    ):
        routes.serve(None, port, False)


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
                    routes.tell,
                    "projects_dir",
                    lambda: HERE if threading.current_thread() is threading.main_thread() else its,
                ):
                    assert (
                        routes.tell.is_open(f"http://127.0.0.1:{httpd.server_address[1]}/") is same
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

    h, said = object.__new__(routes.Handler), []
    h.path, h.command, h.json = "/", "GET", gone
    routes.log.addFilter(lambda r: said.append(r.getMessage()))
    for h._answer in (gone, refuse):
        h._handle()
    routes.log.filters.clear()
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
                    mock.patch.object(routes.os_differences, "making", side_effect=no),
                    mock.patch.object(routes.webbrowser, "open", side_effect=opened),
                    pytest.raises(OSError) as e,
                ):
                    routes.serve(None, 0)
                assert str(e.value) == words
            with running(None) as call:
                assert refused(call("/api/models", "POST", {}), 403, "not_readable") == TEXT[
                    "not_readable"
                ].format(name=d)
        finally:
            lock.chmod(0o600)  # Windows deletes no file that we may not write


def test_full_disk() -> None:
    """Whatever the system calls it: what the page sends could not be saved, and there is something
    to do. Not when the text only speaks of it, or a program failed for another reason.
    """
    h, said = object.__new__(routes.Handler), []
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
        subprocess.CalledProcessError(228, ["ffmpeg"]),
        ValueError("No space left on device"),
        subprocess.CalledProcessError(1, ["ffmpeg"]),
    ):
        h._answer = mock.Mock(side_effect=e)
        h._handle()
    assert said == [(507, "disk_full", TEXT["disk_full"])] * 4 + [
        (400, "invalid", "No space left on device"),
        (500, "cut_off", TEXT["cut_off"]),
    ], said


def test_page() -> None:
    was = routes.DIST
    try:
        with tempfile.TemporaryDirectory() as d, running(single(*scratch(d))) as call:
            routes.DIST = Path(d) / "dist"
            for path in ("/", "/p/edit/scenes"):
                assert call(path) == (503, TEXT["no_page"].encode())
            (routes.DIST / "assets").mkdir(parents=True)
            (routes.DIST / "index.html").write_text("the page")
            (routes.DIST / "assets" / "a-1.js").write_text("js")
            (Path(d) / "secret").write_text("no")
            # a file may have this name here; on Windows it is a file of another computer, which is
            # not to be asked for
            if os.sep == "/":
                (routes.DIST / "\\\\other\\x").write_text("no")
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
        routes.DIST = was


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
                    "model": "",
                    "chunks": [],
                    "words": [
                        {"i": i, "text": t, "start": a, "end": a + 0.4, "conf": 1}
                        for i, (t, a) in enumerate((("hi", 1), ("so", 6.2), ("far", 7)))
                    ],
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
    nothing = {"cuts": [{"start": 0, "end": 9}]}
    refused(put("shots", nothing), 400, "nothing_left")
    # another take that could play does not help: the cut has this one
    two = Scenes.model_validate_json(scenes)
    later = {
        "start": 21,
        "end": 26,
        "shots": [t.shots[0].model_copy(update={"start": 21, "end": 26})],
    }
    two.scenes[0].takes.append(t.model_copy(update={"take": "T02"} | later))
    (analysis / "scenes.json").write_text(two.model_dump_json())
    refused(put("shots", nothing), 400, "nothing_left")
    (analysis / "scenes.json").write_bytes(scenes)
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
    with mock.patch("server.edit.LEVEL_S", 0.001):  # no program starts so fast
        refused(call(f"{reel}/sound-level"), 504, "too_slow")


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
