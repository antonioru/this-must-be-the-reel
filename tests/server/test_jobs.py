"""Checks of the background jobs, with a stand-in for the engine: their command lines, progress,
ends, one at a time (also between two servers), stopping with all they started, and what is
refused.
"""

import atexit
import errno
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import pytest
from test_routes import like, refused, running, scratch

from server import jobs
from server.errors import TEXT, RequestError
from server.jobs import command, said
from server.projects import place, single
from shared import Project, Recording, os_differences

REAL = list(jobs.ENGINE)
# STAND says how it behaves; every run adds its command line to $STAND_DIR/runs
STAND_IN = """
import json, os, signal, subprocess, sys, time
say = lambda m, level="INFO": print(f"12:00:00 {level:<7} stand.in: {m}", file=sys.stderr, flush=True)
how, here = os.environ.get("STAND", "ok"), os.environ["STAND_DIR"]
with open(here + "/runs", "a") as f: f.write(json.dumps(sys.argv[1:]) + "\\n")
signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
if how == "silent": sys.exit(3)
say("step draw 1/3"); say("drawn 1 of 4 frames"); say("now 41 turns so far")
print("frame= 9 of 9 frames", flush=True)
if how == "fail": say("no such luck", "ERROR"); say("cleaning up"); sys.exit(1)
if how[:4] == "full": say("[Errno 28] No space left on device: 'x'", "ERROR"); sys.exit(how == "full")
if how in ("child", "stubborn", "crash"):
    if how == "stubborn": signal.signal(signal.SIGTERM, signal.SIG_IGN)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); open(here + "/child", "w").write(str(p.pid))
    if how == "crash": say("now 42 turns so far"); os._exit(9)
until = time.monotonic() + (60 if how in ("child", "stubborn", "long") else 0.6)
while time.monotonic() < until: time.sleep(0.05)
say("step sound 2/3"); say("done")
"""  # noqa: E501


def make(root: Path, slug: str, **kw) -> Path:
    """A project with the edit that the analysis starts, of a 'recording' of 4 bytes."""
    video = root.parent / f"{slug}.mov"
    video.write_bytes(b"1234")
    folder = root / slug
    (folder / "edit").mkdir(parents=True)
    (folder / "edit" / "cut.json").write_text("{}")
    Project(
        slug=slug,
        name=slug.replace("-", " ").capitalize(),
        made_at="2026-01-01T00:00:00+00:00",
        **kw,
        recording=Recording(
            path=str(video), size_bytes=4, mtime=0, duration_s=10, width=1080, height=1920, fps=25
        ),
    ).save(folder)
    return folder


@contextmanager
def stand_in():
    """An empty projects/ and input/ in a scratch folder, with the stand-in as the engine."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d).resolve()
        (d / "stand.py").write_text(STAND_IN)
        was = {
            k: os.environ.get(k)
            for k in ("REEL_PROJECTS_DIR", "REEL_INPUT_DIR", "REEL_DESK", "STAND", "STAND_DIR")
        }
        os.environ.update(
            REEL_PROJECTS_DIR=str(d / "projects"),
            REEL_INPUT_DIR=str(d / "input"),
            REEL_DESK=str(d / "desk"),
            STAND_DIR=str(d),
            STAND="ok",
        )
        jobs.ENGINE[:] = [sys.executable, str(d / "stand.py")]
        try:
            yield d
        finally:
            jobs.close()
            jobs.ENGINE[:] = REAL
            for k, v in was.items():
                os.environ.pop(k, None) if v is None else os.environ.update({k: v})


def test_ask(monkeypatch) -> None:
    """A question to the engine: its answer, its own words when it fails, and a limit."""
    say = """import json, sys, time
