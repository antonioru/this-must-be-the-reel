# shared: file formats and the rules of a cut

What the server and the engine both use: the formats of the files they exchange, as Pydantic models, the rules of a valid cut, the house
look new edits start from, what the colour correction and the skin smoothing do to each pixel, and the filters of the
sound; and a reel made in the page: its project, and what its creative analysis did. Import name `shared`; `schema_version` 3.0.
- 2.0 replaced each take's eye track and the single zoom in `scenes.json` with clips and planned
  shots.
- 3.0 replaced `selection.json` and `timeline.json` with the edit's `cut.json`, and split `output/`
  into the analysis and the edit.

| file | model | written by | read by |
|---|---|---|---|
| `output/analysis/analysis.json` | `Analysis` | engine | engine (evaluate, scenes) |
| `output/analysis/scenes.json` | `Scenes` | engine | server (the takes it offers) |
| `output/edit/cut.json` | `Cut` | engine (automatic choices), server (yours) | `reel render`, server, engine (to keep your choices) |
| `output/edit/shots.json` | `Shots` | server (your cuts, in Scenes), you or an AI agent (engine: an empty one, for a new edit, and one without the edges that no longer fit) | `reel render`, server (for the preview) |
| `output/edit/color.json` | `Color` | engine (the house look, for a new edit), server (the colour you set) | `reel render`, server |
| `output/edit/sound.json` | `Sound` | engine (the proposal), server (the sound you set) | `reel render`, server |
| `output/edit/overlays.json` | `Overlays` | `reel creative run` (its proposals), server (what you keep, change and add), you or an AI agent (engine: an empty one, for a new edit) | `reel render`, server |
| `output/edit/faces.json` | `Faces` | engine | `reel render` (to place the overlays by the head) |
| `output/edit/sfx.json` | `SoundEffects` | `reel creative run` (its proposals), server (what you keep, change and add), you or an AI agent (engine: an empty one, for a new edit) | `reel render`, server |
| `projects/<slug>/project.json` | `Project` | `reel new`, then server | engine (`--project`), server |
| `projects/<slug>/cover/cover.json` | `Cover` | server (the cover you set, or Claude's) | `reel cover`, `reel render` (an export gets its picture), server |
| `projects/<slug>/creative/check.json` | `Check` | `reel creative check` and `run`, server (for ideas that it had checked before it saved them) | server, `reel ask`, `reel creative check` (to draw only what changed) |
| `projects/<slug>/creative/report.json` | `Report` | `reel creative run` | server |
| `projects/<slug>/creative/removed.json` | `Removed` | server | server, `reel creative brief` and `run`, `reel ask` |
| `projects/<slug>/creative/asks.json` | a list of `Ask` | Claude, in `reel creative run` | `reel creative run` (into the report) |
| `projects/<slug>/creative/links.json` | `Links` | server (the news links that the user pasted, and why one is not shown) | server, `reel creative run`, `reel ask` |
| `shared/defaults/color.json` | `Color` | you, by hand | `house_look()`: the engine (a new edit), server ("default") |

`output/edit/` is the edit: one description of the reel in six files, nothing in them repeated elsewhere. With
what `overlays.json` needs (its pictures, in `overlays/`, and `faces.json`) and `sfx.json` needs (its sounds, in `sfx/`),
they are all `reel render` reads. A project has the same two folders, `analysis/` and `edit/`, in its own.

What the server writes and reads, it does for the page. `projects/credits.json`, the licences you set for the library's sounds before version 0.2.0, is the server's alone (`Licences` in `server/library.py`).

Conventions:
- Times are seconds from the start of the source; frames are source frame indices.
- Index ranges are inclusive (first, last).
- Nothing is discarded: every spoken word, every take (false starts included) and every boundary
  is kept with the evidence behind it, so later stages can revisit any decision.
- Unknown fields are rejected.

What each field of `analysis.json` holds is in the [engine README](../engine/README.md#outputs).

## scenes.json

Every scene in script order. A scene is a passage of the script as it was attempted in the
recording. For each:
- the script text, and flags such as "close call" or "every complete take adds 'the'";
- `takes`: the usable attempts, in recording order;
- `excluded`: false starts and attempts abandoned partway, each with its `reason`; they can still
  be picked;
- `auto`: the automatic pick.

Each take has:
- the source `start`/`end` that plays for the scene (part of the take if it runs on into the
  next scene);
- what was recognised, coverage, wording fidelity, score, rank and flags;
- `clips`: the source spans that play, in order: the take with its long pauses shortened, each cut
  in time falling in silence;
- `shots`: where the picture cuts, in source time over the clips, each with:
  - `cut`, how it starts: `start` (the take's first shot), `pause` (after a shortened pause),
    `split` (a reframe inside a phrase) or `beat` (a punch-in on a stressed word);
  - `level`: `medium`, `close`, `tight` or `ecu`, the face's size on screen;
  - `crop`: `zoom` and centre `x`, `y` as fractions of the source; the window is the largest one of
    the output's aspect ratio, divided by `zoom`. It holds still for the whole shot;
  - `crop_end` and `zoom_from` on a digital zoom: from `zoom_from` to the shot's end, the window
    goes from `crop` to `crop_end`, easing in (`shared.zoom_at`);
- `words`: what it says, for the captions: each word's `text` as the script spells it (as heard when
  it was said off the script), its `start` and `end` on the voice, and `heard`, what the
  transcription heard when it heard another word;
- `pace`: syllables per second of the clips, at 1x;
- `speed`: its automatic playback speed, from 1 to `max_speed`.

For the whole recording:
- `output`: width and height of the edit (720x1280, as the reference reels);
- `eye_target`: where a shot's crop puts the eyes, as a fraction of the screen;
- `pace_target`: the pace the automatic speeds aim at;
- `max_speed`: the fastest playback allowed, inclusive.

It also holds the analysis's sound proposal (`sound`): what a new edit's `sound.json` starts as,
and what a saved one is compared with, to tell whose it is (`by`).

How the engine works these out is in the [engine README](../engine/README.md#scenes-takes-cuts-framing-and-speed).

## cut.json

The cut of the reel: one entry per scene, in scene order, each with:
- `scene`, `take`, and the take's `start` and `end` as the analysis found it, so a new analysis can
  recognise it;
- `by`: `auto` if the take is the scene's automatic pick, otherwise `user`;
- `speed`, and `speed_by`: `auto` if it is the take's automatic speed, otherwise `user`;
- `shots`: what plays, in order, as in `scenes.json` (`start`, `end`, `cut`, `level`, `crop`,
  `crop_end`, `zoom_from`). Shots whose source spans touch play as one clip; between two clips, time
  is cut (a long pause shortened);
- `words`: the take's words for the captions, as in `scenes.json`; the render keeps those its shots
  play.

For the whole reel: the `source` recording, the `output` width and height, when the analysis the
takes come from was made (`analysed_at`) and when the cut was saved (`saved_at`).

The shots and the words are copied from the picked take in `scenes.json` by `select`, at every save
and every new analysis. They are automatic: a hand edit of either is replaced then. A cut or a shot of
your own goes in `shots.json`, and a wrong caption is corrected in the script, or, where the script has no word for it, respelled in `shots.json` (see the
[engine README](../engine/README.md#captions)).

## shots.json

What you cut out and framed yourself, in `output/edit/`. `Shots.cuts` is a list of stretches of the recording, each with
its `start` and `end`, that the reel leaves out. `Shots.shots` is a list of shots with the fields they have in
`scenes.json`; each shows from its `start` to its `end` in place of what is planned there. `Shots.edges` says from where to where a
take plays, `Shots.keeps` which parts of its shortened pauses play after all, `Shots.smoothness` how calm the whole reel is, and
`Shots.spelled` how captions read that were heard wrong and that the script has no word for (`respelled`). The page
writes them; another take never changes them, and a new analysis only the edges. `with_own_shots(cut, reel.shots)` applies all of it to a cut, or to every take of a `Scenes`, its `clips` and `words` too: read
either through it to get what the reel plays. The rules, with examples, are in the engine README:
[cuts](../engine/README.md#your-own-cuts), [shots](../engine/README.md#your-own-shots),
[captions](../engine/README.md#captions).

## color.json

The colour correction of the reel: `exposure`, `contrast`, `highlights`, `shadows`, `temperature`,
`tint` and `saturation`, and its skin smoothing, `smoothing`, each within its range
(`Color.model_json_schema()`). The defaults, every value
at 0 and saturation at 1, mean no correction. A new
edit starts with the house look instead: `house_look()` reads `shared/defaults/color.json` (see
the [engine README](../engine/README.md#the-house-look)).

`color_tables(color)` says what the correction does: for each of R, G and B, the value each 8-bit
level becomes, then a 3×3 matrix. The renderer and the page's preview both use it. The steps are
explained in the [engine README](../engine/README.md#colour-correction).

`skin_tables(color)` says what the skin smoothing does, before the correction: how much of each
level of detail (the frame minus its blur) goes, and the row that turns the blurred frame's R, G and
B into how much of it is skin. The blur, `SKIN_BLUR`, is a share of the source's width. The server
and the engine both use these too; the [engine README](../engine/README.md#skin-smoothing) explains them.

## sound.json

The sound of the reel, in `output/edit/`: `highpass`, a low shelf
(`low_freq`, `low_gain`), a peaking band (`mid_freq`, `mid_gain`, `mid_q`), a high shelf
(`high_freq`, `high_gain`), a gate (`gate_threshold`, `gate_range`), a compressor (`threshold`,
`ratio`, `attack`, `release`) and the reel's
`loudness`. Each is within its range (`Sound.model_json_schema()`). `by` says whose it is: `auto`, the analysis's proposal, or `user`, changed
in the page. The defaults change nothing but the level.

`sound_filters(sound)` is the ffmpeg filter chain of the EQ, the gate (its slope and timing: `GATE`)
and the compressor; the renderer and the
page's level measure both use it. What the values do, and how the proposal is made, is in the
[engine README](../engine/README.md#sound).

## overlays.json

The icons, texts and memes over the talking head, in `output/edit/`, drawn in their order over the picture and under
the captions. `Overlays.overlays` is a list of `Icon` (an SVG or PNG, with or without confetti), `Text` (a string) and
`Meme` (an animated GIF or a still PNG), told apart by `type`. All say when they appear, as words are said (`words`, `nth`,
`event`) or at a second of the recording (`at`), and until when (`until`: a cut, the end of the scene or other words; or
`dur`, in seconds): the model refuses neither or both of a pair, but for `dur`, 2 s by default. They say how they come in (`enter`, `side`,
`enter_dur`: an overlay cannot have no entrance) and how they go (`exit_dur`). `by` says whether anybody decided on it: `auto`,
proposed and not decided, or `user`, kept or made by hand (the default, so also every entry written before the field was
there). An icon or a text says where by the
presenter's head (`position`, `offset`) or along a `path` of its own, and how wide (`width`); a meme, which part of the frame it covers (`layout`:
`full-screen`, `top-half` or `centred`), and what shows where its picture is clear (`pattern`: a picture of the edit's `overlays/`, which lies
side by side there and moves, as behind the page of a news article). Every field, with its default and an example, is in
[OVERLAYS.md](../engine/video/OVERLAYS.md#adding-an-overlay).

`shared/library.py` says which file of the user's library an entry means and how it gets into the edit, for the check and for the server alike:
its picture or its sound by its name, and a meme's pattern as `overlays/pattern-<the name of the file in library/patterns/>`.

`faces.json` (`Faces`) is what places them: each face the analysis found, with its time, centre and size, as shares
of the recording's frame. It is measured, not for editing.

## sfx.json

The sound effects over the voice, in `output/edit/`. `SoundEffects.effects` is a list of `SoundEffect`: the sound (`asset`),
when it is heard, for how long (`dur`, `play`), how loud against the voice (`volume`) and its fades. When is said in one of
four ways, `at` (a second of the recording), `overlay`, `words` or `scene`, and which moment of it (`nth`, `event`,
`offset`): the model refuses none, two, or one that makes no sense. `by` says whether anybody decided on it: `auto`, proposed (`reel creative
run` replaces those when it runs again), or `user`. Every field, with its default and examples, is in
[SFX.md](../engine/video/SFX.md#adding-an-effect-by-hand).

## project.json

A reel made in the page, in `projects/<slug>/`: its `name`, its `recording` (`Recording`: the path, and the size and time it had),
its `script`, and when the page last saved the cut (`scenes_saved_at`). `script` is `script.md`, or null while nobody
has given or confirmed one. `Project.load(folder)` and `save(folder)` read and write it. `problem()` says what is
wrong with the recording, as a code and a sentence: `recording_moved`, or `recording_changed` when its size differs.
`PROBLEMS` has the sentences for everything that can be wrong with a recording or a script, by code, as [ux.md](../docs/ux.md) lists them.
`VIDEO_ENDINGS` and `SCRIPT_ENDINGS` are the files that can be one.

`projects_dir()` is `projects/` in the repository, `library_dir()` is `library/` and `input_dir()` is `input/`. With `$REEL_HOME` they are in
that folder. `$REEL_PROJECTS_DIR`, `$REEL_LIBRARY_DIR` and `$REEL_INPUT_DIR` win over both. A folder whose name is not a slug (`SLUG`, at most 60
characters) is not a reel. `desk_dir()`, `~/.this-must-be-the-reel/` or `$REEL_DESK`, is where the editor and the Claude of the conversation hand each
other files. It holds nothing that has to stay.

## The system

`shared.os_differences` has what macOS, Windows and Linux do each in their own way, and the server and the engine both need: a program that is started with all that it starts, and is
ended with it (`start`, `end`, `wait`); a lock that only one program can hold (`take`, `held`); a folder for work that is not done yet, which is held
for as long as that lasts, and which the next one removes when it was left (`making`); and a path that a library written in C can open on Windows (`plain`). `put(part, to)` in `shared` moves a finished file
or folder into place, and waits when Windows has the old file, or one in the folder, open.

## The creative analysis

In `projects/<slug>/creative/`: `Check`, which entries of the edit show and when, which are left out or refused, and how much
they show; `Report`, how the last run went, what it added and what it asks for (`Ask`); `Removed`, the entries turned down; `Links`, the
addresses of the news that the user wants on screen, 12 at most.
Their times are seconds of the reel, not of the recording. They name an entry by `entry_key(entry)`: 12 hex digits that
follow what it shows or plays, but not `by` or `note`, so keeping a proposal does not rename it. Two identical
entries share a key.

`memes_used(but)` lists the library's memes that a reel already uses, by the names of the pictures in every
project's and every `output/edit*/`'s `overlays.json`, but for the reel in the folder `but`.

## Rules

```python
from shared import Scenes, select, save

cut = select(scenes, {"G01": "T02", "G02": "T09"}, {"G02": 1.15})  # picks, and the speeds the user set
save(edit / "cut.json", cut)
```

`select(scenes, picks, speeds)` builds the cut, with each picked take's shots, or raises
`ValueError` saying why not:
- every scene needs exactly one pick, and it must be one of that scene's takes, usable or left out;
- speeds must be for known scenes and from 1 to `max_speed`, checked before rounding to 0.01, so
  1.2 passes and 1.21 or 1.201 don't; a scene without one gets its take's automatic speed.

`save(path, model)` writes a model as JSON through a temporary file, so a crash never leaves a
half-written one. It makes the folder if needed. `exclude_none=True` leaves out the fields that say nothing.
Several threads can save one file at once: the last one stays.
`load(path, Model)` reads such a file again, and fails when there is none; `read(path, Model)` gives an empty model then.

`save_text(path, text)` does the same with a text. For any other file, such as a picture or what ffmpeg makes,
`with writing(path) as part:` gives a hidden file beside it to write: it becomes the file at the end of the block, and
goes when something in it fails.

## Changing a format

The server and the engine both read these models, so a change reaches both: update them together. They keep the
code they started with, so restart them. If old files can no longer be read, bump `SCHEMA_VERSION`.

## Layout

Each module of `shared/` has one format, or a few that belong together: the first lines of [`__init__.py`](__init__.py) list them.
The names that it imports can be imported from `shared` itself.

```
tests/shared/
  test_formats.py          a project and its recording, entry_key, `by`, the memes used, the creative files
  test_library.py          the patterns of the library, and the files that an entry names
  test_selection.py        what select() accepts and refuses, save(), the colour curves, the skin tables, the sound filters
  test_os_differences.py   a program's end with all that it started, the lock, making(), plain()
  test_start.py            the start script of the repository, with stand-ins for uv and curl
tests/made_up.py           makes the files of a reel, for the tests of all packages
tests/as_windows.py        runs a test of any package as if on Windows
```
