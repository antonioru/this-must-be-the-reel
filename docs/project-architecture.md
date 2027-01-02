# Project architecture

This document tells you how the parts of the project work together, and where to make a change. Read it before you add a module, move a file or
change a file format.

Related documents: [Claude plugin best practices](claude-plugin-best-practices.md), [Python best practices](python-best-practices.md).

## 1. What the project does

The project is a Claude Code plugin. It makes a vertical reel from a raw video of a person who speaks to the camera. The user works in a local web
page with four steps. The page is beside the conversation with Claude.

| Step | What the user does | What the project does |
|---|---|---|
| Upload | gives a video and, if there is one, its script | finds each take, and selects one take for each scene |
| Scenes | examines the cuts, and corrects them | shows the result immediately |
| Creative | keeps or removes ideas | shows the icons, memes, sounds and news articles that Claude proposes |
| Export | exports the video in 4K, and makes a cover | writes the files that the user posts |

The page has no chat. The user writes to Claude in the conversation, and Claude makes the change in the page.

The plugin operates only in Claude Code on the computer of the user (macOS, Windows, Linux), because the server and the video are there. It does not
operate on claude.ai.

These words have one meaning in the full project:

| Word | Meaning |
|---|---|
| recording | the raw video of the user |
| scene | one part of the script |
| take | one attempt to say a scene |
| edit | the files that describe the reel: takes, cuts, color, sound, overlays |
| overlay | a picture or a text on top of the video |
| job | one command of the engine that the server starts |

## 2. Structure

```text
.claude-plugin/        the manifest, the catalog and the icon of the plugin
skills/open/           the skill: when and how Claude uses the editor
agents/ideas.md        the agent that makes the ideas
start.sh, start.ps1    install what is missing, then start the editor (macOS and Linux, Windows)
ui/                    the page
  src/steps/           a folder for each step of the page
  src/preview/         plays the reel in the page as the render makes it
  src/components/      what the steps share
server/                the local server of the page. dist/: the built page
engine/                all work on the video
  analysis/            finds the takes, and plans the cuts
  creative/            the ideas, and the cover. skill/: the instructions and the pens for the ideas
  video/               captions, overlays, sounds, and the final video
shared/                what the server and the engine both use: file formats, folders, differences between systems
  defaults/            the color that a new edit starts with
tests/                 the tests of engine/, server/ and shared/. The page has its tests beside its code
docs/                  these documents, and the pictures of README.md
.github/workflows/     the checks on Windows and Linux, and the release
pyproject.toml, uv.lock              all packages in one environment, at exact versions
```

Git ignores the folders of the user: `input/`, `library/`, `projects/` and `output/`. It also ignores what the start script installs: `.data/` and
`.venv/`.

## 3. Parts

| Part | Technology | Command | More information |
|---|---|---|---|
| `ui/` | React, Mantine, TypeScript, Vite | `pnpm build` | [README](../ui/README.md) |
| `server/` | Python, standard library and Pydantic | `reel-ui` | [README](../server/README.md) |
| `engine/` | Python, OpenCV, FFmpeg | `reel` | [README](../engine/README.md) |
| `shared/` | Python, Pydantic | none | [README](../shared/README.md) |

```text
Claude, in the conversation              the page, in the browser
      |  start.sh … tell WORD                  |  HTTP on 127.0.0.1
      v                                        v
+-------------------------------------------------------------+
|  server/                                                    |
+-------------------------------------------------------------+
      |  python -m engine … (a job)            |  reads all, saves the edit
      v                                        |
+----------------------------------+           |
|  engine/                         |           |
+----------------------------------+           |
      |  reads and writes                      |
      v                                        v
+-------------------------------------------------------------+
|  projects/<reel>/   the formats are in shared/              |
+-------------------------------------------------------------+
```

1. The user asks Claude to open the editor. The skill starts `start.sh`.
2. `start.sh` installs what is missing, and starts the server. The page opens.
3. The page sends each change to the server. The server examines the change and saves it in the edit.
4. For long work, the server starts a job. Only one job can run at a time on a computer.
5. The server reads the log of the job, and the page shows the progress.
6. When the page needs Claude, the server tells the conversation. Claude sends its answer with `start.sh … tell`.

## 4. Rules

- `server` and `engine` never import each other. The server starts the engine as a command.
- They share only files. `shared` defines the format of each file, and [contracts.md](contracts.md) defines the commands and the addresses.
- When you change a format, change all its users: the model, the server, the engine, and `ui/src/types.ts`. Tests on the two sides compare
  the types with the same example answers.
- Put code in `shared` only when the server and the engine both use it.
- `Reel` in `shared/paths.py` has the places of the files of a reel that more than one module uses. Give a function the `Reel`, not its
  folders one by one, and do not write the name of such a file in a second place.
- Put a difference between macOS, Windows and Linux in `shared/os_differences.py`.
- Never change the recording. The commands only read it.
- The render reads only the edit. A new setting for the video thus goes in a file of the edit.
- The app never starts Claude. A second Claude can have a different account, or no account.

## 5. Data

A user of the plugin has the reels in `Movies/Reels` or `Videos/Reels`. When you work in this repository, they are in its root folder.

```text
input/             the recordings and their scripts
library/           what the user keeps for all reels: sfx/, memes/, logos/, patterns/. It can be empty
projects/<reel>/
  project.json     the name, the recording, the language
  script.md        the script
  analysis/        what the analysis found: scenes, takes, reports
  edit/            the edit
  creative/        the brief for Claude, the check, and the ideas that the user removed
  cover/           the cover
  exports/         the finished videos
  jobs/            the state and the log of each job
  frames/          small pictures of the recording, for the page
output/            the same folders for a command without --project
```

