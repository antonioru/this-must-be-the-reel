"""`python -m reel_ui tell WORD`, through start.sh: what Claude says to the open editor.

That is the Claude of a conversation. The editor's side is claude.py, and its answer is printed in
words.

`wish` and `ideas` send what is in their file of the desk, wish.json or ideas.json: a permission
rule can know a command by its words, and no request of many lines would be one. The file goes with
that, so that nothing is done twice.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from contextlib import suppress
from pathlib import Path

from reel_ir import desk_dir, projects_dir

WORDS = ("look", "wait", "wish", "ideas")
# how long an editor may take to open: the very first time, it fetches its programs
UP_S = {"look": 90, "wait": 3600}
LATE_S = 20
CLOSED = "The editor is not open. Open it as the skill says."


def port_file() -> Path:
    """The port of the editor that is open, or was.

    It is beside what this installation of the app has fetched: another one on this computer can be
    open too, and has its own.
    """
    return Path(os.environ.get("REEL_DATA") or desk_dir()) / "port"


def opens() -> None:
    """An editor begins to open.

    The port of one that was closed goes: without it, `tell` waits for the new one, however long
    that takes. One that is still open keeps it, as the new one may not get so far.
    """
    with suppress(OSError, ValueError):
        if not is_open(f"http://127.0.0.1:{int(port_file().read_text())}/"):
            port_file().unlink()


def opened(port: int) -> None:
    """The editor is open there."""
    port_file().parent.mkdir(parents=True, exist_ok=True)
    port_file().write_text(str(port))


def reels() -> str:
    """The folder of the reels as the system numbers it.

    None yet: nothing.

    It is the same for each way to write it (a link, an accent, capital letters).
    """
    with suppress(OSError):
        s = projects_dir().stat()
        return f"{s.st_dev}-{s.st_ino}"
    return ""


def is_open(url: str, seconds: float = 5) -> bool:
    """This app answers there, with the same reels."""
    try:
        # not a company's proxy
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            f"{url}api/projects", timeout=seconds
        ) as r:
            return r.headers["Reels-Folder"] == reels() != ""
    except Exception:  # another program can answer anything, also what is no HTTP
        return False


def _patience(word: str, met: bool) -> float:
    """How many seconds nobody may answer. met: somebody did before."""
    if not port_file().exists():  # one opens now
        return UP_S.get(word, 20)
    # it was closed. But one that is busy can miss a request, and a new one can be late to begin
    return 3 if met else LATE_S if word in UP_S else 0


def _post(word: str, body: bytes) -> tuple[int, str]:
    """The editor's answer, or why it refuses: the status, and the words."""
    url = f"http://127.0.0.1:{int(port_file().read_text())}/"
    # it was closed, and another program has that port now, or an editor with other reels, which
    # must not get a wish for ours
    if not is_open(url, 10):
        raise ConnectionError(url)
    ask = urllib.request.Request(
        f"{url}api/claude/{word}", body, {"Content-Type": "application/json"}
    )
    try:
        # not a company's proxy
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            ask, timeout=595
        ) as r:
            return r.status, str(json.load(r)["text"])
    except urllib.error.HTTPError as e:
        return e.code, str(json.load(e)["error"])


def main(args: list[str]) -> int:
    """Say one word to the editor, and print the answer for Claude to read."""
    if len(args) != 1 or args[0] not in WORDS:
        print(f"tell takes one word: {', '.join(WORDS)}")
        return 2
    (word,), asked, f = args, None, desk_dir() / f"{args[0]}.json"
    desk_dir().mkdir(parents=True, exist_ok=True)
    if word in ("wish", "ideas"):
        try:
            asked = json.loads(f.read_text())
        except FileNotFoundError:
            print(f"There is no request: write it into {f} first, with the Write tool.")
            return 1
        except ValueError as e:
            print(f"What is in {f} is not JSON: {e}. Write it anew.")
            return 1
        f.unlink()
    # met: when it answered last. early: the editor was not there yet
    began, met, early = time.time(), None, False
    while True:
        try:
            (code, said) = _post(
                word, json.dumps({"since": began, "asked": asked, "early": early}).encode()
            )
            met = time.time()
        except (OSError, ValueError):
            if time.time() - (met or began) > _patience(word, bool(met)):
                print(
                    "The editor is closed."
                    if met
                    else CLOSED
                    if word != "look" or port_file().exists()
                    else (
                        "The editor is not open yet. The very first time it sets itself up, for "
                        "some minutes: run `tell wait` in the background, which says when it is "
                        "ready."
                    )
                )
                return 0 if met else 1
            early = not met
            time.sleep(1)
            continue
        if code == 409 and asked is not None:  # that is how things stand, and nothing was done
            f.write_text(json.dumps(asked, ensure_ascii=False))
            said += f"\nThe request is still in its file: run `tell {word}` again then."
        if said:
            print(said)
            return 0 if code in (200, 409) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