what = sys.argv[1]
if what == "wait": time.sleep(9)
if what == "fail": sys.exit("12:00:00 INFO    reel: at it\\n12:00:01 ERROR   reel: it broke")
if what == "answer": print(json.dumps([sys.stdin.read()]))
"""
    monkeypatch.setattr(jobs, "ENGINE", [sys.executable, "-c", say])
    assert json.loads(jobs.ask("answer", seconds=30, sent="é")) == ["é"]
    assert jobs.ask("answer", seconds=30) == '[""]\n'
    for what, error in (("fail", "it broke"), ("nothing", TEXT["cut_off"])):
        with pytest.raises(RequestError) as e:
            jobs.ask(what, seconds=30)
        assert (e.value.status, e.value.error) == (500, error)
    with pytest.raises(subprocess.TimeoutExpired):
        jobs.ask("wait", seconds=0.1)


def until(what, seconds: float = 8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := what():
            return got
        time.sleep(0.05)
    raise AssertionError("it never came")


def ended(call, path: str) -> dict:
    def look():
        j = json.loads(call(path)[1])
        j = j["jobs"][path_kind] if "jobs" in j else j
        return None if j["state"] == "running" else j

    path, path_kind = path.rsplit("/", 1) if "/jobs/" in path else (path, "")
    return until(look)


def runs(d: Path) -> list[list[str]]:
    return (
        [json.loads(x) for x in (d / "runs").read_text().splitlines()]
        if (d / "runs").exists()
        else []
    )


def gone(pid: int) -> bool:
    if sys.platform == "win32":  # there os.kill(pid, 0) is no question, but Ctrl+C
        return (
            str(pid)
            not in subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True
            ).stdout
        )
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def free() -> bool:
    if (fd := os_differences.take(Path(os.environ["REEL_PROJECTS_DIR"]) / ".lock")) is None:
        return False
    os.close(fd)
    return True


def test_engine_says_that_it_ended_well(tmp_path) -> None:
    """The real one's last line, which tells how a job ended that nobody saw."""
    for args, well in ((["new", "--check", "--video", "x.mov"], True), (["render"], False)):
        r = subprocess.run([*REAL, *args], capture_output=True, text=True, cwd=tmp_path)
        assert (not r.returncode, said(r.stderr)["done"]) == (well, well), r.stderr


def test_said() -> None:
    log = (
        "12:00:00 INFO    asr: step asr 4/7\n"
        "12:00:01 INFO    reel.x: transcribed 30 of 120 seconds\n"
        "120 of 120 seconds\n"
        "frame= 4 of 4 frames\r12:00:02 DEBUG   a: step nothing\n"
        "12:00:02 WARNING a: now  \n"
    )
    s = said(log)
    assert (s["step"], s["progress"], s["detail"]) == (
        {"name": "asr", "i": 4, "n": 7},
        0.25,
        " ",
    ), s
    # a count belongs to the step before it
    assert said(log + "12:00:03 INFO    a: step visual 5/7\n")["progress"] is None
    assert said("12:00:00 INFO    a: drawn 1 of 2 frames")["progress"] is None
    assert (
        said("12:00:00 INFO    a: step x 1/1\n12:00:00 INFO    a: drawn 0 of 0 frames")["progress"]
        is None
    )
    trace = (
        "12:00:00 INFO    a: step draw 1/3\nTraceback (most recent call last):\nValueError: no\n\n"
    )
    assert said(trace)["error"] == "ValueError: no"
    # OpenCV's, at the start of `visual`
    tools = (
        "[ WARN:1@4.995] global net_impl_backend.cpp:388 setPreferableTarget Targets are not "
        "supported\n"
        # ffmpeg's, when the job that reads from it is gone
        "[out#0/rawvideo @ 0x785] Error muxing a packet\n    Last message repeated 1 times\n"
    )
    for cut in (
        log,
        log + tools,
        trace + "12:00:01 INFO    a: drawn 1 of 3 frames\n\n",
        "",
        "\n",
        trace
        + "numpy._core._exceptions._ArrayMemoryError: Unable to allocate 23.7 MiB for an array\n",
        trace
        + (
            "cv2.error: OpenCV(5.1.0) alloc.cpp:73: error: (-4:Insufficient memory) Failed to "
            "allocate 24883200 bytes\n"
            "\n"
        ),
    ):
        # ended from outside: no word of what went wrong
        assert said(cut)["error"] == TEXT["cut_off"], cut
    status = trace + (
        "subprocess.CalledProcessError: Command '['ffmpeg', 'x.mp4']' returned non-zero exit "
        "status "
    )
    for full in (
        "12:00:02 ERROR   reel: [Errno 28] No space left on device: 'x'",
        "12:00:02 ERROR   reel: [WinError 112] voll: 'x'",
        trace + "OSError: [WinError 39] voll",
        "[out#0/mp4 @ 0x785] Error writing trailer: No space left on device\n"
        "12:00:02 ERROR   reel: [Errno 32] Broken pipe",
        status + "228.",
        status + "4294967268.",
    ):
        assert said(log + full)["error"] == TEXT["disk_full"], full
    assert said(trace + tools)["error"] == "ValueError: no"
    assert said("12:00:00 ERROR   reel: " + "x" * 400 + "\nmore")["error"] == "x" * 300
    end = "12:00:03 INFO    reel: done\n"
    for well in (log + end, log + end + tools):  # whatever a library writes at the very end
        assert said(well)["done"], well
    for cut in (log, end + log, log + "12:00:03 INFO    a: 2 of 3 done\n"):
        assert not said(cut)["done"], cut
    assert said("\n".join(map(str, range(100))))["log"].splitlines() == [
        str(i) for i in range(60, 100)
    ]


