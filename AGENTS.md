# Project instructions

These instructions are for AI coding agents and for contributors. [README.md](README.md) is for the people who use the editor.

## Overview

This project is a Claude Code plugin. It makes a vertical reel from a raw video of a person who speaks to the camera. The user works in a local web
page, and the Claude of the conversation helps.

| Folder | Content |
|---|---|
| `.claude-plugin/`, `skills/`, `agents/`, `start.sh`, `start.ps1` | the plugin |
| `ui/` | the page (React) |
| `server/` | the local server of the page |
| `engine/` | all work on the video |
| `shared/` | what the server and the engine both use, for example the file formats |
| `tests/` | the tests of `engine/`, `server/` and `shared/` |
| `docs/` | the documents for contributors |

## Architecture

Read [Project architecture](docs/project-architecture.md) before you add a module, move a file or change a file format. It also tells you
[where to make a change](docs/project-architecture.md#6-where-to-make-a-change).

## Development guidelines

- Before you change Python code, read [Python best practices](docs/python-best-practices.md).
- Before you change the plugin part or make a release, read [Claude plugin best practices](docs/claude-plugin-best-practices.md).
- Before you change the page, read [ux.md](docs/ux.md) (steps, texts, errors) and [design.md](docs/design.md) (look).
- Before you change a file, a command or an address that two parts use, read [contracts.md](docs/contracts.md).

## Set up

You need macOS 15 or later, Windows 10 or later, or Linux. Install [uv](https://docs.astral.sh/uv/) 0.11.14 or later, and an FFmpeg with the encoder
`libx264` (`brew install ffmpeg` has it, the FFmpeg of Fedora does not).

```bash
uv sync
```

This command installs Python 3.13, all packages and the development tools in `.venv/`.

The built page is not in git. To build it, you need Node 22.18 or later and [pnpm](https://pnpm.io):

```bash
cd ui && pnpm install && pnpm build
```

Without this step, the editor opens with no page. Do it again each time that you pull a change of the page.

Linux without a desktop also needs `libGL.so.1`, `libxcb.so.1` and `libgthread-2.0.so.0` for OpenCV.

On Windows, type `$env:PYTHONUTF8 = '1'` in a terminal before you use `uv run` there. Without it, Python does not read text files as UTF-8.
`start.ps1` sets it by itself.

## Run

```bash
./start.sh                      # the editor, as a user gets it. On Windows: .\start.ps1
uv run reel-ui --port 8766      # the same editor, without the installation
uv run reel --help              # the commands of the engine
```

- `start.sh` removes the development tools from `.venv/`, because users do not need them. `uv run` installs them again.
- Start the editor again after each change of the Python code.
- Do not use the reels of the user for a test. Give the editor its own folders:

  ```bash
  REEL_HOME=/tmp/try REEL_DESK=/tmp/try/desk uv run reel-ui --port 8766
  ```

## Format and lint

```bash
uv run ruff format
uv run ruff check
uv run mypy
```

For the page, run this command in `ui/`. It corrects what it can by itself, and shows the rest:

```bash
pnpm lint:fix
```

## Validation

Run these commands after each change. All of them must pass.

```bash
uv run pytest                                  # all tests: 4 minutes. They need no video, no network and no Claude
ls tests/*/test_*.py | xargs -P 4 -n 1 uv run pytest -q    # the same in less than 2 minutes: four files at a time
uv run pytest tests/server/test_jobs.py        # one file
uv run python tests/as_windows.py tests/server/test_jobs.py    # one file, as if on Windows
```

Run these commands in `ui/`:

```bash
pnpm lint                                      # after a change of the page
pnpm test                                      # after each change. Some of these tests read files of the engine
pnpm build                                     # after a change of the page. It writes server/dist/, which is not in git
```

After a change of the plugin part, also do the steps in [Test and validate](docs/claude-plugin-best-practices.md#9-test-and-validate).

## Rules

- Do not change or delete `input/`, `library/`, `projects/` and `output/`. They contain the work of the user.
- This repository is public. Do not write an email address, the name of a person, a path of your computer, or words from a recording of a user.
  Invent the examples.
- Make each change of `start.sh` also in `start.ps1`. The project must operate on macOS, Windows and Linux.
- Do not start Claude from the code.
- Do not edit `server/dist/` by hand.
- Do not add a dependency or a tool without a clear reason.
- Keep the comments that start with `ponytail:`. They mark a simple solution, its limit and the next step.
- When you add a file that only developers need, add it to [`.gitattributes`](.gitattributes). It then stays out of the plugin.
- Change the document in the same commit as the code that it describes.
