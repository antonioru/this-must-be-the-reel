"""Checks of the launchers: what start.sh hands on, where it gets uv from, and what it leaves
behind when that goes wrong (stand-ins for uv and curl: nothing is fetched and nothing is
installed). Of start.ps1, only what can be read without Windows: CI runs it.
"""

import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path

import pytest

from shared import ROOT

MAC = sys.platform == "darwin"
SET_UP = "Setting up the editor. The first time, this takes a few minutes.\n"
OPEN = (
    "The editor is open already, as it was before its update. The new one starts after you have "
    "quit Claude and opened it again.\n"
)
READY_MADE = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["uv"]["no-build-package"]

UV = """#!/bin/sh
[ "$1" = --version ] && {{ echo "uv {version} (stand-in)"; exit; }}
echo "$0 $*" >> "{log}"; env | grep -E '^(UV|REEL|PYTHON)_?' | sort >> "{log}"
[ "$2" = --check ] && {{ echo "a word of uv's" >&2; [ -x "$UV_PROJECT_ENVIRONMENT/bin/python" ]; exit; }}
mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"
cat > "$UV_PROJECT_ENVIRONMENT/bin/python" << 'END'
#!/bin/sh
echo "python $*" >> "{log}"; echo "REEL_DATA=$REEL_DATA utf8=$PYTHONUTF8" >> "{log}"
[ "$4" != waits ] || {{ touch "$0.waits"; sleep 30; }}
END
chmod +x "$UV_PROJECT_ENVIRONMENT/bin/python"
"""  # noqa: E501


def script(at: Path, text: str) -> Path:
    at.write_text(text)
    at.chmod(0o755)
    return at