def test_commands() -> None:
    with stand_in() as d:
        root = make(d / "projects", "a-reel")
        p, run = place("a-reel"), [*jobs.ENGINE]
        of = ["--project", str(root)]
        for options, language in (({}, "en"), ({"language": "it"}, "it")):
            assert command("models", jobs.models_place(), options) == [
                *run,
                "download-models",
                "--language",
                language,
            ]
        assert command("analyze", p, {}) == [*run, "analyze", *of]
        assert command("creative", p, {}) == [*run, "creative", "run", *of, "--icons", "hand"]
        assert command("creative", p, {"icons": "8-bit"})[-2:] == ["--icons", "8-bit"]
        assert command("check", p, {}) == [*run, "creative", "check", *of]
        assert command("sfx", p, {}) == [*run, "sfx", *of] and command("render", p, {}) == [
            *run,
            "render",
            *of,
        ]
        for size in ("4k", "1080"):
            *cmd, out = command("export", p, {"size": size})
            assert cmd == [*run, "render", *of, f"--{size}", "--out"], cmd
            assert re.fullmatch(
                re.escape(str(root / f"exports/reel-{size}-")) + r"\d{8}-\d{6}\.mp4", out
            ), out
        one = single(*scratch(d))
        assert command("export", one, {}) == [
            *run,
            "render",
            "--4k",
            "--edit",
            str(d / "edit"),
            "--out",
            str(d / "reel-4k.mp4"),
        ]
        for kind, options in (
            ("rm", {}),
            ("creative", {"icons": "neon"}),
            ("creative", {"icons": "8-bit --x"}),
            ("creative", {"icons": ["hand"]}),
            ("creative", {"icons": True}),
            ("creative", {"model": "opus"}),
            ("export", {"size": "8k"}),
            ("render", {"size": "4k"}),
            ("analyze", {"--force": "asr"}),
        ):
            try:
                command(kind, p, options)
            except ValueError:
                continue
            raise AssertionError(f"accepted: {kind} {options}")
        for kind, options in (("analyze", {}), ("export", {"size": "1080"})):
            try:
                command(kind, one, options)
            except ValueError:
                continue
            raise AssertionError(f"accepted for one edit: {kind} {options}")


