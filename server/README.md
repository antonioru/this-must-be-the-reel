# server: the local server of the page

It serves a local web page that turns a raw recording into a finished reel in four steps: Upload, Scenes, Creative, Export. The page is
made for people who have never edited a video: the video is always in view, one button leads on, and what they want changed they tell Claude
in their own words, in the conversation beside it. [ux.md](../docs/ux.md) says what is on it and why, [design.md](../docs/design.md) how it
looks, and [its README](../ui/README.md) how it is built.

The server is a friendly layer over the [engine](../engine/README.md), which does all the work on the video:
- it shows what the analysis found (a reel's `projects/<reel>/analysis/`), which it only reads;
- it changes the edit (`edit/`): `cut.json`, `shots.json`, `color.json`, `sound.json`, `overlays.json` and `sfx.json`. That folder is all
  `reel render` reads;
- it runs the engine's commands, and never touches a recording but to read it.

It is a small Python program (standard library only, plus [`shared`](../shared/README.md)). Command: `reel-ui`, or `python -m server`;
[`start.sh`](../start.sh), on Windows [`start.ps1`](../start.ps1), sets up what it needs and runs it. When this computer has no ffmpeg, it
fetches one before it opens (`install_ffmpeg.py`).

## Run

From the repository root:

```bash
./start.sh                                     # every reel of projects/, at http://127.0.0.1:8765/; the first time it sets up .venv
uv run reel-ui --port 8766 --no-browser        # the same without the set-up; both take these options
uv run reel-ui --analysis output/analysis --edit output/edit    # one edit in folders of your own: its scenes and its 4K export
uv run pytest tests/server                     # the server's tests, with stand-ins for the engine and for Claude
```

Started again while it runs, it opens the one that is there. Ctrl+C stops the server, and the job it runs with it. Restart it after
updating the code: a running server keeps the code it started with. `REEL_HOME` puts the reels, the uploads and the library into one other
folder, as the plugin does; `REEL_PROJECTS_DIR`, `REEL_INPUT_DIR` and `REEL_LIBRARY_DIR` put each of them elsewhere.

The page has to be built once: [how](../ui/README.md#run).

## What you can do

- **Upload.** Drop a video (MOV, MP4, M4V, MKV) and, if there is one, the text it was read from (.md, .txt, .srt, .vtt, or pasted). They are
  copied into `input/<the video's name>/`. *Analyze scenes* makes the reel's project and runs `reel analyze`; the first time it fetches the models
  before (0.7 GB). It goes on when the page is left, and the scenes open when it is done. Without a text the captions are written from what is
  said, and a wrong word can be corrected here or by telling Claude: either analyses again, and keeps what was chosen.
- **Scenes.** Play the video as it will be, or one cut, or any take. Move a scene's start and end by quarters of a second, use another take, leave a
  scene out and put it back. *Color*: six looks and eight sliders (what each does is in the [engine README](../engine/README.md#colour-correction)).
  *Smoothness*: how strong the close-ups and slow zooms are, and how long the pauses. The voice's EQ, gate and compressor are the analysis's own
  ([`sound.json`](../engine/README.md#sound)); Claude can change them.
- **Creative.** *Analyze* runs `reel creative run`, and [Claude](#claude-and-the-page) makes the ideas, in the style chosen above it for the icons:
  hand-drawn or 8-bit. *More ideas* runs it again, in the same style or another. Every idea can be played in place, kept, removed and put back;
  the sounds go with their pictures. Claude [finds logos and memes on the web](../engine/README.md#logos-and-memes-from-the-web). One that it did not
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
the plugin's [skill](../skills/open/SKILL.md):

| | |
|---|---|
| `tell look` | what the user has in front of them, how the video stands, what can be changed there, and what the page wants now |
| `tell wish` | does what is in `wish.json`: `change`, `find`, `take`, `article`, `cover` and the others of [`reel ask`](../engine/README.md#asking-for-a-change), and three of the server's own: `video` (a new one, by its path), `start` (an export or new ideas) and `leave` (why a news link is not shown) |
| `tell ideas` | the same for the helper that makes a reel's ideas, from `ideas.json`, while [the run](../engine/README.md#the-creative-analysis) waits for them |
| `tell wait` | is held until the page wants something, and ends with what. Claude runs it in the background, and its end wakes the conversation: that is how a button reaches Claude |

The two files are in `~/.this-must-be-the-reel/`, and go with the command. Claude writes a file, and no long argument, as Claude Code lets a skill's
command run without a question only when it is one plain line.

**The page's side** is one request that is held (`/api/page`, `ui/src/claude.ts`), until there is something to do: `look` (save what is open and say what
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
- The words that Claude reads are in `claude.py`, in `claude_*.py` and `ideas.py` of `engine/creative/`, and those of the skill in `SKILL.md`. No test needs a Claude:
  `test_claude.py` plays both sides.

## Saving

Everything saves by itself, a moment after the last change, and the page says "Saved". The server checks all of it before writing anything:
- **the takes and speeds** with `shared.select` against `scenes.json`: one pick per scene, only that scene's takes, speeds from 1 to `max_speed`. The
  same cut as the saved one is not written again: what was checked on it still holds. *Next: creative* is the user's yes to the scenes: it opens the
  Creative and Export steps (`scenes_saved_at` in `project.json`);
- **the cuts, the framing, the smoothness and the captions spelled the user's own way** with `shared.Shots`, and by applying them (`shots.json`, see
  [Your own cuts](../engine/README.md#your-own-cuts)). The server then works out how every take plays, and the page draws that;
- **the colour and the sound** with `shared.Color` and `shared.Sound`: every value within its range, no unknown names. The sound is saved as
  `by: user`, or as `by: auto` when it is the proposal unchanged: a new analysis replaces an `auto` file and keeps a `user` one;
- **the ideas** (`overlays.json`, `sfx.json`, and `creative/removed.json` for what was removed): an entry that is new or changed is first checked by the
  engine (`reel creative check --candidate`, a few seconds). A save is refused when the files are not the ones the page was showing (`rev`), while a
  job that writes them runs, or when an entry would be lost.

What is refused goes back to how it was, with the reason, and the rest is saved. What is accepted is written with `shared.save`, which never leaves a
half-written file. What happens to the choices when the analysis runs again is in the
[engine README](../engine/README.md#scenes-takes-cuts-framing-and-speed).

## Jobs

`models`, `analyze`, `creative`, `check`, `sfx`, `render` (the preview) and `export` run as processes of their own
(`python -m engine …`), **one at a time on a computer**: a job holds a lock on `projects/.lock` as long as it lives, so that a
second server, or the next one after a crash, never runs two. Another start is refused, with what is running.
- What a job says goes to `<reel>/jobs/<kind>.log`, how it stands to `<kind>.json`. The page asks once a second; the step, the
  count and the last remark are read from the log.
- Stop ends it with everything it started: it is told to (SIGTERM, so that it cleans up), and killed after 10 s if it does not. Windows cannot tell
  a program: there it is ended at once, and what it leaves is removed when the next one starts.
- If the server ends, so does its job ("interrupted"). If the server is killed outright, the job goes on, and the next server
  shows it and can stop it. If it ends in between, nobody saw how, but its log tells: `done` is the last line of every command that ended well. Without
  that line, the job counts as interrupted.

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
- It runs the engine's commands, ffmpeg and ffprobe, curl to fetch these two when they are missing, on a Mac `open -R`, which shows a file in the
  Finder, and on Windows `taskkill`, which stops a job. Of what the page sends, only the reel's slug, options from fixed lists (`KINDS` in `jobs.py`),
  numbers that were checked and the path of a file that is there reach a command line, never through a shell.
- What Claude asks for (`tell`) is data in a fixed form, checked like what the page sends: it reaches `reel ask` on its standard input, a drawing in it may hold
  shapes and nothing else, and no address in it is opened but those of the user's own news links. Every request under `/api/claude/` is a POST, which another site
  cannot send.
- It writes in `projects/` only, or for one edit in its folder and beside it; the uploads into `input/`, the files you add into `library/`, and what
  it and Claude hand each other into `~/.this-must-be-the-reel/`. Its port, and an ffmpeg that it fetched, are in the folder `REEL_DATA`.

## Layout

```
server/
  __main__.py        command line (`reel-ui`)
  routes.py          HTTP: who may ask, the routes, the page's files, video with byte ranges
  errors.py          what it says when something cannot be done: `RequestError`, and its sentences
  reel_folder.py     a reel as the server knows it (`Place`)
  projects.py        the reels: the list, how each step stands, uploads, the script, a new reel
  edit.py            the edit: the takes, what the user cut and framed, the colour and the sound, checked and saved
  jobs.py            the engine's commands in the background
  claude.py          between the page and the Claude of the conversation: what each wants of the other
  tell.py            `start.sh … tell WORD`, Claude's command: it asks the running server
  ideas.py           the ideas: what Claude proposed, and what the user decided on it
  library.py         the logos, memes and sounds that the user keeps, and the sounds' licences
  exports.py         the exported videos, what stands open before the next one, and whom to credit
  cover.py           the cover: its settings, its picture, the one Claude proposes
  files.py           files by a name that the page sent, and files that a command made: they are looked at before they are used
  install_ffmpeg.py  finds an ffmpeg on this computer that can do what the app asks, or fetches one
  dist/              the built page: `pnpm build` makes it, git does not have it
  LICENSE-LGPL-2.1.txt   of two files in the built page (NOTICE.md)
```

`tests/server/` has a file for each part, and `fixtures/`: an example of each answer.
