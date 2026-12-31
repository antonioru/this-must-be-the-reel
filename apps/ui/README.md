# ui: the page, and its server

A local web page that turns a raw recording into a finished reel in four steps: Upload, Scenes, Creative, Export. It is made for people
who have never edited a video: the video is always in view, one button leads on, and what they want changed they tell Claude in their
own words, in the conversation beside it. [ux.md](../../roadmap/ux.md) says what is on it and why, [design.md](../../roadmap/design.md) how it looks.

It is a friendly layer over the [pipeline](../pipeline/README.md), which does all the work on the video:
- it shows what the analysis found (a reel's `projects/<reel>/analysis/`), which it only reads;
- it changes the edit (`edit/`): `cut.json`, `shots.json`, `color.json`, `sound.json`, `overlays.json` and `sfx.json`. That folder is all
  `reel render` reads;
- it runs the pipeline's commands, and never touches a recording but to read it.

A small Python server (standard library only, plus [`packages/ir`](../../packages/ir/README.md)) and a page in React, built with Vite, in
`web/`. Command: `reel-ui`, or `python -m reel_ui`; [`start.sh`](../../start.sh), on Windows [`start.ps1`](../../start.ps1), sets up what it needs
and runs it. When this computer has no ffmpeg, it fetches one before it opens (`ffmpeg.py`).

## Run

From the repository root:

```bash
./start.sh                                        # every reel of projects/, at http://127.0.0.1:8765/; the first time it sets up .venv
.venv/bin/reel-ui --port 8766 --no-browser        # the same without the set-up; both take these options
.venv/bin/reel-ui --analysis output/analysis --edit output/edit    # one edit in folders of your own: its scenes and its 4K export
.venv/bin/python apps/ui/tests/test_server.py     # checks: who may ask, uploads, saving the edit, the ports in the page
.venv/bin/python apps/ui/tests/test_jobs.py       # the background jobs, with a stand-in for the pipeline
.venv/bin/python apps/ui/tests/test_projects.py   # the list, a new reel, what may be uploaded, the stages
.venv/bin/python apps/ui/tests/test_claude.py     # between Claude and the page: a look, a wish, the ideas, who hears the page
.venv/bin/python apps/ui/tests/test_fixtures.py   # the example answers against the formats
.venv/bin/python apps/ui/tests/test_review.py     # the ideas, their pictures and sounds, the library, the exports, the credits, the cover
.venv/bin/python apps/ui/tests/test_ffmpeg.py     # fetching ffmpeg: whole, checked and tried, or nothing (a server on this computer)
```

Started again while it runs, it opens the one that is there. Ctrl+C stops the server, and the job it runs with it. Restart it after
updating the code: a running server keeps the code it started with. `REEL_HOME` puts the reels, the uploads and the library into one other
folder, as the plugin does; `REEL_PROJECTS_DIR`, `REEL_INPUT_DIR` and `REEL_LIBRARY_DIR` put each of them elsewhere.

The page is written for a phone first ([design.md](../../roadmap/design.md), "In one hand"); narrow the window to see how it is laid out on one.
A phone itself cannot open it yet: the server answers only on this computer (Security, below).

The built page is in `reel_ui/dist/` and ships with the app, so Node is only needed to change it (22.18 or later, and pnpm). In `apps/ui/web`:

```bash
pnpm install && pnpm build      # after a change: checks the types, and builds into reel_ui/dist/
REEL_UI_PORT=8766 pnpm dev      # the page at http://127.0.0.1:5173/, redrawn as you change it, on the reel-ui running at that port (else 8765)
pnpm mock                       # the page without a server, on the example answers of tests/fixtures/api/ (no video or sound);
                                # /?job=running, failed or done, with &kind=analyze, creative…, sets how its last job stands
pnpm test                       # checks: addresses, changes to the scenes and the ideas, what is sent, the example answers against types.ts,
                                # and of styles.css (look.test.ts) that its colours can be read on all they stand on, that it is
                                # written for a phone first, and that a finger can press what it draws
```

## What you can do

- **Upload.** Drop a video (MOV, MP4, M4V, MKV) and, if there is one, the text it was read from (.md, .txt, .srt, .vtt, or pasted). They are
  copied into `input/<the video's name>/`. *Analyze scenes* makes the reel's project and runs `reel analyze`; the first time it fetches the models
  before (0.7 GB). It goes on when the page is left, and the scenes open when it is done. Without a text the captions are written from what is
  said, and a wrong word can be corrected here or by telling Claude: either analyses again, and keeps what was chosen.
- **Scenes.** Play the video as it will be, or one cut, or any take. Move a scene's start and end by quarters of a second, use another take, leave a
  scene out and put it back. *Color*: six looks and eight sliders (what each does is in the [pipeline README](../pipeline/README.md#colour-correction)).
  *Smoothness*: how strong the close-ups and slow zooms are, and how long the pauses. The voice's EQ, gate and compressor are the analysis's own
  ([`sound.json`](../pipeline/README.md#sound)); Claude can change them.
- **Creative.** *Analyze* runs `reel creative run`, and [Claude](#claude-and-the-page) makes the ideas, in the style chosen above it for the icons:
  hand-drawn or 8-bit. *More ideas* runs it again, in the same style or another. Every idea can be played in place, kept, removed and put back;
  the sounds go with their pictures. Claude [finds logos and memes on the web](../pipeline/README.md#logos-and-memes-from-the-web). One that it did not
  find, it asks for: it is dropped in, goes into `library/`, and into the video.
- **The news**, in the same step: paste the links of the articles that the video speaks about, any number at a time, up to 12. Claude reads each and shows it
  on a split screen at its moment, with the words that matter marked. The page says beside each link where it shows, or why it does not.
- **Export.** *Export video* renders the edit at 2160×3840 (`reel render --4k`) into the reel's `exports/`; each export has the time in its name, so
  that none replaces another. *Generate cover* has Claude choose a moment, a headline and a sticker, and the words can be changed. When Claude does not hear
  the page, there is a plain one (`reel cover --auto`).
- Space plays and pauses, ⌘Z or Ctrl+Z undoes.

## Claude and the page

The page has no chat, and the app starts no Claude. The user writes to the Claude of the conversation that opened the editor, in the pane beside it, and what
the page wants of Claude goes to that one too. A `claude` that the app started would need a sign-in of its own, and could have another account.

**Claude's side** is one command, `start.sh … tell WORD` (`tell.py`), which asks the running server (`claude.py`), and what to do with the answer is in
the plugin's [skill](../../skills/open/SKILL.md):

| | |
|---|---|
| `tell look` | what the user has in front of them, how the video stands, what can be changed there, and what the page wants now |
| `tell wish` | does what is in `wish.json`: `change`, `find`, `take`, `article`, `cover` and the others of [`reel ask`](../pipeline/README.md#asking-for-a-change), and three of the server's own: `video` (a new one, by its path), `start` (an export or new ideas) and `leave` (why a news link is not shown) |
| `tell ideas` | the same for the helper that makes a reel's ideas, from `ideas.json`, while [the run](../pipeline/README.md#the-creative-analysis) waits for them |
| `tell wait` | is held until the page wants something, and ends with what. Claude runs it in the background, and its end wakes the conversation: that is how a button reaches Claude |

The two files are in `~/.this-must-be-the-reel/`, and go with the command. Claude writes a file, and no long argument, as Claude Code lets a skill's
command run without a question only when it is one plain line.

**The page's side** is one request that is held (`/api/page`, `web/src/claude.ts`), until there is something to do: `look` (save what is open and say what
that is), `make` (changes, which it makes just as its own buttons do, so that they are checked, saved and undone alike, and plays the first one), `open`
another reel or step, or `reload`.

- **When nobody listens**, as `tell wait` ran out or the conversation was left, the page says what to write to Claude, with a button to copy it: "Make the ideas
  for my video", "Show my news links in the video", "Make a cover for my video". `tell look` then says what is wanted. The same when the helper has been
  silent for 5 minutes ("How far are the ideas for my video?"): Claude knows whether it still runs, and the page does not.
- **The news links are told once.** Claude may have to ask the user for an article's words, and must not be woken again meanwhile. When it asks for nothing
  more for 150 seconds and a link is still open, the page has its button again.
- **Two installations** on one computer, as the plugin and this repository, each find their own editor: its port is in a file in the folder of what that
  installation has fetched (`REEL_DATA`). An editor that begins to open takes away the file of one that was closed, so `tell` knows closed from not ready yet.
  And it asks only an editor with the same reels: no wish goes to another one that has the port now.
- **Several pages or conversations**: the page that was used last is the one that Claude sees, and the conversation that asked last is the one that hears the page.
- **The ideas take minutes**, so that Claude has a helper make them (the plugin's own agent, `agents/ideas.md`) and stays free for the user. Changes are refused meanwhile, as the run
  puts its own into the same files.
- The words that Claude reads are in `claude.py`, in `ask.py` and in `creative_run.py`, and those of the skill in `SKILL.md`. No test needs a Claude:
  `test_claude.py` plays both sides.

## Saving

Everything saves by itself, a moment after the last change, and the page says "Saved". The server checks all of it before writing anything:
- **the takes and speeds** with `reel_ir.select` against `scenes.json`: one pick per scene, only that scene's takes, speeds from 1 to `max_speed`. The
  same cut as the saved one is not written again: what was checked on it still holds. *Next: creative* is the user's yes to the scenes: it opens the
  Creative and Export steps (`scenes_saved_at` in `project.json`);
- **the cuts, the framing, the smoothness and the captions spelled the user's own way** with `reel_ir.Shots`, and by applying them (`shots.json`, see
  [Your own cuts](../pipeline/README.md#your-own-cuts)). The server then works out how every take plays, and the page draws that;
- **the colour and the sound** with `reel_ir.Color` and `reel_ir.Sound`: every value within its range, no unknown names. The sound is saved as
  `by: user`, or as `by: auto` when it is the proposal unchanged: a new analysis replaces an `auto` file and keeps a `user` one;
- **the ideas** (`overlays.json`, `sfx.json`, and `creative/removed.json` for what was removed): an entry that is new or changed is first checked by the
  pipeline (`reel creative check --candidate`, a few seconds). A save is refused when the files are not the ones the page was showing (`rev`), while a
  job that writes them runs, or when an entry would be lost.

What is refused goes back to how it was, with the reason, and the rest is saved. What is accepted is written with `reel_ir.save`, which never leaves a
half-written file. What happens to the choices when the analysis runs again is in the
[pipeline README](../pipeline/README.md#scenes-takes-cuts-framing-and-speed).

## The preview

It plays each take as planned in `scenes.json`: its clips back to back (long pauses shortened), each
shot with its own crop, zooms easing in as `reel_ir.zoom_at` says. Changes of your own (`shots.json`) are in it as they are in the reel. The crop and the speed-up are done
by the browser (CSS transform, `playbackRate` with pitch kept), so a cut in time can show a brief
stall while the next clip seeks; `reel render` (pipeline) draws the same edit frame-accurately. Two players take turns, so that each
cut in time lands within a frame of the clip's end.

The pictures on top are the ones that the check draws (`reel creative check`, into `creative/check/`), moved as the render moves them:
`web/src/exact/overlays.ts` is a port of `overlays.Drawer`, and a check compares the two. What changed is drawn again by itself, in some seconds.
The sounds are the check's too, at their volume. Only the confetti differs: the same burst, other pieces.

The colour and the skin smoothing are an SVG filter on the video, with the tables the renderer
applies. The server computes them (`/api/color/tables`, from `reel_ir.color_tables` and
`reel_ir.skin_tables`), so the preview and the render can't drift apart. On test ramps in Chromium
the colour matched them within 2 levels of 255 (mean 0.3). The smoothing matched the renderer's on a
test image within 2 levels (mean under 1). On a frame of the recording it took away as much of the
skin's fine texture as the render does: 13% at 0.5 and 17% at 1, against 11% and 17%. The browser
decodes the video itself, so the picture underneath can still differ slightly: judge the final look
on an export.

The captions are SVG text over the video. The page makes their pages from each take's words in
`scenes.json`, over the clips it plays, with a port of the render's rules (`render.placed` and
`captions.pages`, in the pipeline). It draws them as `captions.Painter` does: the same font (Geist
ExtraBold, the pipeline's, at `/api/caption-font`), white with a black outline, sized, placed and faded
in the same way. The test runs the port in node against the pipeline's code on synthetic words and
compares the numbers. On the current edit, the page's 80 pages had the render's text, and started and
ended within 0.1 s of the render's (median 18 ms). The render puts every clip on the frame grid and
the preview doesn't, and each times its captions on its own clock, in step with its own picture. The
browser draws the text itself, so its edges and width can differ by a pixel.

The sound goes through the renderer's own filters, rebuilt in the browser at 48 kHz. The EQ is Web
Audio's biquad filters, which use ffmpeg's formulas. The gate and the compressor are ports of ffmpeg's
`agate` and `acompressor`, AudioWorklets in `web/src/exact/`. On test signals the ports matched ffmpeg's
output within 6e-9 (the gate) and 7e-7 (the compressor), which is float rounding, and the EQ's
response matched the pipeline's within 0.001 dB.
The gain that brings the preview to the reel's loudness comes from the server: `…/sound-level`
measures `voice.wav` through ffmpeg with the same settings, in about half a second after a slider
stops. The preview has no limiter. At the proposal the speech peaks at -2.9 dBFS, so only big boosts
would clip.

Measured in Chromium only. The whole way through the page was also tried in Edge, in Firefox and in
Safari's engine. Safari needs a click before a video may play with sound; the page
handles that on the first click, and starts the sound preview then too. If a browser can't run the
sound preview, the page says so and plays the recording's own sound.

## Jobs

`models`, `analyze`, `creative`, `check`, `sfx`, `render` (the preview) and `export` run as processes of their own
(`python -m reel_pipeline …`), **one at a time on a computer**: a job holds a lock on `projects/.lock` as long as it lives, so that a
second server, or the next one after a crash, never runs two. Another start is refused, with what is running.
- What a job says goes to `<reel>/jobs/<kind>.log`, how it stands to `<kind>.json`. The page asks once a second; the step, the
  count and the last remark are read from the log.
- Stop ends it with everything it started: it is told to (SIGTERM, so that it cleans up), and killed after 10 s if it does not. Windows cannot tell
  a program: there it is ended at once, and what it leaves is removed when the next one starts.
- If the server ends, so does its job ("interrupted"). If the server is killed outright, the job goes on, and the next server
  shows it and can stop it; if it ends in between, it counts as interrupted, as nobody saw how it ended.

## Security

- It listens on 127.0.0.1 only.
- It refuses requests whose `Host` header isn't `127.0.0.1:<port>` or `localhost:<port>`, so a web
  page can't reach it through another name (DNS rebinding). Whatever changes or starts something is also refused with another
  site's `Origin`.
- What it is sent is limited to 1 MB (a file for the library: 50 MB) and must pass the checks above. A video may be as large as the disk has
  room for, with 2 GB to spare; it is written as it comes, under a name made of plain characters, in a new folder of `input/`, and never over
  another file. One that is no video is not kept.
- A picture or sound is served, and a video served, shown in the Finder or deleted, only by its plain name in its own folder, never
  through a link. Pictures and sounds go out with headers that let an SVG opened by itself run nothing.
- A file for the library must be what its name says, by its content; it never replaces one that is there.
- A reel's name in an address is checked (small letters, digits, single dashes) before it becomes a path.
- It runs nothing but the pipeline's commands. Of what the page sends, only the reel's slug, options from fixed lists
  (`OPTIONS` in `jobs.py`) and the path of an existing video file reach a command line, never through a shell.
- What Claude asks for (`tell`) is data in a fixed form, checked like what the page sends: it reaches `reel ask` on its standard input, a drawing in it may hold
  shapes and nothing else, and no address in it is opened but those of the user's own news links. Every request under `/api/claude/` is a POST, which another site
  cannot send.
- It writes in `projects/` only, or for one edit in its folder and beside it; the uploads into `input/`, and the files you add into `library/`.

## Layout

```
reel_ui/
  __main__.py   command line (`reel-ui`)
  server.py     HTTP: who may ask, the routes, the page's files, the scenes and the edit, video with byte ranges
  projects.py   the reels: the list, how each step stands, uploads, the script, a new reel
  jobs.py       the pipeline's commands in the background; the errors' sentences
  claude.py     between the page and the Claude of the conversation: what each wants of the other
  tell.py       `start.sh … tell WORD`, Claude's command: it asks the running server
  review.py     the ideas and their pictures and sounds, the library, the exports, the credits
  cover.py      the cover: its settings, its picture, the one Claude proposes
  dist/         the built page (ships with the app)
web/            the page's source (React, TypeScript, Vite; no other library)
  mock.ts       `pnpm mock`
  src/App.tsx, route.ts, api.ts, jobs.ts    which step, the addresses, the server's routes, the running job
  src/types.ts  what the server answers
  src/screens/  a file for each step: Upload (and the analysis), Scenes, Creative, Export
  src/claude.ts what Claude has the page do: say what is open, make changes, open a step
  src/ui/       what they share: the wizard's frame, the player (Viewer), dialogs, keys, what to write to Claude
  src/scenes/, start/, creative/, export/    each step's own: the changes and their saving, without React; the two dialogs
  src/exact/    what has to match the render or run on time, without React: captions, zooms, overlays, gate, compressor, colour, the players
  src/styles.css    the look, all of it
  src/art/      the page's icons and its sky, written by hand; the wand in each style a reel's icons can have, and draw.py, which draws those
tests/          test_*.py, and fixtures/: an example of each answer
pyproject.toml  dependencies and the `reel-ui` command
```