def test_each_kind() -> None:
    with stand_in() as d, running(None) as call:
        make(d / "projects", "a-reel", scenes_saved_at="2026-01-01T00:00:00+00:00")
        reel = "/api/projects/a-reel/jobs"
        first = like("jobs", call(reel))
        assert (
            first["running"] is None
            and {j["state"] for j in first["jobs"].values()} == {"idle"}
            and list(first["jobs"]) == list(jobs.KINDS)
        )
        for kind in jobs.KINDS:
            path = "/api/models" if kind == "models" else f"{reel}/{kind}"
            job = like("job-start", call(path, "POST", {}))
            assert (
                job["kind"] == kind
                and job["state"] == "running"
                and job["started"]
                and not job["ended"]
            ), job
            now = until(lambda: (j := like("jobs", call(reel)))["jobs"][kind]["detail"] and j)
            job = now["jobs"][kind]
            assert (job["state"], job["step"], job["progress"], job["detail"]) == (
                "running",
                {"name": "draw", "i": 1, "n": 3},
                0.25,
                "41 turns so far",
            ), job
            assert (
                now["running"]
                == {"project": "", "name": "", "kind": "models", "started": job["started"]}
                if kind == "models"
                else now["running"]
                == {"project": "a-reel", "name": "A reel", "kind": kind, "started": job["started"]}
            )
            job = ended(call, path)
            assert (job["state"], job["error"], job["progress"]) == ("done", None, None) and job[
                "ended"
            ], job
            assert (
                job["step"] == {"name": "sound", "i": 2, "n": 3}
                and "drawn 1 of 4" in job["log"]
                and free()
            ), job
        assert (
            like("models", call("/api/models"))["state"] == "done"
            and (d / "projects/.jobs/models.log").exists()
        )
        assert [r[0] for r in runs(d)] == [
            "download-models",
            "analyze",
            "creative",
            "creative",
            "sfx",
            "render",
            "render",
        ]
        assert json.loads(call(reel)[1])["jobs"]["creative"]["options"] == {"icons": "hand"}


def test_failed() -> None:
    with stand_in() as d, running(None) as call:
        make(d / "projects", "a-reel")
        path = "/api/projects/a-reel/jobs/analyze"
        tools = jobs.TOOLS
        for how, jobs.TOOLS, error in (
            ("fail", ("ffmpeg", "not-there"), TEXT["no_ffmpeg"]),
            ("fail", tools, "no such luck"),
            ("silent", tools, TEXT["cut_off"]),
            ("full", tools, TEXT["disk_full"]),
            ("full, but done", tools, None),
        ):
            os.environ["STAND"] = how
            assert call(path, "POST")[0] == 202
            job = ended(call, path)
            assert (job["state"], job["error"]) == ("failed" if error else "done", error), job
        os.environ["STAND"] = "crash"  # killed from outside: what it had started goes too
        call(path, "POST")
        job = ended(call, path)
        assert (job["state"], job["error"]) == ("failed", TEXT["cut_off"]), job
        # our own Python is gone, or not allowed: no system starts a folder
        for ours in (d / "not-there", d):
            jobs.ENGINE[:] = [str(ours)]
            job = like("job-start", call(path, "POST"))
            assert (job["state"], job["error"]) == (
                "failed",
                TEXT["not_readable"].format(name=ours),
            ), job
            # not at once: macOS can keep the lock some ms longer when a program could not start
            until(free)
        child = int((d / "child").read_text())
        # there it stays (see os_differences.end) and has the log open: that did not stop this
        # start, but Windows deletes no open file
        if os_differences.WINDOWS:
            os_differences.end(child, hard=True)
        until(lambda: gone(child))


