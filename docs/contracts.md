# What the parts share: files, commands and routes

Everything that two parts touch is defined here, once, in numbered sections (C1 to C12). The code names them: "C5" in a comment is the section below.
The texts a user reads are in [ux.md](ux.md) ("Errors", by code). What each part is for is in [project-architecture.md](project-architecture.md).

The page has no chat, and the app starts no Claude: all of that is done by the Claude of the conversation that opened the page
([how](../server/README.md#claude-and-the-page)).

## C1. Rules for all of it

- Every command without `--project` writes the same files with the same content as before there were projects. New files only with `--project`.
- The recording is only read. No command copies, touches or renames it. (`creative run` reads it in place too.)
- `server` never imports `engine`, and the reverse. The server runs the engine as `[sys.executable, "-m", "engine", …]`.
  (The caption font lookup by `find_spec` stays.) What both need is in `shared`.
- JSON files are written with `shared.save` (temporary file, then rename). Models are `extra="forbid"`.
- Python dependencies: none added. Node: `react`, `react-dom`, `vite`, `typescript`, `vitest`, and `@types/react`, `@types/react-dom`
  (types only: TypeScript cannot check React without them; nothing of them ships).
- `engine/creative/skill/` keeps `SKILL.md`, `hand.py`, `hand_examples.py` and `hand_examples.png` together: reels' own scripts
  import `hand.py` from that path, so its calls stay as they are. (Those of older reels have its path of before, `.claude/skills/creative-analysis`.)
  Beside them: `styles.py`, the pen of the 8-bit style, which takes the calls of
  `hand.py`'s, and `style_8-bit.jpg`.

## C2. Where things are

`shared` gives:

```python
ROOT = Path(__file__).resolve().parents[1]                        # the repository
def projects_dir() -> Path: ...   # $REEL_PROJECTS_DIR (tests), else "projects" in $REEL_HOME (the plugin's: Movies/Reels), else in ROOT; absolute
def library_dir() -> Path: ...    # the same, with $REEL_LIBRARY_DIR and "library"
def input_dir() -> Path: ...      # the same, with $REEL_INPUT_DIR and "input"
class Reel: ...                   # where each file of one reel is: reel.cut, reel.report, reel.exports …
```

`--project` runs use `library_dir()`. Runs without it use `library/…`, `input/` and `output/`, relative to the folder they are started in.

`projects_dir()` is made when something is first written there. Folders whose name is no slug are not reels.

```
projects/                        git-ignored
  .lock                          C6
  .jobs/                         state and log of the `models` job, which belongs to no reel
  credits.json                   C9: licences the user set, by library file
  <slug>/                        slug: [a-z0-9]+(-[a-z0-9]+)*, at most 60 characters
    project.json                 C3
    thumb.jpg                    one frame of the recording, 360 px wide
    script.md                    the script, when given or confirmed
    analysis/                    as output/analysis/, plus sounds.json, and script.generated.md
      recording.mp4 recording.json   the ordinary copy of a phone's recording, and what it was made from: only where one was needed
    edit/                        as output/edit/
    creative/
      brief.md storyboard/ memes/   the brief
      make/                      the scripts that made pictures and sounds
      check.json check/<key>.jpg check/<key>-end.jpg     C8
      report.json                C8
      removed.json               C8
      asks.json                  C8, as Claude wrote it
      links.json                 `shared.Links`: the news that the user wants on screen, and why one is not
      history/<stamp>/           overlays.json, sfx.json, report.json as they were before a run replaced them
    jobs/<kind>.json  <kind>.log   C6
    exports/
      reel.mp4 .srt .captions.md               the preview (720×1280): each replaces the last
      reel-4k-<stamp>.mp4 .srt .captions.md .jpg    an export, with its cover; `reel-1080-<stamp>…` the small one
    cover/
      cover.json cover.jpg       `shared.Cover`, and its picture; any .svg or .png here is a sticker for it
```

**The work folder**, `desk_dir()/work-…/`: the helper of Claude makes the ideas there. Its names are in `shared/paths.py`.

| Name | Written by | Content |
|---|---|---|
| `in-use` | `reel creative run` | Nothing. The run holds it until it ends (`os_differences.making`). A folder that nobody holds is from a run that was stopped. |
| `begin.md` | `reel creative run` | What to do. It comes last, when the folder is complete. |
| `sign` | the server | What the last request of the helper was about. |
| `in-<n>.json` | the server | `{summary}`: what the helper hands in. `n` starts at 0. |
| `back-<n>.json` | `reel creative run` | `{text}`: what the check said of it. At the end also `done: true`. |

`<stamp>` is local time, `YYYYMMDD-HHMMSS`. A terminal's `reel render --project P --4k` without `--out` writes `exports/reel-4k.mp4`;
exports are listed by the pattern `reel-(4k|1080)(-<stamp>)?.mp4`.

## C3. `project.json`: `shared.Project`

```python
class Recording(Model):
    path: str            # absolute, resolved
    size_bytes: int
    mtime: float
    duration_s: float
    width: int
    height: int
    fps: float

class Project(Model):
    schema_version: str = SCHEMA_VERSION
    slug: str
    name: str                              # what the page shows; 1 to 80 characters
    made_at: str                           # ISO, UTC
    recording: Recording
    script: Literal["script.md"] | None = None   # None: the analysis writes analysis/script.generated.md and uses it
    language: Language = "en"              # what is spoken in it, one of 25 (ISO 639-1)
    language_sure: bool = False            # the user has said so, when asked: the analysis doubts it no more
    scenes_saved_at: str | None = None     # the last time the page saved the cut: opens Creative and Export

    @classmethod
    def load(cls, folder: Path) -> "Project": ...      # ValueError naming the folder when there is none
    def save(self, folder: Path) -> None: ...
    def problem(self) -> tuple[str, str] | None: ...   # (code, text): recording_moved | recording_changed (size differs), or None
```

- **Not confirmed** means `script is None`. Confirming a generated script is copying its text (changed or not) to `script.md` and setting
  `script`. There is no other flag.
- **Who writes it**: `reel new` creates it; after that only the server changes it (`script`, `language`, `language_sure`, `scenes_saved_at`). Jobs only read it.
- `render` and `analyze` with `--project` call `problem()` first and exit 1 with its text. A changed mtime alone is no problem.
- **Another language than the one chosen**: `analyze` stops after `asr` with the text of `other_language` (ux.md) when it hears that, unless
  `language_sure`. The page then asks, and the answer (PUT `…/language`) sets both.

## C4. Commands

| command | with `--project FOLDER` |
|---|---|
| `reel new --video V [--script F] [--name N] [--language L] [--check]` | new. See below. `L`: English without it |
| `reel download-models [--language L]` | the speech model for `L`: one for English, one for the 24 others; and the models that every video needs |
| `reel analyze` | `--video`, `--script` from the project (`script: null`: none), `--analysis P/analysis`, `--edit P/edit`, sounds to `P/analysis/sounds.json` |
| `reel analyze --no-script` | also without a project: make the script from the recording |
| `reel sfx` | `--edit P/edit`, library `library_dir()/sfx`, sounds `P/analysis/sounds.json` |
| `reel render [--4k \| --1080]` | `--edit P/edit`, `--out P/exports/reel.mp4`, `reel-4k.mp4`, `reel-1080.mp4` |
| `reel cover` | `--edit P/edit`, `--from P/cover/cover.json`, `--out P/cover/cover.jpg`; prints `{"heights": […]}`, of its items |
| `reel evaluate` | `--analysis P/analysis` |
| `reel ask [--work W]` | Claude's requests, JSON on stdin: `[{"do": …}]` → `[{"text": …}]`. `--work`: those of the helper that makes the ideas, in its folder |
| `reel creative brief\|check\|run` | without a project, `brief` and `check` take `--edit`. `run` waits for Claude |

`--project` is a folder path or a slug of `projects_dir()`. An explicit option wins over the project's default. `--4k` and `--1080` exclude each other.

`reel new` prints one JSON object on stdout (logs go to stderr) and exits 0, also when it found problems:

```ts
type RecordingCheck = { ok: boolean; path: string; name: string; problems: { code: string; text: string }[];
  duration_s: number | null; width: number | null; height: number | null; fps: number | null; size_bytes: number | null;
  models: boolean; free_bytes: number; needed_bytes: number }          // --check: writes nothing
type Made = { slug: string; folder: string }                          // without --check; a problem: {ok: false, problems}
```

`ok` is about the recording and the room; `models: false` is separate, and about the models that every video needs: each language has its own answer (C10). `needed_bytes` = 1 GB. Codes: `no_file not_video no_picture no_sound no_ffmpeg
no_room bad_script script_type`.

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

- **Kinds**: `models analyze creative check sfx render export`. `render` is the page's Preview. `sfx` has no button in the page.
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

## C8. The creative files (`shared`)

```python
class Refused(Model):  key: str; name: str; error: str
class ShownEntry(Model): key: str; start: float; end: float; frame: str | None = None; frame_end: str | None = None   # "check/<key>.jpg"
class LeftOutEntry(Model): key: str; name: str; why: str
class Warned(Model):   key: str; text: str                       # "Already used in <reel>."
class Line(Model):     scene: str; start: float; end: float; text: str      # as the brief's lines
class Amount(Model):
    overlays: int; seconds: float; every_s: float | None
    on_screen: float                      # share, 0 to 1
    alone: list[tuple[float, float]]      # stretches of 4 s or more with the presenter alone
class Check(Model):                                              # creative/check.json
    made_at: str
    cut_saved_at: str        # cut.json's saved_at it was made for: another one means it is out of date
    ok: bool                 # nothing refused
    refused: list[Refused]; left_out: list[LeftOutEntry]; warnings: list[Warned]
    overlays: list[ShownEntry]; sounds: list[ShownEntry]          # reel seconds
    lines: list[Line]; amount: Amount

class Ask(Model):      kind: Literal["logo", "meme", "clip", "sound", "screenshot", "other"]; name: str; why: str; words: str | None = None
class Added(Model):    key: str; kind: Literal["overlay", "sound"]; name: str; note: str; made_by: str | None = None  # "make/icons.py"
class Report(Model):                                             # creative/report.json
    made_at: str
    icons: IconStyle = "hand"                     # the style it drew in: "hand" or "8-bit". A failed run writes no report
    minutes: float
    summary: str                                  # Claude's last message
    added: list[Added]; refused: list[Refused]; asks: list[Ask]; warnings: list[str]
    replaced: int; kept: int                      # auto entries it replaced, user entries it left

class Removed(Model):  overlays: list[Overlay] = []; effects: list[SoundEffect] = []   # creative/removed.json (Overlay: the union Overlays holds)
class Link(Model):     url: str; why: str | None = None      # why it is not in the video, as Claude says it
class Links(Model):    links: list[Link] = []                # creative/links.json, 12 at most
```

**Who writes what**: `overlays.json`, `sfx.json`: the server (review), `creative run`, `reel sfx`, one at a time: the server refuses a review save (409 `busy`) while
one of `creative`, `sfx`, `analyze` runs on that project. `check.json`: `creative check` and the check inside `run`. `report.json`, `history/`: `run` only.
`removed.json`, `links.json`: the server only; the brief and `reel ask` read them.

## C9. Licences and used memes

- `projects_dir()/credits.json`: `{"sfx/pop.mp3": {"licence": "none" | "credit" | "own", "text": str}}`. Written by the server. `library/` stays raw.
- **Licence of a sound in a reel**, first that applies: `credits.json` (the user's word); made for the reel (its name is not in the library, and a script of `make/` or the report names it) →
  none needed; the `credit` of `analysis/sounds.json` naming `CC0` → none needed, `CC BY` → that text; else unknown.
- **A meme counts as used** when another project's `edit/overlays.json`, or one of `ROOT/output/edit*/overlays.json`, names `overlays/<stem>.*` or
  `overlays/<stem>-….*` for a file `<stem>` of `library/memes/`. Worked out when asked, stored nowhere: `shared.memes_used(but: Path | None) -> dict[str, list[str]]`
  (library file → where). The brief lists it, the check warns, the page shows it. It cannot know of memes used outside this repository.

## C10. Routes

All JSON, all under `/api/`, on 127.0.0.1. Host check on every request; every method but GET also checks `Origin`. `<p>` is a slug
(checked against its pattern before it is joined to a path). Bodies at most 1 MB, library files 50 MB. Every error is
`{ "error": string, "code": string, "entries"?: Refused[] }` with 400 (bad request), 403 (host, origin, `outside`), 404, 409 (`busy`, `changed_elsewhere`), 413, 500, or 507
(`disk_full`).
`code` is one of ux.md's, or `invalid` with pydantic's text.

| method and path | body → answer |
|---|---|
| GET `/api/projects` | → `{ projects: Card[]; output: boolean; running: Running \| null; languages: Record<string, boolean> }` (`output`: an edit is in `output/edit/`; `languages`: all 25, and whether the speech model for each is on this computer). Its header `Reels-Folder` is the system's number for the folder of the reels: a second start shows the editor that is open only when both have the same. Single mode has none |
| POST `/api/projects` | `{ video: string; name?: string; script?: { name: string; text: string }; language?: string }` → 201 `Card`. Starts nothing |
| GET `/api/projects/<p>` | → `Detail` |
| GET `/api/projects/<p>/thumb.jpg` | image |
| POST `/api/uploads?name=<file>` | the video's raw bytes → 201 `RecordingCheck` (C4): it is in `input/<name>/` now. `no_room`, `not_video`; one that is no good is not kept |
| GET, POST, DELETE `/api/models` | the `models` job → `Job` |
| GET `/api/projects/<p>/jobs` | → `{ jobs: Record<Kind, Job>; running: Running \| null; claude: boolean }` (`claude`: a conversation hears what the page wants of it) |
| POST `/api/projects/<p>/jobs/<kind>` | the options → 202 `Job`; 409 `busy` |
| DELETE `/api/projects/<p>/jobs/<kind>` | → `Job`, once it has ended |
| GET, PUT `/api/projects/<p>/script` | GET → `Script`; PUT `{ text: string }` → `Script`: writes `script.md`, sets `script` |
| PUT `/api/projects/<p>/language` | `{ language: string }` → `Detail`: what the user answered when the analysis asked |
| GET `/api/projects/<p>/scenes` | → `Scenes`: `analysis/scenes.json`, with the user's own shots in the takes |
| GET, PUT `/api/projects/<p>/shots` | the user's own cuts, framing, smoothness and caption spellings → `Shots`; PUT is refused (400) when a scene could not play with them |
| GET `/api/projects/<p>/frame?at=<s>` | a picture of the recording at that second, small |
| POST `/api/page` | the page's: `{ page: string; used: number; said: Said \| null }` → `Told`, what Claude has it do, or `{}`. Held for 25 s. `page` is its own number, `used` when it was last touched, `said` its answer to what it was told before |
| POST `/api/claude/look\|wait\|wish\|ideas` | `start.sh … tell WORD`: for `wish` and `ideas` the file's text → words for Claude to read, as plain text. `wait` is held for 25 s at a time |
| GET, PUT `/api/projects/<p>/links` | → `Links`: the news that the user wants on screen |
| POST `/api/projects/<p>/links/show` | they are wanted in the video now, beside the ideas that are there → `Links` |
| GET, PUT `/api/projects/<p>/cut` | the edit's `cut.json`; PUT also sets `scenes_saved_at`, but for one with `draft: true` (the page saves by itself). A cut equal to the saved one but for `saved_at` is not written again, so that the check stays valid |
| GET, PUT `/api/projects/<p>/color`, `…/sound` | the edit's `color.json` and `sound.json` |
| GET `/api/projects/<p>/sound-level?…` | the gains (dB) that bring the preview to its loudness with these sound settings |
| GET `/api/projects/<p>/video` | the recording, with ranges |
| GET `/api/color/default`, `/api/color/schema`, `/api/color/tables?…`, `/api/sound/schema`, `/api/caption-font` | the house look, the ranges of the settings, what a look does to each level, and the font of the captions |
| GET, PUT `/api/projects/<p>/creative` | → `Creative`; PUT `CreativeSave` → `Creative`; 409 `changed_elsewhere`; 400 `refused` + `entries` |
| GET `/api/projects/<p>/media/<area>/<file>` | `area`: `overlays` `sfx` `check`; one file name, a regular file in that folder |
| GET `/api/library` | → `Library` |
| GET `/api/library/<kind>/<file>` | `kind`: `memes` `logos` `sfx` |
| POST `/api/library/<kind>?name=<file>` | the raw bytes → 201 `LibraryFile`: its kind is told by its content, and a name that is taken gets a number. `library_type`, `too_large` |
| PUT `/api/library/sfx/<file>/credit` | `{ licence: "none" \| "credit" \| "own"; text: string }` → `Library` |
| GET `/api/projects/<p>/exports` | → `Exports` |
| GET `/api/projects/<p>/exports/<file>` | the video, `.srt` or `.jpg`, with ranges; `?download=1` as an attachment |
| POST `/api/projects/<p>/exports/<file>/reveal` | shows it in the Finder (`open -R`) → 204 |
| DELETE `/api/projects/<p>/exports/<file>` | the video, its `.srt`, `.captions.md` and `.jpg` → 204 |
| GET, PUT `/api/projects/<p>/cover` | → `CoverState`; PUT a `Cover`: draws it (seconds, no job), then saves it; 400 with why it cannot be drawn. Also for one edit |
| POST `/api/projects/<p>/cover/auto` | Claude, in the conversation, chooses a moment, a headline and a sticker → `CoverState`, drawn. `plain: true` in it: nobody heard, so it is one with the reel's first words |
| GET `/api/projects/<p>/cover/cover.jpg` | the picture; `?download=1` as an attachment |
| POST `/api/projects/<p>/cover/reveal` | as an export's |
| GET `/api/projects/<p>/cover/stickers/<area>/<file>` | `area`: `overlays` `cover`; an .svg or .png in that folder, sent as `media` is |
| GET `/assets/…`, everything else without `/api` | the built page; unknown paths get `index.html`. No build: the text of `no_page` |

The page does without some of these since it is a wizard: the two schemas, GET `/api/library…`, `…/credit`, `…/cover/stickers…`, DELETE of an export, and the jobs `sfx` and `render`.

Files that came from Claude or the web (`media`, `library`) are sent with `X-Content-Type-Options: nosniff` and `Content-Security-Policy: default-src 'none';
style-src 'unsafe-inline'; sandbox`, so an SVG opened by itself runs nothing. The page shows them in `<img>` and `<audio>` only.

```ts
type Stage = "analysis" | "scenes" | "creative" | "export";
type StageState = { state: "blocked" | "ready" | "running" | "attention" | "done"; note: string };  // note: shown on the card and strip
type Card = { slug: string; name: string; duration_s: number; changed_at: string; problem: { code: string; text: string } | null;
  stages: Record<Stage, StageState> };
type Detail = Card & { single: boolean; script: "given" | "generated" | "none"; language: string; language_sure: boolean; recording: { path: string; width: number; height: number; fps: number };
  summary: { scenes: number; takes: number; left_out: number; analysed_at: string } | null };   // null: no scenes.json, or none that can be read. The page then analyses the reel
type Told = { id: string } & ({ do: "look" } | { do: "reload"; reel: string } | { do: "open"; reel: string; stage: Stage }
  | { do: "make"; reel: string; stage: "scenes" | "creative"; changes: (SceneChange | CreativeChange)[] });      // the changes: in types.ts, as claude_requests.py has them
type Said = { id: string; reel: string | null; stage: Stage | null; about: { at?: number; scene?: string; key?: string }; wrong: string | null };
type Links = { links: { url: string; why: string | null }[]; asked: boolean };   // asked: they are wanted now, and some are not there yet
type Script = { text: string; source: "given" | "generated" | "none" };
type Creative = { rev: string; overlays: Item<Overlay>[]; effects: Item<SoundEffect>[]; removed: { overlays: Item<Overlay>[]; effects: Item<SoundEffect>[] };
  check: Check | null; check_stale: boolean; report: Report | null; seconds: number };   // seconds: the reel's length, 0 without a check
type Item<T> = { key: string; entry: T };
type CreativeSave = { rev: string; overlays: Overlay[]; effects: SoundEffect[]; removed: { overlays: Overlay[]; effects: SoundEffect[] } };
type LibraryFile = { kind: "memes" | "logos" | "sfx"; file: string; used_in: string[]; seconds?: number; volume?: number };
type Library = { files: LibraryFile[] };
type Export = { file: string; size: "4k" | "1080" | "preview"; made_at: string; bytes: number; stale: boolean; srt: string | null; cover: string | null;
  captions: { words: number; heard: number; to_check: { at: number; text: string }[] } | null };   // null: they were not checked
type CoverState = { cover: Cover; made_at: string | null; stale: boolean; heights: number[]; duration: number; stickers: string[] };   // heights: in a PUT's answer
type OpenItem = { code: "not_reviewed" | "script" | "left_out" | "refused" | "check_stale" | "problem"; text: string; stage: Stage };
type Credit = { file: string; licence: "none" | "credit" | "own" | "unknown"; text: string };
type Exports = { open: OpenItem[]; exports: Export[]; preview: Export | null; credits: Credit[]; pictures: string[] };  // pictures: library memes and logos in the reel
```

`Overlay`, `SoundEffect`, `Scenes`, `Cut`, `Color`, `Sound`, `Check`, `Report`, `Refused` in TypeScript mirror the Pydantic models field for field.

Settled: `summary.takes` does not count the left-out ones; `Amount.seconds` is the reel's length; the keys of `memes_used` are plain file names, its values a reel's name or `output/<edit>`;
`tests/server/test_fixtures.py` says which fixture answers which route (`ROUTES`) and has `same_shape(real, example)`, which raises and names the place.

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

A project opens at the first stage that is not `done` and not `blocked`, not counting an Analysis whose only matter is an unconfirmed script; if there is none, at Export.
A request for a stage that is blocked is answered 409 with that reason.

**Single mode**: `reel-ui --analysis A --edit E` serves one pseudo-project, slug `edit`, `single: true`: Scenes works in full;
Export offers 4K only, `reel render --4k --edit E --out <E's parent>/reel-4k.mp4`, log beside it; Analysis and Creative are blocked with "Only for reels made in this
page." Its job state is `<E's parent>/jobs/`. `reel-ui` with neither option serves `projects_dir()`: without the two, the page works on the projects.

## C12. Tests both sides hold to

`tests/server/fixtures/api/<name>.json`: one example answer per route of C10 (written by hand, with nothing private in it). They are the contract in
executable form:
- the server's tests compare the **shape** of each real answer with its fixture (same keys, same JSON types, recursively; `null` matches anything);
- `ui/src/types.test.ts` type-checks the fixtures against `types.ts` (as literals generated from the files: an imported JSON has its strings widened), and the page runs on them with `pnpm mock` (a Vite plugin in
  `ui/mock.ts`, about 40 lines, answering `/api/…` from the fixtures, with `?job=running|failed|done` to try states).

So the page is built and tested without the server, and the server without the page. A change to a fixture is a change to the contract.

No test needs a Claude: `test_claude.py` plays both sides. How tests are written: [python-best-practices.md](python-best-practices.md#11-tests).

## Decided while building

- **`check` with refused entries is a result, not a failure**: `reel creative check --project P` exits 0 and writes `check.json`; with `--edit` it exits 1.
- `reel creative check --edit E` also writes `creative/check.json` beside the edit: a new file next to those it already wrote, and nothing reads it but the page.
- `asks.json` holds the items that have the right format; a bad one is dropped with a warning in the report. What a run replaces, its scripts included, goes to `creative/history/<stamp>/`.
- A frame of `check/` is drawn again too when its picture or an overlapping neighbour changed.
- A wrong path pasted for a recording may come as an error (400 `no_file`, `not_video`, 403 `not_readable`) or as a `RecordingCheck` with `problems`: the page shows both in the same place.
- **A job that ended while the page was not open is still announced**: the job bar shows the newest ended job from the state on disk, until it is dismissed; the page remembers the dismissed one by its kind and start, in `localStorage`.
- The keys on a focused slider: they act when the mouse was used last, not after Tab.
- A script made from the recording needs at least 5 words, else `no_speech`.
- An entry that the last check **refused** is an open item of Export (`refused`): the render would stop on it.
- `check` runs by itself, so the job bar says nothing when it has finished; it does say that one failed.
- Undoing "Add by hand" moves the entry to `removed`: nothing vanishes. A save that the server refuses for an entry of invalid format names it by `name`, with `key: ""`.
- A save during a `check` can leave `check_stale` true when that job ends: the page then checks once more.