@contextmanager
def computer():
    """A computer with the launcher in a folder of its own, a stand-in for uv, and no network:
    (the computer's folder, the launcher's data, the environment, run, begin).
    """
    if not hasattr(os, "killpg"):
        pytest.skip("start.sh is for macOS and Linux")
    with tempfile.TemporaryDirectory(prefix="Zoë ") as d:
        top = Path(d).resolve()
        here, bin_, data, log = top / "the plug in é", top / "bin", top / "da ta", top / "log"
        # when the launcher does not take our uv, nothing is fetched either
        here.mkdir(), bin_.mkdir(), script(bin_ / "curl", "#!/bin/sh\nexit 7\n")
        start = shutil.copy2(ROOT / "start.sh", here / "start.sh")
        # this user has set another Python, for other work
        env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(top), "UV_PYTHON": "3.12"}

        def run(*args: str) -> tuple[int, str, str]:
            log.write_text("")
            r = subprocess.run(
                ["bash", start, *args], env=env, capture_output=True, text=True, timeout=60
            )
            return r.returncode, r.stdout + r.stderr, log.read_text()

        def begin(at: str, *args: str) -> subprocess.Popen:
            """Starts it, and goes on as soon as this file is there."""
            p = subprocess.Popen(
                ["bash", start, "--data", str(data), *args],
                env=env,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            while not list(data.glob(at)):
                assert p.poll() is None, f"it has ended without {at}"
                time.sleep(0.02)
            return p

        script(bin_ / "uv", UV.format(version="0.11.14", log=log))
        yield top, data, env, run, begin


def stop(p: subprocess.Popen, how: int) -> None:
    os.killpg(p.pid, how)
    assert p.wait(10)


def test_hands_on() -> None:
    """What uv and the editor are told: of an installed plugin, also through a link and without a
    folder for videos, and of a checkout.
    """
    with computer() as (top, data, env, run, begin):
        here, bin_ = top / "the plug in é", top / "bin"
        quick = script(bin_ / "sleep", "#!/bin/sh\n")
        code, said, did = run("--data", str(data), "tell", "look")
        assert code == 0 and "still being set up" in said and not did, (
            "Claude asks while it is: that sets nothing up"
        )
        script(top / "says", '#!/bin/sh\necho "$@"\n')
        # it is ready a moment later
        script(
            quick,
            f'#!/bin/sh\nmkdir -p "{data}/env/bin"; cp "{top}/says" "{data}/env/bin/python"\n',
        )
        assert "-P -m server tell look" in run("--data", str(data), "tell", "look")[1]
        quick.unlink()
        shutil.rmtree(data / "env")
        code, said, did = run("--data", str(data), "--port", "8799")
        assert code == 0 and said == SET_UP, said
        assert "python -P -m server tell look\n" in run("--data", str(data), "tell", "look")[2]
        assert (
            f"sync --quiet --frozen --project {here}\n" in did
            and "python -P -m server --port 8799\n" in did
        ), did
        videos = top / ("Movies" if MAC else "Videos")
        for line in (
            f"UV_PROJECT_ENVIRONMENT={data}/env",
            f"UV_PYTHON_INSTALL_DIR={data}/python",
            f"UV_CACHE_DIR={data}/cache",
            "UV_NO_CONFIG=1",
            "UV_PYTHON=3.13.13",
            "UV_PYTHON_DOWNLOADS=automatic",
            "UV_NO_DEV=1",
            f"UV_NO_BUILD_PACKAGE={' '.join(READY_MADE)}",
            f"REEL_HOME={videos}/Reels",
            f"REEL_MODELS_DIR={data}/models",
            f"REEL_DATA={data} utf8=1",
        ):
            assert line + "\n" in did, (line, did)
        code, said, did = run("--data", str(data), "reel", "creative", "check", "a b")
        assert (
            code == 0
            and not said
            and "python -P -m engine creative check a b\n" in did
            and "sync --quiet" not in did
        ), (said, did)
        (top / "link").symlink_to(data)
        assert f"UV_PROJECT_ENVIRONMENT={data}/env\n" in run("--data", str(top / "link"))[2], (
            "else an open editor is not known by its path"
        )
        code, said, did = run()  # a checkout
        assert (
            f"UV_PROJECT_ENVIRONMENT={here}/.venv\n" in did
            and f"REEL_DATA={here}/.data" in did
            and "REEL_HOME" not in did
        ), did
        script(bin_ / "uname", "#!/bin/sh\necho Linux\n")
        script(bin_ / "xdg-user-dir", '#!/bin/sh\necho "$HOME/"\n')
        assert f"REEL_HOME={top}/Videos/Reels\n" in run("--data", str(data))[2], (
            "somebody who has switched the folder Videos off"
        )


def test_set_up_again() -> None:
    """A set-up that was cut or stopped is done again, all of it and once."""
    with computer() as (top, data, env, run, begin):
        uv = top / "bin/uv"
        run("--data", str(data))
        # a set-up that was cut, or an update with new packages: it takes its time again
        (data / "env/bin/python").unlink()
        assert run("--data", str(data))[:2] == (0, SET_UP)
        # a set-up that was stopped while uv installed: half a package looks whole to uv the next
        # time
        whole = uv.read_text()
        (data / "env/bin/python").unlink()
        uv.write_text(whole + 'touch "$UV_PROJECT_ENVIRONMENT/half a package"; exec sleep 30\n')
        stop(begin("env/half a package"), signal.SIGKILL)
        uv.write_text(whole)
        assert (
            run("--data", str(data))[:2] == (0, SET_UP)
            and not (data / "env/half a package").exists()
        ), "all is installed again"
        assert run("--data", str(data))[:2] == (0, ""), "and only once"


def test_update() -> None:
    """While the editor of before is open, that one is shown, and nothing changes under it."""
    with computer() as (top, data, env, run, begin):
        uv = top / "bin/uv"
        whole = uv.read_text()
        run("--data", str(data))
        editor = begin("env/bin/python.waits", "waits")
        uv.write_text(whole.replace("[ -x", "! [ -x"))
        code, said, did = run("--data", str(data))
        assert (
            code == 0
            and said == OPEN
            and "sync --quiet" not in did
            and "python -P -m server\n" in did
        ), (said, did)
        (data / ".half").write_text("999999999")  # also when a set-up was stopped before
        assert (
            run("--data", str(data))[:2] == (0, OPEN) and (data / "env/bin/python.waits").exists()
        )
        # another launcher installs now: uv waits for it
        (data / ".half").write_text(str(os.getpid()))
        code, said, did = run("--data", str(data))
        assert code == 0 and said == SET_UP and "sync --quiet" in did, (said, did)
        stop(editor, signal.SIGTERM)
        # and it is stopped, while uv waits
        other = subprocess.check_output(
            ["sh", "-c", "sleep 60 > /dev/null & echo $!"], text=True
        ).strip()
        (data / ".half").write_text(other)
        uv.write_text(
            whole.replace("[ -x", f"while kill {other} 2>/dev/null; do sleep 0.02; done; [ -x")
        )
        assert (
            run("--data", str(data))[:2] == (0, SET_UP)
            and not (data / "env/bin/python.waits").exists()
        ), "then this one does it"
        # the editor of another folder
        editor = subprocess.Popen(
            ["sh", "-c", "sleep 30; :", f"{top}/env/bin/python -P -m server"],
            start_new_session=True,
        )
        uv.write_text(whole.replace("[ -x", "! [ -x"))
        code, said, did = run("--data", str(data))
        assert (
            code == 0
            and said == SET_UP
            and "sync --quiet" in did
            and not (data / ".half").exists()
        ), (said, did)
        stop(editor, signal.SIGTERM)
        # the editor of version 0.1.2 or before, whose programs had other names
        editor = subprocess.Popen(
            ["sh", "-c", "sleep 30; :", f"{data}/env/bin/python -m reel_ui"],
            start_new_session=True,
        )
        for args, old in ((), "reel_ui\n"), (("reel", "creative"), "reel_pipeline creative\n"):
            code, said, did = run("--data", str(data), *args)
            assert code == 0 and said == OPEN and f"python -P -m {old}" in did, (said, did)
        stop(editor, signal.SIGTERM)


def test_computer_lacks() -> None:
    """The user reads what the computer lacks, and nothing is done."""
    with computer() as (top, data, env, run, begin):
        run("--data", str(data))
        if MAC:
            script(top / "bin/sw_vers", "#!/bin/sh\necho 14.7.1\n")
            code, said, did = run("--data", str(data))
            assert (
                code == 1
                and said == "The editor needs macOS 15 or later. This Mac has macOS 14.7.1.\n"
                and not did
            ), said
        bare = top / "a Linux computer without curl"
        bare.mkdir()
        for tool in ("bash", "uname", *["sw_vers"] * MAC):
            (bare / tool).symlink_to(shutil.which(tool))
        env["PATH"] = str(bare)
        assert run("--data", str(data)) == (
            1,
            "The program curl is missing on this computer. Install it, then start the editor "
            "again.\n",
            "",
        )


def test_fetches_uv() -> None:
    """Without uv, or with an old one, the pinned one is fetched, checked, and kept."""
    with computer() as (top, data, env, run, begin):
        start, bin_, log = top / "the plug in é/start.sh", top / "bin", top / "log"
        uv = bin_ / "uv"
        run("--data", str(data))
        text = start.read_text()
        version = re.search(r"version=([\d.]+)", text)[1]
        system_ = {"Darwin arm64": 0, "Darwin x86_64": 1, "Linux aarch64": 2, "Linux x86_64": 3}[
            subprocess.check_output(["uname", "-sm"], text=True).strip()
        ]
        name, sum_ = re.findall(r"file=(\S+) sum=(\w{64})", text)[system_]
        (top / name).mkdir()
        script(top / name / "uv", UV.format(version=version, log=log))
        with tarfile.open(top / "uv.tar.gz", "w:gz") as t:
            t.add(top / name, name)
        good, bad = hashlib.sha256((top / "uv.tar.gz").read_bytes()).hexdigest(), sum_
        curl = '#!/bin/sh\necho "curl $*" >> "{log}"\nwhile [ "$1" != -o ]; do shift; done\n{do}\n'
        arrives = f'cp "{top}/uv.tar.gz" "$2"'
        uv.write_text(uv.read_text().replace("0.11.14", "0.11.13"))

        def left() -> set[str]:
            return {f.name for f in data.iterdir()} - {"env", "python", "cache", "models"}

        script(bin_ / "curl", curl.format(log=log, do=arrives))
        code, said, did = run("--data", str(data))
        assert code == 1 and "nothing of it ran" in said and "sync" not in did and not left(), (
            "another checksum: refused"
        )
        assert (
            f"https://github.com/astral-sh/uv/releases/download/{version}/{name}.tar.gz" in did
            and "--proto =https --retry 3 --connect-timeout 60 --speed-time 60 " in did
        ), did
        start.write_text(text.replace(bad, good))
        script(bin_ / "curl", curl.format(log=log, do='echo half > "$2"; exit 22'))
        code, said, did = run("--data", str(data))
        assert code == 1 and "could not be fetched" in said and "sync" not in did and not left(), (
            said,
            left(),
        )
        script(bin_ / "curl", curl.format(log=log, do='echo half > "$2"; exec sleep 30'))
        stop(begin(".uv-*/uv.tar.gz"), signal.SIGTERM)
        assert not left(), "a stop halfway leaves nothing"
        script(bin_ / "curl", curl.format(log=log, do=arrives))
        code, said, did = run("--data", str(data))
        assert (
            code == 0 and f"{data}/uv-{version}/uv sync" in did and left() == {f"uv-{version}"}
        ), (said, did)
        code, said, did = run("--data", str(data))
        assert code == 0 and "curl" not in did and not said, "fetched once"


def test_windows() -> None:
    text, sh = (ROOT / "start.ps1").read_bytes().decode("ascii"), (ROOT / "start.sh").read_text()
    assert "&&" not in re.sub(r"(?m)^#.*$", "", text) and "??" not in text, (
        "not in Windows PowerShell 5.1"
    )
    assert re.search(r"(?m)^Set-StrictMode -Off.*\n\$ErrorActionPreference = 'Continue'", text), (
        "else a strict caller, or what Python writes, can end it"
    )
    # uv, Python, and which uv of the computer is new enough
    for same in (r"version ?= ?'?([\d.]+)", r"UV_PYTHON ?= ?'?([\d.]+)", r"'(\^uv .*)'"):
        assert re.search(same, text)[1] == re.search(same, sh)[1], same
    assert " ".join(re.findall(r"'([^']+)'", re.search(r"\$get = (.*)", text)[1])) in sh, (
        "curl fetches uv in the same way"
    )
    assert (
        len(set(re.findall(r"[0-9a-f]{64}", text))) == 2
        and len(set(re.findall(r"[0-9a-f]{64}", sh))) == 4
    )
    for name in set(re.findall(r"\b(?:UV|REEL)_[A-Z_]+(?==)", sh)):
        assert f"$env:{name} = " in text, name
    assert "$data '.half'" in text and "$data/.half" in sh, "both see a set-up that was stopped"
    assert re.search(r'echo "(The editor is still.*?)"', sh)[1].replace("\\", "") in text
    assert (
        f"$env:UV_NO_BUILD_PACKAGE = '{' '.join(READY_MADE)}'" in text
        and SET_UP.strip() in text
        and OPEN.strip() in text
    )


def test_skill() -> None:
    """Claude Code asks the user about each command that no rule of the skill lets run.

    In PowerShell, only a rule with the whole line does.
    """
    head, text = (ROOT / "skills/open/SKILL.md").read_text().split("\n---\n", 1)
    rules, lines = re.findall(r"- PowerShell\((.*)\)", head), re.findall(r'& "[^`\n]*', text)
    assert rules and sorted(rules) == sorted(lines), (rules, lines)
    rule, lines = re.search(r"- Bash\((.*)\*\)", head)[1], re.findall(r"(?m)^bash .*", text)
    assert lines and all(line.startswith(rule) for line in lines), (rule, lines)