def test_full_disk() -> None:
    """The disk is full, so the state of a job cannot be written.

    Without an answer all the same, the page shows it running for ever.
    """
    with stand_in() as d, running(None) as call:
        reel = make(d / "projects", "a-reel", scenes_saved_at="x")
        path = "/api/projects/a-reel/jobs"
        real = jobs.save
        look = lambda kind: [
            json.loads(call(path)[1])["jobs"][kind][k] for k in ("state", "error")
        ]

        def full(when, why: int = errno.ENOSPC):
            def save(f: Path, s: jobs.State) -> None:
                if when(s):
                    raise OSError(why, os.strerror(why), str(f))
                real(f, s)

            return mock.patch.object(jobs, "save", save)

        for kind, how, why, *end in (
            ("analyze", "silent", errno.ENOSPC, "failed", TEXT["disk_full"]),
            ("render", "silent", errno.EIO, "failed", TEXT["cut_off"]),
            ("export", "ok", errno.ENOSPC, "done", None),
        ):
            os.environ["STAND"] = how
            with full(lambda s: s.ended, why):
                call(f"{path}/{kind}", "POST")
                job = ended(call, f"{path}/{kind}")
                assert [job["state"], job["error"]] == end, job
            # there is room again
            assert (
                look(kind) == end
                and json.loads((reel / f"jobs/{kind}.json").read_text())["state"] == "running"
            )
        until(lambda: jobs.now() != job["started"])  # the next run is another one
        assert (
            like("job-start", call(f"{path}/export", "POST"))["state"] == "running"
            and ended(call, f"{path}/export")["ended"]
        )
        # its server was killed
        real(reel / "jobs/sfx.json", jobs.State(kind="sfx", state="running", started="x"))
        with full(lambda s: True):
            assert look("sfx") == ["interrupted", TEXT["disk_full"]]
            assert (
                refused(call(f"{path}/check", "POST"), 507, "disk_full") == TEXT["disk_full"]
                and free()
            )
        with full(lambda s: s.state == "running"):  # there was room again when it did not start
            job = like("job-start", call(f"{path}/check", "POST"))
            assert (job["state"], job["error"]) == ("failed", TEXT["disk_full"]) and free(), job
        os.environ["STAND"], write = "long", jobs._write

        def no_room(fd: int, held: dict) -> None:
            if held["pid"]:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            write(fd, held)

        # it works already, but nobody can stop what has no number in the lock: it must not go on
        with mock.patch.object(jobs, "_write", no_room):
            call(f"{path}/render", "POST")
            assert ended(call, f"{path}/render")["state"] == "failed" and free()


def test_stop() -> None:
    with stand_in() as d, running(None) as call:
        make(d / "projects", "a-reel")
        path = "/api/projects/a-reel/jobs/render"
        # nothing runs: nothing happens
        assert like("job-stop", call(path, "DELETE"))["state"] == "idle"
        patience = jobs.TERM_S
        for how, jobs.TERM_S in (("child", 10), ("stubborn", 0.5)):  # that one has to be killed
            os.environ["STAND"] = how
            (d / "child").unlink(missing_ok=True)
            call(path, "POST")
            child = int(until(lambda: (d / "child").exists() and (d / "child").read_text()))
            pid = jobs._held()["pid"]
            assert not gone(pid) and not gone(child) and not free()
            began, job = time.monotonic(), like("job-stop", call(path, "DELETE"))
            assert (
                (job["state"], job["error"]) == ("stopped", None)
                and job["ended"]
                and time.monotonic() - began < 5
            ), job
            assert gone(pid) and free() and until(lambda: gone(child))
            assert json.loads(call(path, "DELETE")[1])["state"] == "stopped"
        jobs.TERM_S = patience


