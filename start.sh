#!/bin/bash
# Opens the reel editor in the browser, and sets it up first when it is not.
#
#   ./start.sh [--data DIR] [options of reel-ui, such as --port 8766]
#   ./start.sh [--data DIR] reel COMMAND …       a command of the engine (engine/README.md)
#   ./start.sh [--data DIR] tell WORD            what Claude says to the editor that is open (server/tell.py)
#
# --data: how the plugin starts it. What it fetches goes to DIR (Python, the packages, ffmpeg, the models), which an update keeps and an
# uninstall deletes. So the user's videos are never in it: they are in Movies/Reels. Without --data everything is in this folder.
# On Windows start.ps1 does the same.
set -eu
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) exec powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w "$(dirname "$0")")\\start.ps1" "$@" ;;
  Darwin) # OpenCV's files are made for macOS 15 and later
    macos=$(sw_vers -productVersion)
    [ "${macos%%.*}" -ge 15 ] || { echo "The editor needs macOS 15 or later. This Mac has macOS $macos." >&2; exit 1; } ;;
esac
# all that the editor fetches comes through curl, and some Linux computers are without it
command -v curl > /dev/null || { echo "The program curl is missing on this computer. Install it, then start the editor again." >&2; exit 1; }
cd -P "$(dirname "$0")"
here=$PWD data=$PWD/.data env=$PWD/.venv
if [ "${1:-}" = --data ]; then
  mkdir -p "$2"
  data=$(cd "$2" && pwd -P) # the same words for it each time, also where ~/.claude is a link: by them, an open editor is known below
  env=$data/env
  shift 2
  videos=$HOME/Movies
  [ "$(uname -s)" = Darwin ] || { videos=$(xdg-user-dir VIDEOS 2>/dev/null) && [ "${videos%/}" != "$HOME" ]; } || videos=$HOME/Videos
  export REEL_HOME="${REEL_HOME:-$videos/Reels}" REEL_MODELS_DIR="${REEL_MODELS_DIR:-$data/models}"
fi
mkdir -p "$data"
# Claude asks for the editor that it has just started. After an update that is ready in a moment. The very first time it is not, and Claude is told
# so: nothing is set up twice
if [ "${1:-} ${2:-}" = "tell look" ]; then
  for left in {20..0}; do
    [ ! -x "$env/bin/python" ] || [ -e "$data/.half" ] || break
    [ $left -gt 0 ] || { echo "The editor is still being set up, which takes a few minutes the first time. Run \`tell wait\` in the background: it says when it is ready."; exit; }
    sleep 1
  done
fi

# uv installs Python and the packages of uv.lock. With none on this computer, or an older one, which does not know our Python, this one is fetched
uv=uv version=0.11.14 fits='^uv (0\.(11\.(1[4-9]|[2-9][0-9])|1[2-9]\.|[2-9][0-9]\.)|[1-9])'
[[ $(uv --version 2>/dev/null) =~ $fits ]] || uv=$data/uv-$version/uv
if [ "$uv" != uv ] && [ ! -x "$uv" ]; then
  case "$(uname -s) $(uname -m)" in
    "Darwin arm64") file=uv-aarch64-apple-darwin sum=4333af5c0730d94323a7819bbdf87ce92dd07fc857d67fff0059e0fca31b5c02 ;;
    "Darwin x86_64") file=uv-x86_64-apple-darwin sum=9836c1440b0bd6aa5f81793648a339bd01d593b7b8f575de3b855dae4ab64654 ;;
    "Linux aarch64") file=uv-aarch64-unknown-linux-musl sum=d7d3966e46915c5f6932692aaf152a2473eecb1d2517ca4f8e88a07484b380b6 ;;
    "Linux x86_64") file=uv-x86_64-unknown-linux-musl sum=077d36f45a0cc6d440b653b2d5c53e7731121e99e54b0221267eec5d1cae76ce ;;
    *) echo "The editor does not run on this kind of computer ($(uname -s) $(uname -m))." >&2; exit 1 ;;
  esac
  part=$(mktemp -d "$data/.uv-XXXXXX")
  trap 'rm -rf "$part"' EXIT
  echo "Fetching the tool that sets the editor up (uv, 25 MB)." # curl tries four times, and ends each try after a minute without an answer
  curl -fsSL --proto =https --retry 3 --connect-timeout 60 --speed-time 60 -o "$part/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/$version/$file.tar.gz" ||
    { echo "It could not be fetched. Is this computer online? Then start the editor again." >&2; exit 1; }
  [ "$( (shasum -a 256 "$part/uv.tar.gz" 2>/dev/null || sha256sum "$part/uv.tar.gz") | cut -d' ' -f1)" = $sum ] ||
    { echo "What arrived is not the file it has to be, so it was deleted and nothing of it ran. Start the editor again later." >&2; exit 1; }
  tar -xzf "$part/uv.tar.gz" -C "$part" "$file/uv"
  mkdir -p "$data/uv-$version"
  mv "$part/$file/uv" "$uv"
  rm -rf "$part"; trap - EXIT