These variables select a different folder:

| Variable | Folder |
|---|---|
| `REEL_HOME` | the folder that contains `input/`, `library/` and `projects/` |
| `REEL_INPUT_DIR`, `REEL_LIBRARY_DIR`, `REEL_PROJECTS_DIR` | one of these three, for the tests |
| `REEL_MODELS_DIR` | the speech and face models |
| `REEL_DESK` | the files that Claude and the server exchange. Usually `~/.this-must-be-the-reel/`. Nothing must stay in it |
| `REEL_DATA` | what the start script installed. The start script sets this variable |

The edit has six files. No information is in two of them.

| File | Content |
|---|---|
| `cut.json` | the take, the speed, the shots and the words of each scene |
| `shots.json` | what the user or Claude changed: edges, pauses, cuts, framing, captions |
| `color.json` | the color, and how smooth the skin is |
| `sound.json` | the sound of the voice |
| `overlays.json` | the icons, texts and memes. Their pictures are in `overlays/`, and `faces.json` has the position of the head |
| `sfx.json` | the sound effects. Their files are in `sfx/` |

What you can delete when no job runs:

| Folder or file | Result |
|---|---|
| a full folder `projects/<reel>/` | the reel is gone. The recording stays in `input/` |
| `exports/`, `jobs/`, `frames/`, `creative/check/` | the app can make them again |
| `creative/history/` | the app does not know the licence of a sound that only an old idea had |
| `analysis/` | the scenes need a new analysis. Keep `script.generated.md`: the user can have corrected it |
| `.data/` (with the models), `.venv/` | the app downloads them again (2 GB) |
| `edit/`, `project.json`, `script.md`, `creative/removed.json`, `creative/make/`, `projects/credits.json` | do not delete these. The app cannot make them again |

## 6. Where to make a change

| You want to change | Start here |
|---|---|
| when Claude opens the editor, and what it does there | `skills/open/SKILL.md` |
| how Claude makes the ideas | `engine/creative/skill/SKILL.md`, `engine/creative/ideas.py` |
| what the start script installs | `start.sh` and `start.ps1` (always the two), `pyproject.toml` |
| the words, the steps or the look of the page | [ux.md](ux.md) and [design.md](design.md), then `ui/src/` |
| an address of the server | `ROUTES` in `server/routes.py` |
| what is checked and saved of the edit | `server/edit.py` |
| a job | `server/jobs.py` |
| what Claude can see and do in the page | `server/claude.py`, then `claude_requests.py`, `claude_scenes.py` and `claude_creative.py` in `engine/creative/` |
| how the takes are found | `match_script.py`, `takes.py` and `rank_takes.py` in `engine/analysis/`. `takes.py` names its parts: `attempts.py`, `passages.py`, `boundaries.py` |
| the cuts, the framing or the speed | `cuts.py`, `framing.py` and `scenes.py` in the same folder |
| what the captions say | `caption_words.py` in the same folder |
| the final video | `timeline.py` (when what plays), `render.py`, `captions.py` (their look), `overlays.py` and `sfx.py` in `engine/video/` |
| a file format | its module in `shared/`, then [the rules above](#4-rules) |
| the name or the place of a file of a reel | `Reel` in `shared/paths.py`, then [C2](contracts.md#c2-where-things-are) |

## 7. Decisions

| Decision | Reason |
|---|---|
| One uv project with three packages (`engine`, `server`, `shared`) | They are always installed together. There is one list of dependencies, one lock file and one environment |
| The packages are in the root folder, without `src/` | The name of a folder is the name in an import. uv always installs the packages, so `src/` has no benefit |
| The server uses only the standard library | It has one user on one computer. A web framework has no benefit |
| A job is a separate program | An error or a stop of a job does not stop the page |
| The built page is not in git (`server/dist/`) | It is made from the source. The workflow builds it one time, tests it and puts it in the zip file of the release, thus users do not need Node |
| The start scripts install all with uv | Users do not need to install Python. The versions are the same on each computer |

## 8. Known limits and next steps

- The accuracy of the takes was measured on two recordings, and Claude wrote the correct answers. A person must do this again.
  See [accuracy](../engine/README.md#accuracy).
- The cuts and the framing were measured, but not judged. A person must look at some reels and say which cuts are wrong.
- The app selects one take for a full scene. The data for a selection of each sentence is in `analysis.json` (`segments`).
- Remarks in a different language than the video are not understood. The second speech model can do this.
- The editor cannot replace the picture with a different video (B-roll).
- The app does not find free space in the picture. It puts an overlay near the head or in a fixed position.
- Windows 11 can have Smart App Control. The example policy of Microsoft for it stops the editor. Nobody tested the editor on a real computer
  with this protection.
- Some functions have more than 100 lines, for example `align` in `match_script.py` and `brief` in `brief.py`. They operate correctly, and a
  split can cause errors. Before you move a part of one to its own function, write a test for that part.
- A reel in `output/` does not become a project. Open it with `reel-ui --analysis output/analysis --edit output/edit`.

## 9. More documents

| Document | Read it when |
|---|---|
| [contracts.md](contracts.md) | you change a file, a command or an address that two parts use |
| [ux.md](ux.md) | you change a step, a text or an error message of the page |
| [design.md](design.md) | you change the look of the page |
| [OVERLAYS.md](../engine/video/OVERLAYS.md), [SFX.md](../engine/video/SFX.md) | you write overlays or sound effects by hand |