def test_one_at_a_time() -> None:
    with stand_in() as d, running(None) as call, running(single(*scratch(d))) as other:
        make(d / "projects", "a-reel", scenes_saved_at="x")
        make(d / "projects", "b-reel")
        got = []
        posts = [
            threading.Thread(
                target=lambda: got.append(call("/api/projects/a-reel/jobs/export", "POST", {}))
            )
            for _ in range(8)
        ]
        [p.start() for p in posts]
        [p.join() for p in posts]
        assert sorted(c for c, _ in got) == [202] + [409] * 7, got
        text = 'The export of "A reel" is running. One job at a time: wait for it, or stop it.'
        assert all(refused(g, 409, "busy") == text for g in got if g[0] == 409)
        like("error", (200, next(b for c, b in got if c == 409)))
        assert refused(call("/api/projects/b-reel/jobs/analyze", "POST"), 409, "busy") == text
        assert refused(other("/api/projects/edit/jobs/export", "POST"), 409, "busy") == text
        # not that one's to stop
        assert (
            json.loads(call("/api/projects/b-reel/jobs/analyze", "DELETE")[1])["state"] == "idle"
        )
        assert (
            ended(call, "/api/projects/a-reel/jobs/export")["state"] == "done"
            and len(runs(d)) == 1
        )


def test_check_makes_room() -> None:
    """It is for the preview alone: what else starts in its reel does not wait for it."""
    with stand_in() as d, running(None) as call:
        for slug in ("a-reel", "b-reel"):
            make(d / "projects", slug, scenes_saved_at="x")
        reel = "/api/projects/a-reel/jobs"
        os.environ["STAND"] = "long"
        call(f"{reel}/check", "POST")
        for path in ("/api/projects/b-reel/jobs/export", f"{reel}/check"):
            refused(call(path, "POST"), 409, "busy")
        os.environ["STAND"] = "ok"
        assert call(f"{reel}/export", "POST")[0] == 202
        check = json.loads(call(reel)[1])["jobs"]["check"]
        assert (check["state"], check["error"]) == ("stopped", None), check
        assert ended(call, f"{reel}/export")["state"] == "done"


def test_single() -> None:
    with stand_in() as d, running(single(*scratch(d))) as call:
        reel = "/api/projects/edit/jobs"
        like("job-start", call(f"{reel}/export", "POST"))
        assert ended(call, f"{reel}/export")["state"] == "done"
        assert (
            (d / "reel-4k.log").exists()
            and (d / "jobs" / "export.json").exists()
            and "--edit" in runs(d)[0]
        )
        refused(call(f"{reel}/export", "POST", {"size": "1080"}), 400, "invalid")
        for kind in ("analyze", "creative", "check", "render"):
            assert (
                refused(call(f"{reel}/{kind}", "POST"), 409, "invalid")
                == "Only for reels made in this page."
            )
        assert len(runs(d)) == 1


def test_refused() -> None:
    with stand_in() as d, running(None) as call:
        folder = make(d / "projects", "a-reel")
        reel = "/api/projects/a-reel/jobs"
        for kind in ("rm", "models"):
            refused(call(f"{reel}/{kind}", "POST"), 400, "invalid")
            refused(call(f"{reel}/{kind}", "DELETE"), 400, "invalid")
        for kind, body in (
            ("analyze", {"force": 1}),
            ("creative", {"budget": 1000}),
            ("export", {"size": "8k"}),
            ("analyze", [1]),
            ("analyze", b"x"),
        ):
            refused(call(f"{reel}/{kind}", "POST", body), 400, "invalid")
        for slug in ("../x", "..", "%2e%2e", "no-such-reel", "A-reel", "a" * 61, ".jobs"):
            for method in ("POST", "DELETE"):
                refused(call(f"/api/projects/{slug}/jobs/analyze", method), 404, "invalid")
        for path in (f"{reel}/analyze", "/api/models"):
            for method in ("POST", "DELETE"):
                refused(call(path, method, Origin="http://evil.example"), 403, "invalid")
                refused(call(path, method, Host="evil.example"), 403, "invalid")
        assert refused(call(f"{reel}/export", "POST"), 409, "scenes_first") == TEXT["scenes_first"]
        refused(call(f"{reel}/creative", "POST"), 409, "scenes_first")
        (d / "a-reel.mov").rename(d / "away.mov")
        for kind in ("analyze", "check", "render"):
            assert "not where it was" in refused(
                call(f"{reel}/{kind}", "POST"), 409, "recording_moved"
            )
        (d / "a-reel.mov").write_bytes(b"12345")
        refused(call(f"{reel}/analyze", "POST"), 409, "recording_changed")
        (folder / "edit" / "cut.json").unlink()
        for kind in ("creative", "check", "render", "sfx", "export"):
            refused(call(f"{reel}/{kind}", "POST"), 409, "not_analysed")
        assert not runs(d) and not (d / "projects" / ".lock").exists()