fi
export UV_PYTHON=3.13.13 # not "3.13", which is another one with each update of uv
export UV_PROJECT_ENVIRONMENT="$env" UV_PYTHON_INSTALL_DIR="$data/python" UV_CACHE_DIR="$data/cache" UV_PYTHON_PREFERENCE=only-managed
export UV_SYSTEM_CERTS=1 # as curl does: many a company's network has a certificate of its own, which only the computer knows
# a uv.toml of the user's could send uv elsewhere. This leaves out the settings of our pyproject.toml too, so that the list is here once more
export UV_NO_CONFIG=1 UV_NO_BUILD_PACKAGE="numpy opencv-python pydantic-core resvg-py sherpa-onnx" UV_PYTHON_DOWNLOADS=automatic
export UV_NO_DEV=1 # the tools of developers (pytest, ruff, mypy) are not for users
# this file is there while uv installs, with the process number of its launcher. A package that uv was stopped in looks whole to it the next
# time: when that launcher is gone, the environment is made again, from what is fetched already. While it is at work, uv waits for it, in
# --check already: so the file is looked at after that
# ponytail: another program can have that number by now. Then only a later start repairs it
half=$data/.half todo= open= server=server engine=engine
UV_PYTHON_DOWNLOADS=never "$uv" sync --check --quiet --frozen --project "$here" > /dev/null 2>&1 || todo=yes
who=$(cat "$half" 2>/dev/null) && todo=yes || who=nobody
# after an update, the editor of before can still be open: then nothing changes under it, and its own code, below, shows its page again.
# ps can write an accent in another way, and a home folder can have one: so this looks for the part of the path after the last accent
if [ "$todo" ] && [ -x "$env/bin/python" ] && ! kill -0 "$who" 2>/dev/null; then
  python=$(LC_ALL=C; echo "${env##*[! -~]}")/bin/python
  case $(ps xwwo command= 2>/dev/null) in
    *"$python -P -m server"*) open=yes ;;
    *"$python -m reel_ui"*) open=yes server=reel_ui engine=reel_pipeline ;; # as they were called until version 0.1.2
  esac
fi
if [ "$open" ]; then
  echo "The editor is open already, as it was before its update. The new one starts after you have quit Claude and opened it again."
elif [ "$todo" ]; then
  echo "Setting up the editor. The first time, this takes a few minutes."
  if who=$(cat "$half" 2>/dev/null) && ! kill -0 "$who" 2>/dev/null; then rm -rf "$env" "$half"; fi
  [ -e "$half" ] || echo $$ > "$half" || true # a full disk: uv finds that out too, and then the sentence below comes
  "$uv" sync --quiet --frozen --project "$here" ||
    { echo "The set-up did not finish. Is this computer online, and is there 1 GB free on its disk? Then start the editor again." >&2; exit 1; }
  [ "$(cat "$half" 2>/dev/null)" != $$ ] || rm "$half"
fi

export REEL_DATA="$data" PYTHONUTF8=1
[ ! -d "$data/ffmpeg" ] || PATH=$data/ffmpeg:$PATH # server/install_ffmpeg.py fetched it
what=$server
[ "${1:-}" != reel ] || { what=$engine; shift; }
# -P: the code that the environment was made for. Else Python takes that of this folder, which is newer while an editor of before is open
exec "$env/bin/python" -P -m $what "$@"
