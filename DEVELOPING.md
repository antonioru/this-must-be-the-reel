# How it is made

[README.md](README.md) is for the people who use the editor. This file is for those who work on it.

An editor for vertical talking-head videos (Reels, TikTok, Shorts), for people who have never edited one. It comes as a Claude Code plugin.

**From a raw recording to a finished reel in four steps, in a local web page beside the conversation with Claude:**
1. **Upload** a video, and the text it was read from if there is one.
2. **Scenes**: look at the takes that were picked and the cuts between them, and change what is not right, by hand or by telling Claude in the
   conversation.
   Color and smoothness have a dialog each.
3. **Creative**: paste the links of the news that the video is about, and choose how the icons look (hand-drawn or 8-bit). Claude proposes memes,
   icons, animations and sounds, and shows each article on a split screen. All of it is kept, removed or changed one by one.
4. **Export** in 4K, ready to post, and generate the cover.

Underneath, an engine finds every take of every scene and picks one per scene. For every take it plans
the cuts (pauses shortened, punch-ins on stressed words), the framing (static crops at the
reference reels' framing levels, eased push-in zooms), a playback speed and its captions (the script's words, or what was heard, timed on
the voice), and it proposes a sound correction (EQ, gate and compression). The export's captions are checked against a fresh transcription of it.
Every step is also a command. B-roll, video clips that replace the picture, is not built yet; see [Next steps](#next-steps).

## As a Claude Code plugin

This folder is the plugin: `.claude-plugin/` names it, [`SKILL.md`](skills/open/SKILL.md) tells Claude when to use it and how, and [`start.sh`](start.sh)
(on Windows [`start.ps1`](start.ps1)) sets it up the first time and opens the page. It works in Claude Code on macOS, Windows and Linux: in the
desktop app's Code tab, where the page is in the pane beside the conversation, or in a terminal, where it is in the browser. It cannot work on
claude.ai or in the app's normal chat, as the page runs on the user's own computer.

**The Claude of that conversation does all that Claude does here**: the ideas, the cover, the changes that the user asks for. The app starts no Claude,
as a `claude` that it starts can be signed in to another account than the app that the user sits in front of, or to none. The conversation asks the
running editor (`start.sh … tell WORD`), and what the page wants of Claude goes the other way: [how](apps/ui/README.md#claude-and-the-page). For the ideas,
which take minutes, it starts a helper, [`agents/ideas.md`](agents/ideas.md), and stays free for the user.

**To release a new version**, raise `version` in `.claude-plugin/plugin.json` and push to `main`. Once the checks have passed, the workflow
(`.github/workflows/checks.yml`) makes the release with the zip that people get. That is all of it: the link in [README.md](README.md) always leads to
the zip of the newest release, and so does [`docs/marketplace.json`](docs/marketplace.json), which GitHub Pages serves for those who install it in a
terminal. People have the new version when they fetch it ([how](README.md#update-it-or-remove-it)). A change without a new number reaches nobody.

- **People upload the zip** to their Claude account, in the app: Claude refuses to install a plugin that a pasted text names, and is right to. The
  [format for that](https://claude.com/docs/plugins/build) has each skill in a folder of its own under `skills/`. The app then loads the plugin into each chat
  of its Code tab. What the start fetches is in `~/.claude/plugins/data/this-must-be-the-reel-inline`, and stays when the plugin is removed. A copy that a
  command installed has its own such folder (`…-effortless`). With both, the app takes the uploaded one.
- **The address of `marketplace.json` is not one on github.com**: Claude Code takes such an address for a git repository, and the installation fails.
- **What stays out of the zip** (the tests, the sources of the page, what is for developers) is in `.gitattributes`.
- **It works without a library.** Claude draws the icons and makes the sounds for each video, and finds the memes and logos on the web:
  those that a video shows are the beginning of a library of their own.
- **What a user has is not in the plugin's folder**, which changes with every update. What the start fetches (Python, the packages, ffmpeg, the
  models) is in the plugin's data folder. What they make is in `Movies/Reels` or `Videos/Reels`, and stays.

To try it as a user has it, install a release in a separate configuration of Claude Code, never this folder itself: Claude Code would read
all of it, your videos too. Then delete `/tmp/try`:

```bash
mkdir -p /tmp/try/plugin && git archive HEAD | tar -x -C /tmp/try/plugin
CLAUDE_CONFIG_DIR=/tmp/try/claude claude plugin install this-must-be-the-reel --marketplace /tmp/try/plugin
REEL_HOME=/tmp/try/reels CLAUDE_CONFIG_DIR=/tmp/try/claude claude
```

## Apps and packages

The repository is a set of standalone apps that share a few packages.

| | what it is | tech | command | docs |
|---|---|---|---|---|
| `apps/pipeline` | analyses a recording (takes, scenes, cuts, framing, speeds, reports), has Claude propose overlays and sounds, and renders the edit | Python | `reel` | [README](apps/pipeline/README.md) |
| `apps/ui` | the page: Upload, Scenes, Creative, Export | Python server + a page in React (Vite) | `reel-ui` | [README](apps/ui/README.md) |
| `packages/ir` | the formats of the files the apps exchange, and the rules of a valid cut | Python (Pydantic) | — | [README](packages/ir/README.md) |
| `packages/defaults` | the house style every new edit starts from: the colour (`color.json`) | JSON | — | [README](packages/defaults/README.md) |

Each reel has a folder of its own, `projects/<reel>/`, with its `analysis/`, `edit/`, `creative/` and `exports/`. The page
works on those, by running the pipeline's commands, and so do the commands with `--project <reel>`. Without `--project`, a
command works on one reel at a time in `output/`, as before there were projects. The files are the same in both:

```
input/         the recordings, and their scripts (.md, .txt, .srt or .vtt; or none). Uploads get a folder each
library/       sfx/: sounds, each named for what it goes with; memes/ and logos/: pictures for the overlays
        │  reel analyze                    apps/pipeline
        ▼
output/analysis/  analysis.json  scenes.json  report/ ...   what the analysis found and the takes it offers
output/sounds.json                                what each sound of library/sfx/ goes with, and how loud to play it
output/edit/      cut.json  shots.json  color.json  sound.json  overlays.json  sfx.json   the edit it starts (colour: packages/defaults)
        │  reel-ui --edit output/edit      apps/ui: reads both, saves only the edit
        ▼
output/edit/      cut.json  shots.json  color.json  sound.json  overlays.json  sfx.json   your takes, speeds, shots, colour, sound, overlays
        │  reel creative run               apps/pipeline: Claude proposes overlays and sounds (from the page, for a project)
        │  reel sfx                        apps/pipeline: proposes sound effects alone (sfx.json), as sounds.json says
        │  reel render                     apps/pipeline: reads only output/edit/
        ▼
output/reel.mp4  reel.srt  reel.captions.md       the reel, its captions as subtitles, their check
output/reel-4k.mp4 (--4k, or Export 4K)           the same at 2160x3840, to post on Instagram and TikTok
output/reel-1080.mp4 (--1080)                     the same at 1080x1920
output/cover/cover.jpg (reel cover, or the page)  the still for its post, as cover/cover.json has it
```

The edit is one description of the reel, split into six files only to keep each easy to read:
- `cut.json`: which take of each scene plays, how fast, each shot's cut and framing (zooms too) and
  the take's words for the captions;
- `shots.json`: what you or Claude changed over what is planned: [where a scene starts and ends, pauses, passages cut
  out](apps/pipeline/README.md#your-own-cuts), [the framing](apps/pipeline/README.md#your-own-shots) and the smoothness. The page's Scenes
  step writes it; a new analysis keeps it;
- `color.json`: the colour correction and the skin smoothing;
- `sound.json`: the EQ, the gate, the compressor and the loudness;
- `overlays.json`: the icons, texts and memes (animated GIFs or still pictures) over the talking head: what shows,
  when, where by the presenter's head or over which part of the frame, and with which entrance. The creative analysis, you or
  another AI agent write it, with no change to the code ([how](apps/pipeline/OVERLAYS.md)). Its pictures are in `overlays/`, and
  `faces.json`, which the analysis measures, says where the head is;
- `sfx.json`: the sound effects over the voice: which sound, when (with an overlay, words or a scene), for how long and
  how loud. `reel sfx` or the creative analysis proposes some, you or an AI agent change them ([how](apps/pipeline/SFX.md)). Its sounds are in
  `sfx/`.

Nothing in it is repeated elsewhere, and nothing else is read to render it. `output/analysis/` is
where the takes come from: the page offers them, and a picked take's shots are copied into
`cut.json`.

The apps never import each other: they share only `packages/` and the files in `projects/` and `output/`, whose
formats are defined in `packages/ir`. The page starts the pipeline as a command.

## Setup

`./start.sh` does all of it, and opens the page. It needs macOS 15 or later, Windows 10 or later, or Linux with `curl`. A Linux without a
desktop, such as a container, also needs what OpenCV asks for: `libGL.so.1`, `libxcb.so.1` and `libgthread-2.0.so.0`. What it fetches the first
time:
- [uv](https://docs.astral.sh/uv/), which sets up the rest, unless 0.11.14 or a later one is on your `PATH`. With it Python 3.13, and the packages
  of `uv.lock` into `.venv`: every app and package here too, in editable mode.
- FFmpeg and ffprobe, unless both are on your `PATH` and can do what the app asks (`brew install ffmpeg` can, Fedora's own cannot).
- Before the first analysis, the models: 0.7 GB. They go into `apps/pipeline/models/`; see the
  [pipeline README](apps/pipeline/README.md#setup).

uv, Python and FFmpeg go into `.data/`, which you can delete. You need besides:
- For what Claude does (the ideas, the cover, changes in your own words): a conversation in Claude Code that has the plugin, and opened the page.
- Only to change the page of `reel-ui`: Node 22.18 or later and [pnpm](https://pnpm.io) (`brew install node pnpm`). The built page is here:
  after a change, `(cd apps/ui/web && pnpm install && pnpm build)`.

To take a newer version of a package, change it in `pyproject.toml`, run `uv lock`, and run the checks below.

It was developed on macOS. On Windows and Linux the checks of `.github/workflows/checks.yml` run it, with every push. Before the first release, it was
also installed, used, updated and removed there as a user does it, with Intel and with ARM chips. Nobody has seen it on a Windows 11 where Smart App
Control is on: Microsoft's example policy for that stops it.

## Run

From this folder, when no other editor is open (they share the port, and `~/.this-must-be-the-reel`, where Claude's requests are):

```bash
./start.sh                                   # the page, at http://127.0.0.1:8765/ (.venv/bin/reel-ui is the same, without the set-up)
./start.sh reel analyze --project rec        # a command, after the set-up when it is needed. On Windows: .\start.ps1 reel …
```

That is all it takes: the page goes from the recording to the export. What it does, the commands do too, but for Claude's part
([how](apps/pipeline/README.md#projects)):

```bash
.venv/bin/reel new --video REC.mov --script SCRIPT.md    # makes projects/rec/; the recording stays where it is (the page copies it into input/)
.venv/bin/reel analyze --project rec
.venv/bin/reel render --project rec --4k     # -> projects/rec/exports/reel-4k.mp4
```

Or one reel at a time, without a project, in `input/` and `output/`:

```bash
.venv/bin/reel analyze                       # input/ must hold one video and one .md script
.venv/bin/reel-ui --analysis output/analysis --edit output/edit    # pick its takes in the browser, and export it at 4K
.venv/bin/reel sfx                           # once it has overlays: sound effects to go with them, from library/sfx/
.venv/bin/reel render                        # the edit (output/edit/) -> output/reel.mp4, its captions in reel.srt
.venv/bin/reel render --4k                   # the same at 2160x3840 -> output/reel-4k.mp4, to post
```

Each run of `reel analyze` is for one recording. Without `--project` it writes into `output/analysis/`, replacing the previous run's
files, and keeps what you saved in `output/edit/`. A new recording is analysed from scratch, even
under the same file name. The edit of the previous one is set aside whole, as
`output/edit.<time>/`, and a new edit starts.

Checks, no media needed, and no Claude (a stand-in takes its place):

```bash
for t in packages/ir/tests/test_*.py apps/*/tests/test_*.py; do .venv/bin/python $t || break; done
.venv/bin/python packages/ir/tests/as_windows.py TEST.py    # one of them as if on Windows: no fcntl, no killpg, no ps …
(cd apps/ui/web && pnpm test)                # the page's own
```

Every other command and option is in the README of its app.

## How this repository is organised

- **`apps/`** holds things you run. Each app is standalone:
  - it has its own `pyproject.toml` (dependencies and command), README and `tests/`;
  - it imports from `packages/`, never from another app;
  - it talks to the other apps only through their commands and the files in `projects/` and `output/`.
- **`packages/`** holds what two or more apps use. Code moves here only when a second app needs
  it, so `packages/ir` is the only code today; `packages/defaults` holds the house style.
- **What differs between macOS, Windows and Linux** is in `packages/ir/reel_ir/system.py`: how to start and stop a program, and how to lock.
  Beside it, only a few lines ask for the system: the fonts, the cover's cut-out and its model, the Finder, the server's port, how a file is put
  in the place of another, and which ffmpeg to fetch.
- **One Python environment.** `.venv` at the root serves every Python app and package, at the versions of `uv.lock`. Each one
  still declares its own third-party dependencies in its `pyproject.toml`. The shared `reel-ir` isn't published, so the apps don't list it:
  the root `pyproject.toml` installs it beside them.
- **Other technologies.** The page of `reel-ui` is the one Node package: `apps/ui/web/`, with its own `package.json`. Its types
  (`src/types.ts`) mirror the `packages/ir` models by hand, and tests on both sides hold them to the same example answers.
  No workspace tooling is set up until there is a second one.
- **Data stays out of the apps.** These folders are at the root, because several apps use them:
  - `input/`: the recordings and their scripts, all of it ignored by git. The page puts each upload into a folder of its own;
  - `library/`: what you collect for this video and the next ones, in a folder for each kind. `library/sfx/` has the
    sounds `reel sfx` chooses from, each named for what it goes with
    ([how](apps/pipeline/SFX.md#the-library)). There is no list to keep: the analysis makes it. `library/memes/` has the
    memes' files as you got them, `library/logos/` the logos, `library/patterns/` the backgrounds of
    [articles](apps/pipeline/OVERLAYS.md#articles); an edit has its own copies, cropped and trimmed;
  - `projects/`: a folder for each reel, all of it ignored by git. The recordings are not in it, but in `input/`, and are needed as long as
    the reel is worked on.
    - To delete a reel, delete its folder: its edit goes with it, the recording stays where it is.
    - Inside one, when no job of it runs, you can delete `exports/`, `jobs/` (how the last jobs went, and their logs),
      `creative/history/` (the proposals of earlier runs; a sound that only one of those made then counts as of unknown licence), and `creative/work/` and `creative/check/`, which are made anew. `analysis/`
      too, but for a script written from the recording (`script.generated.md`), and the scenes need a new analysis.
    - Not `edit/`, `project.json`, `script.md`, `creative/removed.json` (what you turned down) or `creative/make/` (what the pictures were
      drawn with): nothing makes them again. Nor `projects/credits.json`, what you said of the sounds' licences;
  - `output/`: what the commands write without `--project`, all of it ignored by git:
    - `output/analysis/`: what the analysis found: scenes and takes, reports, caches;
    - `output/edit/`: the edit, the only thing the render reads;
    - `output/sounds.json`: what each sound of `library/sfx/` goes with, how loud to play it and where it is from;
    - `output/reel.mp4`, the rendered edit, with its captions as subtitles (`reel.srt`) and their
      check (`reel.captions.md`), and `output/reel-4k.mp4`, the same at 4K.

  `apps/pipeline/models/` belongs to the pipeline alone.

## Next steps

1. **A ground truth made by a person.** What the takes are measured against was written down by an AI, for two recordings of one presenter in one
   room ([Accuracy](apps/pipeline/README.md#accuracy)). With `report/review.html`, a person needs about 10 minutes for a recording.
2. **Hear asides in another language** than the video's with the second speech model (Parakeet TDT 0.6B v3, which the
   other languages use). What a presenter says of a take ("that one was good") could then feed the ranking.
3. **Sentence-level selection**, choosing the best take per sentence instead of per passage, using
   the per-sentence `segments` already in `analysis.json`.
4. **B-roll in the edit**: the video clips and black-background text that replace the picture, described in a file
   of `output/edit/` and drawn by the renderer (`render.py`), as the icons, texts and memes over it are
   (`overlays.json`). Not every FFmpeg has `drawtext` or libass, so text is drawn in Python.
5. **Watch the renders.** The cuts and framing are checked by measurement against the reference
   reels (`apps/pipeline/validation/check_render.py`). A person should judge a few edits for taste
   and say where a cut or a zoom feels wrong.

Not built, and to know about:
- **Nothing looks for free room in the picture.** Overlays are placed by the presenter's head and by fixed layouts; what else is in
  the shot (hands, a screen, a text on the wall) is not detected.
- **For a reel, Claude does not browse the web.** It finds real logos and memes by requests of ours: it gives a few words, and gets pictures from
  Iconify, Wikimedia Commons, Giphy, Tenor and Imgflip ([how](apps/pipeline/README.md#logos-and-memes-from-the-web)). Those sites get the words, and
  nothing of your video. What it does not find, it asks you for. Of the news, it reads the pages that you linked, and no other.
- **What is in `output/` is not turned into a project**: a reel made there stays there, and opens with `--analysis` and `--edit`.

## Layout

```
README.md            for the people who use the editor
docs/                the site that a terminal installs from: marketplace.json, which points to the newest release, and README.md's pictures (readme/)
DEVELOPING.md        this file: the system
.github/workflows/   what runs with every push: the checks on Windows and Linux, and the release of a new version
.claude-plugin/      the plugin: its name and version (plugin.json), the catalogue that offers it from this folder (marketplace.json), its icon
skills/open/         the plugin's skill, SKILL.md: when to use it, how to open the page, and how Claude does what the user and the page want
start.sh, start.ps1  set up what is missing, and open the page
pyproject.toml, uv.lock  every app and package, and the versions of what they need
apps/
  pipeline/          reel: new, analyze, creative, sfx, render, evaluate, download-models
  ui/                reel-ui: the page in four steps, from the upload to the export
packages/
  ir/                reel_ir: file formats and the rules of a cut
  defaults/          the house style new edits start from: color.json
input/               the recordings and their scripts (ignored by git)
library/             what you collect for this video and the next ones
  sfx/               the sounds of the sound effects, each named for what it goes with
  memes/             the memes' GIFs and pictures, as you got them
  logos/             the logos
roadmap/             how the page works (ux.md) and looks (design.md), and the formats and routes the parts share (dev/00-contracts.md)
projects/            a folder for each reel (ignored by git): project.json, script.md, analysis/, edit/, creative/, exports/, jobs/
output/              what the commands write without a project (ignored by git); reel.mp4 is the rendered edit, reel.srt its captions
  analysis/          what the analysis found: scenes and takes, reports, caches
  sounds.json        what each sound of library/sfx/ goes with, as the analysis worked it out
  edit/              the edit: cut.json, shots.json, color.json, sound.json, overlays.json (+ overlays/, faces.json), sfx.json (+ sfx/)
```