def server(d: Path) -> tuple[subprocess.Popen, str]:
    """reel-ui as a process of its own, on the scratch projects.

    It hears Ctrl+C also where this test was started with `&`, which turns that off.
    """
    code = (
        "import signal, sys; from server import jobs, __main__; signal.signal(signal.SIGINT, "
        "signal.default_int_handler); "
        f"jobs.ENGINE[:] = {jobs.ENGINE!r}; sys.exit(__main__.main(['--port', '0', "
        "'--no-browser']))"
    )
    p = subprocess.Popen([sys.executable, "-c", code], cwd=d, stderr=subprocess.PIPE, text=True)
    atexit.register(p.terminate)  # when a check fails too: none is left running
    return p, re.search(r"http://\S+(?=/)", p.stderr.readline())[0]


def ask(url: str, method: str = "GET") -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, method=method)) as r:
        return json.loads(r.read())


def test_servers_come_and_go() -> None:
    with stand_in() as d, running(None) as call:
        make(d / "projects", "a-reel")
        os.environ["STAND"] = "child"
        path = "/api/projects/a-reel/jobs/render"

        def begin() -> tuple[subprocess.Popen, int, int]:
            (d / "child").unlink(missing_ok=True)
            p, url = server(d)
            assert ask(url + path, "POST")["state"] == "running"
            child = int(until(lambda: (d / "child").exists() and (d / "child").read_text()))
            return p, jobs._held()["pid"], child

        # Ctrl+C, and a kill: the job goes with the server
        for sig in () if os_differences.WINDOWS else (signal.SIGINT, signal.SIGTERM):
            p, pid, child = begin()
            # this one, another server on the same projects
            refused(call(path, "POST"), 409, "busy")
            assert (
                json.loads(call("/api/projects/a-reel/jobs")[1])["running"]["project"] == "a-reel"
            )
            p.send_signal(sig)
            assert p.wait(15) == 0 and gone(pid) and until(lambda: gone(child)) and free()
            job = ended(call, path)
            assert (job["state"], job["error"]) == ("interrupted", TEXT["interrupted"]), job
        # killed outright: the job lives on, and the next server knows it and can stop it
        p, pid, child = begin()
        p.kill()
        p.wait()
        assert json.loads(call("/api/projects/a-reel/jobs")[1])["jobs"]["render"][
            "state"
        ] == "running" and not gone(pid)
        assert (
            json.loads(call(path, "DELETE")[1])["state"] == "stopped"
            and free()
            and until(lambda: gone(child))
        )
        # one that ends well then: nobody saw it, but its log says so
        os.environ["STAND"] = "ok"
        p, url = server(d)
        ask(url + path, "POST")
        p.kill()
        p.wait()
        job = ended(call, path)
        assert (job["state"], job["error"]) == ("done", None) and job["ended"], job
        os.environ["STAND"] = "child"
        # of an upload that it did not end, in the folder that it made at its start: the next one
        # clears it away
        half = d / "input/.making-x/half.mov"
        half.parent.mkdir()
        half.write_text("x")
        p, pid, child = begin()  # and one whose job died too
        assert not half.parent.exists()
        p.kill()
        p.wait()
        os_differences.end(pid, hard=True)
        until(free)
        job = ended(call, path)
        assert job["state"] == "interrupted" and job["ended"], job
        assert (
            json.loads((d / "projects/a-reel/jobs/render.json").read_text())["state"]
            == "interrupted"
        )
