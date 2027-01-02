# What the parts share: files, commands and routes

What two parts must agree on, in numbered sections (C1 to C12). The code names them: "C5" in a comment is the section below. The fields are in the code:
those of a file in its model in [`shared/`](../shared/README.md), and those of what the page and the server send each other in
[`types.ts`](../ui/src/types.ts). This document has what they do not say: who writes what, when, and what it means. The texts a user reads are in
[ux.md](ux.md) ("Errors", by code). What each part is for is in [project-architecture.md](project-architecture.md).

The page has no chat, and the app starts no Claude: all of that is done by the Claude of the conversation that opened the page
([how](../server/README.md#claude-and-the-page)).

## C1. Rules for all of it

- The recording is only read. No command changes, moves or renames it. From a phone's recording, the analysis makes an ordinary copy and works on that (C2).
- `server` never imports `engine`, and the reverse. The server runs the engine as `[sys.executable, "-m", "engine", …]`. What both need is in `shared`.
  (The captions' font is the engine's. The server finds its file with `find_spec`, which imports nothing.)
- A file that has a model is written with `shared.save` (temporary file, then rename). Models are `extra="forbid"`.
- `engine/creative/skill/` keeps `SKILL.md`, the pens (`hand.py`, and `styles.py` for 8-bit) and their examples together. A reel's own scripts, in
  `creative/make/`, import the pens from that path, so the calls of the pens stay as they are.

## C2. Where things are

The folders and the names of the files are in [`shared/paths.py`](../shared/paths.py): `projects_dir()`, `library_dir()`, `input_dir()`, `desk_dir()`, and
`Reel` for the files of one reel (`reel.cut`, `reel.report` …). The variables that move a folder are in
[project-architecture.md](project-architecture.md#5-data).

A command with `--project` uses these folders. One without it uses `library/`, `input/` and `output/` in the folder where it is started.
In `projects/`, a folder whose name is no slug is not a reel.

```
projects/                        git-ignored
  .lock                          C6
  .jobs/                         state and log of the `models` job, which belongs to no reel
  credits.json                   C9: licences the user set, by library file
  <slug>/                        slug: [a-z0-9]+(-[a-z0-9]+)*, at most 60 characters
    project.json                 C3
    thumb.jpg                    one frame of the recording, 360 px wide
    frames/<second>.jpg          small pictures of the recording that the page asked for
    script.md                    the script, when given or confirmed
    analysis/                    as output/analysis/, plus sounds.json, and script.generated.md
      recording.mp4 recording.json   the ordinary copy of a phone's recording, and what it was made from: only where one was needed
    edit/                        as output/edit/
    creative/                    C8
      brief.md storyboard/ memes/   the brief
      make/                      what the pictures and sounds were made from: a list `<file>.json` for each, or scripts
      check.json
      check/<key>.jpg <key>-end.jpg   the reel with that entry in place, and with a meme near its end
      check/<key>.png <key>.wav       an icon or a text as it is drawn, a sound as it is heard
      report.json removed.json asks.json links.json
      history/<stamp>/           overlays.json, sfx.json, report.json as they were before a run, and the files that it replaced
    jobs/<kind>.json  <kind>.log   C6
    exports/
      reel.mp4 .srt .captions.md               the preview (720×1280): each replaces the last
      reel-4k-<stamp>.mp4 .srt .captions.md .jpg    an export, with its cover; `reel-1080-<stamp>…` the small one
    cover/
      cover.json cover.jpg       `shared.Cover`, and its picture; any .svg or .png here is a sticker for it
      ideas.json                 Claude's other covers, a list of `Cover`: the button takes the next one
```

`<stamp>` is local time, `YYYYMMDD-HHMMSS`. A terminal's `reel render --project P --4k` without `--out` writes `exports/reel-4k.mp4`;
exports are listed by the pattern `reel-(4k|1080)(-<stamp>)?.mp4`.

**The desk**, `desk_dir()`, is where the Claude of the conversation and the app give each other files. The server empties it when it starts, but for a work
folder that is in use.

| Name | Written by | Content |
|---|---|---|
| `wish.json`, `ideas.json` | Claude | What it asks for. `tell` takes the file away when it sends that |
| `look/` | `reel ask` | The pictures that an answer names |
| `found/`, `pages/` | `reel ask` | What was found on the web, until the reel shows it, and the texts of the articles |
| `port` | the server | Where it listens. With `$REEL_DATA`, the file is in that folder |
| `work-…/` | `reel creative run` | The work folder, below |

**The work folder**, `desk_dir()/work-…/`: the helper of Claude makes the ideas there. Its names are in `shared/paths.py`.

| Name | Written by | Content |
|---|---|---|
| `in-use` | `reel creative run` | Nothing. The run holds it until it ends (`os_differences.making`). A folder that nobody holds is from a run that was stopped. |
| `begin.md` | `reel creative run` | What to do. It comes last, when the folder is complete. |
| `sign` | the server | What the last request of the helper was about. |
| `in-<n>.json` | the server | `{summary}`: what the helper hands in. `n` starts at 0. |
| `back-<n>.json` | `reel creative run` | `{text}`: what the check said of it. At the end also `done: true`. |

## C3. `project.json`: `shared.Project`

- **Not confirmed** means `script is None`: the analysis writes `analysis/script.generated.md` and uses it. Confirming it is copying its text (changed or not)
  to `script.md` and setting `script`. There is no other flag.
- **Who writes it**: `reel new` creates it; after that only the server changes it (`name`, `script`, `language`, `language_sure`, `scenes_saved_at`).
  Jobs only read it.
- `analyze`, `render`, `cover` and `creative run` with `--project` call `problem()` first and exit 1 with its text. A changed mtime alone is no problem.
- **Another language than the one chosen**: `analyze` stops after `asr` with the text of `other_language` (ux.md) when it hears that, unless
  `language_sure`. The page then asks, and the answer (PUT `…/language`) sets both.

## C4. Commands

What a command takes from the project, and what it prints. `reel <command> --help` has all the options.

| command | with `--project P` |
|---|---|
| `reel new --video V [--script F] [--name N] [--language L] [--check]` | it makes the project: see below. `L`: English without it |
| `reel download-models [--language L]` | the speech model for `L`: one for English, one for the 24 others; and the models that every video needs |
| `reel analyze` | `--video`, `--script` from the project (`script: null`: none), `--analysis P/analysis`, `--edit P/edit`, sounds to `P/analysis/sounds.json` |
| `reel analyze --no-script` | also without a project: make the script from the recording |
| `reel sfx` | `--edit P/edit`, library `library_dir()/sfx`, sounds `P/analysis/sounds.json` |
| `reel render [--4k \| --1080]` | `--edit P/edit`, `--out P/exports/reel.mp4`, `reel-4k.mp4`, `reel-1080.mp4` |
| `reel cover` | `--edit P/edit`, `--from P/cover/cover.json`, `--out P/cover/cover.jpg`; prints `{"heights": […]}`, of its items |
| `reel cover --auto` | writes nothing, and prints `{"covers": […]}`: plain ones, with the reel's first words |
| `reel evaluate --truth F` | `--analysis P/analysis` |
| `reel ask [--work W]` | Claude's requests, JSON on stdin: `[{"do": …}]` → `[{"text": …}]`. `--work`: those of the helper that makes the ideas, in its folder |
| `reel creative brief\|check` | without a project, they take `--edit` |
| `reel creative check --candidate F --json --frames none` | checks `{"overlays": […], "effects": […]}` in place of the edit's two files, writes nothing, and prints the `Check` |
| `reel creative run [--icons hand\|8-bit]` | waits for Claude |

`--project` is a folder path or a slug of `projects_dir()`. An explicit option wins over the project's default. `--4k` and `--1080` exclude each other.

`reel new` prints one JSON object on stdout (logs go to stderr) and exits 0, also when it found problems. It is `{slug, folder}`, or `{ok: false, problems}`
when it made nothing. With `--check` it never makes anything, and prints a `RecordingCheck` (`types.ts`):

- `ok` is about the recording, the script and the room. `models: false` is separate, and about the models that every video needs: each language has its own
  answer (C10).
- `needed_bytes` = 1 GB.
- The codes of `problems`: `no_file not_readable not_video no_picture no_sound no_ffmpeg no_room bad_script script_type`.

`reel creative check` exits 0 when it refuses entries: that is a result, in `check.json`. Only without a project and without `--json` it exits 1 then.

**Every engine command** turns SIGTERM into `SystemExit(143)`, so that `finally` and temporary folders are cleaned up when it is stopped.

## C5. Progress lines

Commands log to stderr (`HH:MM:SS LEVEL name: message`). The runner reads four forms of message and nothing else:

| message | example | regular expression, on the message |
|---|---|---|
| a step starts | `step asr 4/7` | `^step ([a-z-]+) (\d+)/(\d+)$` |
| a count within it | `drawn 120 of 1950 frames` | `^(\w[\w ]*?) (\d+) of (\d+) (frames\|seconds\|MB)$` |
| a line for the user | `now drawing a coffee mug` | `^now (.+)$` |
| the command ended well, always its last message | `done` | `^done$` |

A count belongs to the last step before it. At most one count a second, at least one every 5 % of the work.

| kind | steps, in order | counts |
|---|---|---|
| `models` | `speech` `face`, and `person` but for macOS | MB |
| `analyze` | `copy` (a phone's recording only) `probe` `audio` `sound` `asr` `visual` `detect` `report` | `copy` and `asr` seconds, `visual` frames |
| `creative` | `brief` `claude` `check` `finish` | in `claude`, what its last request was about; `now waiting for Claude` until it begins, `now quiet` when it gives no sign for long |
| `check` | `check` | |
| `sfx` | `sfx` | |
| `render`, `export` | `draw` `sound` `captions` | `draw` frames |

A cached stage still logs its step. Steps are logged with and without `--project` (they are log lines, not files).

## C6. Jobs

- **Kinds**: `models analyze creative check sfx render export`. The page has no button for `sfx` and `render`.
- **One at a time on the machine**, also between two servers: the runner holds `projects_dir()/.lock` (`shared.os_differences.take`: `flock`, and on Windows an open file that
  nobody else may write), writes `{"project", "name", "kind", "pid", "started"}` into it and passes the descriptor to the job (`os_differences.start`), then closes
  its own copy. The lock is free when the job's process has ended, whatever happened to the server. Not free: 409 `busy`.
- A job is started by `os_differences.start`, in a group of its own, stdin `/dev/null`, stdout and stderr to `jobs/<kind>.log` (truncated).
- **Stop** (`os_differences.end`): SIGTERM to the process group, SIGKILL after 10 s; on Windows, which cannot ask, `taskkill /T /F`. Never by a pid whose lock is free.
- **Server's end** (Ctrl+C, SIGTERM): it stops the running job, whose state becomes `interrupted`.
- **States**: `idle` (never run) `running` `done` `failed` `stopped` `interrupted`. On disk `jobs/<kind>.json`. When it says `running`, but the
  lock is free or names another job, no server saw the end. Then the job is `done` if the last message of its log is `done` (C5), and `interrupted` if not.
- **Commands and options.** Values only from these lists; anything else is 400.

| kind | command, after `python -m engine` | options in the body |
|---|---|---|
| `models` | `download-models --language L` | `language`: **en**, or any other of `Language` |
| `analyze` | `analyze --project P` | |
| `creative` | `creative run --project P --icons I` | `icons`: **hand** 8-bit (bold: default) |
| `check` | `creative check --project P` | |
| `sfx` | `sfx --project P` | |
| `render` | `render --project P` | |
| `export` | `render --project P --4k --out P/exports/reel-4k-<stamp>.mp4` | `size`: **4k** 1080 |

```ts
type Kind = "models" | "analyze" | "creative" | "check" | "sfx" | "render" | "export";
type JobState = "idle" | "running" | "done" | "failed" | "stopped" | "interrupted";
type Job = { kind: Kind; state: JobState;
  step: { name: string; i: number; n: number } | null;      // the last step started
  progress: number | null;                                  // 0 to 1 WITHIN that step; null when it has no count
  detail: string | null;                                    // the last "now …" line
  started: string | null; ended: string | null;             // ISO
  error: string | null;                                     // failed, interrupted: a sentence
  options: Record<string, string | number>; log: string };  // its last 40 lines
type Running = { project: string; name: string; kind: Kind; started: string };
```

`models` is not about one project: its state and log are in `projects_dir()/.jobs/`, its routes below. `error` of a failed job: the message of the last
`ERROR` line, else the last line, at most 300 characters. In four cases it is a sentence of ux.md:

- `no_ffmpeg`: ffmpeg or ffprobe is not there any more, whatever the log says.
- `disk_full`: the log says `No space left on device`, `[WinError 39]`, `[WinError 112]`, or that ffmpeg ended with the status 228 (on Windows 4294967268),
  its number for the same. Or the start or the end of the job could not be written for this reason.
- `cut_off`: there is no `ERROR` line, and the log is empty, or it ends with a line of C5's form, with `MemoryError` or with `Insufficient memory`. Something
  outside ended the job, or there was no memory left. Lines that start with `[` or a space do not count: ffmpeg and OpenCV write them, ffmpeg also when the
  job is gone.
- `not_readable`: the job could not start, because our own Python or a file in `jobs/` is gone or not allowed. `{name}` is its path.

When the end of a job cannot be written, `<kind>.json` still says `running`. The server knows the end all the same, until the next run. For the next server, it is
a job whose end no server saw.

## C7. The `by` field, and an entry's key

- `_Overlay` has `by: Literal["auto", "user"] = "user"`, as `SoundEffect` has it. An entry without it is the user's.
- **`auto` = proposed and not decided. `user` = kept, or made by hand.** Nothing else means anything about review.
- **Who replaces what**: `reel creative run` replaces the `auto` overlays and the `auto` sounds. `reel sfx` replaces the `auto` sounds.
  Neither ever changes, moves or drops a `user` entry.
- The page sends every field of an entry, defaults written out, as the server's answers have them. Adding a field to an entry's model changes every key: do it only when there is no other way.
- `Keep` sets `user`. Changing an entry sets `user`. `Remove` moves the entry to `removed.json`.
- `shared.entry_key(e) -> str`: the first 12 hex digits of the SHA-1 of `e.model_dump_json(exclude={"by", "note"}, exclude_none=True)`. It names the entry
  in every file and route, and its frames. Two identical entries share a key: a list then acts on the first. The page never computes it.

## C8. The creative files (`shared/creative.py`)

They are in `creative/` of the reel. For an edit without a project, that folder is beside the edit. Times are seconds of the reel.

| file | model | written by |
|---|---|---|
| `check.json` | `Check` | `creative check`, the end of `creative run`, and the server when it saves entries that it had checked |
| `report.json` | `Report` | `creative run`, unless it fails |
| `asks.json` | a list of `Ask` | `creative run`, from what Claude wrote in its work folder. An item that is no `Ask` is left out, with a warning in the report |
| `removed.json` | `Removed` | the server only. The brief, `creative run` and `reel ask` read it |
| `links.json` | `Links` | the server only. `creative run` and `reel ask` read it |
| `history/<stamp>/` | | `creative run`: what it replaced |

- **`overlays.json` and `sfx.json`** have three writers, one at a time: the server (review), `creative run` and `reel sfx`. The server refuses a review save
  (409 `busy`) while one of `creative`, `sfx`, `analyze` runs on that project.
- **A check is out of date** (`check_stale`) with another cut, framing or colour, or when the edit has an entry that it says nothing of. So a save during a
  `check` can leave it out of date when that job ends. The page then starts one more.

## C9. Licences and used memes

- `projects_dir()/credits.json`: `{"sfx/pop.mp3": {"licence": "none" | "credit" | "own", "text": str}}`. Written by the server. `library/` stays raw.
- **Licence of a sound in a reel**, first that applies: `credits.json` (the user's word); made for the reel (its name is not in the library, and a script of `make/` or the report names it) →
  none needed; the `credit` of `analysis/sounds.json` naming `CC0` → none needed, `CC BY` → that text (not `CC BY-NC` or `CC BY-ND`); else unknown.
- **A meme counts as used** when another project's `edit/overlays.json`, or one of `ROOT/output/edit*/overlays.json`, names `overlays/<stem>.*` or
  `overlays/<stem>-….*` for a file `<stem>` of `library/memes/`. Worked out when asked, stored nowhere: `shared.memes_used`. The check warns of it, `reel ask`
  tells Claude, and GET `/api/library` has it in `used_in`. The page does not show it. It cannot know of memes used outside this repository.

## C10. Routes

All JSON, all under `/api/`, on 127.0.0.1. Host check on every request; every method but GET also checks `Origin`. `<p>` is a slug
(checked against its pattern before it is joined to a path). Bodies at most 1 MB, library files 50 MB, a recording as large as the disk has room for.

Every error is an `ApiFailure`: a sentence (`error`), and a `code`, which is one of ux.md's, or `invalid` when the sentence says all. `entries` are the
entries that a save refuses. One of an invalid format has its `name` and `key: ""`. The status is 400 (what was sent is wrong), 403 (host, origin,
`not_readable`), 404, 409 (not now: `busy`, `changed_elsewhere`, `not_analysed`, `scenes_first` …), 413, 500, 501, 502, 503 (`no_ffmpeg`), 504
(`page_silent`, `too_slow`) or 507 (`disk_full`). Three answers mean something more:

- 404 of GET `…/cut`: nothing is picked yet.
- 409 of `/api/page`: this server has one edit only, and the page stops asking.
- 409 of `/api/claude/…`: nothing was done, and `tell` puts the request back into its file.

| method and path | body → answer |
|---|---|
| GET `/api/projects` | → `Projects` (`output`: an edit is in `output/edit/`; `languages`: all 25, and whether the speech model for each is on this computer). Its header `Reels-Folder` is the system's number for the folder of the reels: a second start shows the editor that is open only when both have the same. Single mode has none |
| POST `/api/projects` | `NewProject` → 201 `Card`. Starts nothing |
| GET `/api/projects/<p>` | → `Detail` |
| GET `/api/projects/<p>/thumb.jpg` | image |
| POST `/api/uploads?name=<file>` | the video's raw bytes → 201 `RecordingCheck` (C4): it is in `input/<name>/` now. One that is no good is not kept: what is wrong with it is an error (`no_room`, `not_video`) or in `problems` |
| GET, POST, DELETE `/api/models` | the `models` job → `Job` |
| GET `/api/projects/<p>/jobs` | → `Jobs` (`claude`: a conversation hears what the page wants of it; `news`: the links that Claude is to show now) |
| POST `/api/projects/<p>/jobs/<kind>` | the options → 202 `Job`; 409 `busy` |
| DELETE `/api/projects/<p>/jobs/<kind>` | → `Job`, once it has ended |
| GET, PUT `/api/projects/<p>/script` | GET → `Script`; PUT `{ text }` → `Script`: writes `script.md`, sets `script` |
| PUT `/api/projects/<p>/language` | `{ language }` → `Detail`: what the user answered when the analysis asked |
| GET `/api/projects/<p>/scenes` | → `Scenes`: `analysis/scenes.json`, with the user's own shots in the takes |
| GET, PUT `/api/projects/<p>/shots` | the user's own cuts, framing, smoothness and caption spellings → `Shots`; PUT is refused (400) when a scene could not play with them |
| GET `/api/projects/<p>/frame?at=<s>` | a picture of the recording at that second, small |
| POST `/api/page` | the page's: `{ page, used, said }` → `Told`, what Claude has it do, or `{}`. Held for 25 s. `page` is its own name, one for each tab, `used` when it was last touched, `said` its answer (`Said`) to what it was told before |
| POST `/api/claude/look\|wait\|wish\|ideas` | `start.sh … tell WORD`: `{ since, asked, early }` → `{ text }`, words for Claude to read. `since`: when the command began; `asked`: for `wish` and `ideas`, what is in their file; `early`: there was no editor yet when it began. `wait` is held for 25 s at a time |
| GET, PUT `/api/projects/<p>/links` | → `Links`: the news that the user wants on screen |
| POST `/api/projects/<p>/links/show` | they are wanted in the video now, beside the ideas that are there → `Links` |
| GET, PUT `/api/projects/<p>/cut` | the edit's `cut.json`; PUT `CutSave` → `Cut`. It also sets `scenes_saved_at`, but for one with `draft: true` (the page saves by itself). A cut equal to the saved one but for `saved_at` is not written again, so that the check stays valid |
| GET, PUT `/api/projects/<p>/color`, `…/sound` | the edit's `color.json` and `sound.json` |
| GET `/api/projects/<p>/sound-level?…` | → `SoundLevel`: the gains (dB) that bring the preview to its loudness, with these sound settings and without them |
| GET `/api/projects/<p>/video` | the recording, with ranges |
| GET `/api/color/default`, `/api/color/schema`, `/api/color/tables?…`, `/api/sound/schema`, `/api/caption-font` | the house look, the ranges of the settings, what a look does to each level (`ColorTables`), and the font of the captions |
| GET, PUT `/api/projects/<p>/creative` | → `Creative`; PUT `CreativeSave` → `Creative`; 409 `changed_elsewhere`; 400 `refused` + `entries` |
| GET `/api/projects/<p>/media/<area>/<file>` | `area`: `overlays` `sfx` `check`; one file name, a regular file in that folder |
| GET `/api/library` | → `Library` |
| GET `/api/library/<kind>/<file>` | `kind`: `memes` `logos` `sfx` |
| POST `/api/library/<kind>?name=<file>` | the raw bytes → 201 `LibraryFile`: its kind is told by its content, and a name that is taken gets a number. `library_type`, `too_large` |
| PUT `/api/library/sfx/<file>/credit` | `{ licence, text }` (C9) → `Library` |
| GET `/api/projects/<p>/exports` | → `Exports` |
| GET `/api/projects/<p>/exports/<file>` | the video, `.srt` or `.jpg`, with ranges; `?download=1` as an attachment |
| POST `/api/projects/<p>/exports/<file>/reveal` | shows it in the Finder (`open -R`) → 204. Only on a Mac |
| DELETE `/api/projects/<p>/exports/<file>` | the video, its `.srt`, `.captions.md` and `.jpg` → 204 |
| GET, PUT `/api/projects/<p>/cover` | → `CoverState`; PUT a `Cover`: draws it (seconds, no job), then saves it; 400 with why it cannot be drawn. Also for one edit |
| POST `/api/projects/<p>/cover/auto` | Claude, in the conversation, chooses a moment, a headline and a sticker → `CoverState`, drawn, and `plain`: whether nobody heard, so that it is one with the reel's first words |
| GET `/api/projects/<p>/cover/cover.jpg` | the picture; `?download=1` as an attachment |
| POST `/api/projects/<p>/cover/reveal` | as an export's |
| GET `/api/projects/<p>/cover/stickers/<area>/<file>` | `area`: `overlays` `cover`; an .svg or .png in that folder, sent as `media` is |
| GET `/assets/…`, everything else without `/api` | the built page; unknown paths get `index.html`. No build: the text of `no_page` |

The names of the types are those of `types.ts`. There, `Scenes`, `Cut`, `Shots`, `Color`, `Sound`, `Cover`, `Overlay`, `SoundEffect`, `Check` and `Report` mirror
the Pydantic models of the files field for field.

The page does without some of these since it is a wizard: the two schemas, GET `/api/library…`, `…/credit`, `…/cover/stickers…`, DELETE of an export, and the jobs `sfx` and `render`.

Files that came from Claude or the web (`media`, `library`) are sent with `X-Content-Type-Options: nosniff` and `Content-Security-Policy: default-src 'none';
style-src 'unsafe-inline'; sandbox`, so an SVG opened by itself runs nothing. The page shows pictures in `<img>` only, and plays sounds with Web Audio.

## C11. The stages' states

Worked out by the server from files alone, first row that fits:

| stage | state | when |
|---|---|---|
| any | running | its job (`analyze`; `creative`; `export`) runs on this project |
| analysis | attention | its last job failed, was stopped or interrupted, and is newer than `scenes.json`; or `script` is generated |
| | done | `analysis/scenes.json` exists |
| | ready | otherwise |
| scenes | blocked `not_analysed` | no `scenes.json` |
| | done / ready | `scenes_saved_at` set / not |
| creative | blocked `scenes_first` | `scenes_saved_at` not set |
| | attention | there are `auto` entries ("9 to review"), or the last `creative` job failed |
| | done | a report exists, or any entry |
| | ready | otherwise |
| export | blocked `scenes_first` | `scenes_saved_at` not set |
| | attention | the newest export is older than the newest change of `edit/*.json`; or the last job failed |
| | done / ready | an export exists / none |

The stage that a project opens at is `firstStage` in `ui/src/route.ts`. A request for a stage that is blocked is answered 409 with that reason.

**Single mode**: `reel-ui --analysis A --edit E` serves one pseudo-project, slug `edit`, `single: true`: Scenes works in full;
Export offers 4K only, `reel render --4k --edit E --out <E's parent>/reel-4k.mp4`, log beside it; Analysis and Creative are blocked with "Only for reels made in this
page." Its job state is `<E's parent>/jobs/`. `reel-ui` with neither option serves `projects_dir()`.

## C12. Tests both sides hold to

`tests/server/fixtures/api/<name>.json`: example answers of the routes of C10 (written by hand, with nothing private in them). `ROUTES` in
`tests/server/test_fixtures.py` says which is whose. They are the contract in executable form:

- the server's tests compare the **shape** of each real answer with its example (`same_shape`: same keys, same JSON types, recursively; `null` matches
  anything);
- `ui/src/types.test.ts` checks the examples against `types.ts`, and the page runs on them with `pnpm mock` (`ui/mock.ts`).

So the page is built and tested without the server, and the server without the page. A change to an example is a change to the contract.

No test needs a Claude: `test_claude.py` plays both sides. How tests are written: [python-best-practices.md](python-best-practices.md#11-tests).
