# engine

Analyses a raw talking-head recording against its script, or against one it makes from the recording. It finds every take of every
scene, ranks them, picks one per scene, plans every take's cuts, framing and playback speed,
proposes the voice's EQ, gate and compression, takes the overlays and sounds that Claude proposes for it, and renders the edit into a reel.
- What the analysis finds, the takes the [page](../server/README.md) offers and the reports go into
  `output/analysis/`.
- The edit it starts (the cut, the colour and the sound) goes into `output/edit/`, which is all
  `reel render` reads.
- The video goes into `output/reel.mp4`, and at 4K, to post on Instagram and TikTok, into
  `output/reel-4k.mp4`.
- A reel can have a folder of its own instead of `output/` ([Projects](#projects)).

Python. Command: `reel` (or `python -m engine`). The formats of the files it writes are
defined in [`shared`](../shared/README.md).

**Contents**
- Use it: [Setup](#setup), [Run](#run), [Projects](#projects), [Languages](#languages), [Outputs](#outputs), [Configuration](#configuration)
- Claude's part: [The creative analysis](#the-creative-analysis), [Logos and memes from the web](#logos-and-memes-from-the-web),
  [The news](#the-news), [Asking for a change](#asking-for-a-change)
- The edit: [The script](#the-script), [Scenes](#scenes-takes-cuts-framing-and-speed), [Your own cuts](#your-own-cuts),
  [Your own shots](#your-own-shots)
- The picture and the sound: [Render](#render), [Colour correction](#colour-correction), [Sound](#sound), [Overlays](#overlays),
  [Sound effects](#sound-effects), [Captions](#captions), [Cover](#cover)
- How well it works: [How detection works](#how-detection-works), [Accuracy](#accuracy), [Limitations](#limitations)
- The code: [Layout](#layout)

## Setup

[AGENTS.md](../AGENTS.md#set-up) says how to set it up. In the plugin the commands below go through `start.sh`: write
`start.sh --data DIR reel` in place of `uv run reel`. The page fetches the models before the first analysis. By hand:

```bash
uv run reel download-models
```

They go into `.data/models/`, or into the plugin's data folder. Set `REEL_MODELS_DIR` to keep them elsewhere or share them
between checkouts.
- The [Parakeet TDT 0.6B v2 int8](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8)
  ASR model (660 MB), as it was on 7 November 2026: the app was tested with that one.
- For the other languages, with `--language it` for example, the
  [Parakeet TDT 0.6B v3 int8](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8) in its place (670 MB). It is one
  model for all 24.
- The [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) face
  detector (230 KB).
- Not on macOS: [MODNet](https://huggingface.co/Xenova/modnet) (26 MB), which finds the person for the cover.

FFmpeg and ffprobe must be on your `PATH`; `start.sh` puts the ones that the editor fetched there.

## Run

From the repository root:

```bash
uv run reel new --video REC.mov --script SCRIPT.md   # a reel with a folder of its own (see Projects)
uv run reel analyze                       # input/ must hold one video and one .md script
uv run reel analyze --video REC.mov --script SCRIPT.md   # or name them
uv run reel analyze --script SCRIPT.srt   # also .txt, .srt and .vtt (see The script)
uv run reel analyze --no-script           # no script: made from the recording (see The script)
uv run reel analyze --until asr           # stop after a stage: probe audio sound asr visual detect report
uv run reel analyze --force asr,visual    # recompute cached stages
uv run reel analyze --config my.toml      # override settings (see Configuration)
uv run reel analyze --analysis A --edit E # write somewhere other than output/analysis and output/edit
uv run reel evaluate --truth TRUTH.json                      # see Accuracy
uv run reel sfx                           # propose sound effects for the edit, from library/sfx/ (see Sound effects)
uv run reel render                        # the edit in output/edit/ -> output/reel.mp4
uv run reel render --edit E --out my.mp4  # another edit, another video
uv run reel render --4k                   # the same at 2160x3840 -> output/reel-4k.mp4, to post
uv run reel render --1080                 # the same at 1080x1920 -> output/reel-1080.mp4
uv run reel analyze --project rec         # analyze, sfx, render and evaluate, for a project (see Projects)
uv run reel ask --project rec             # what Claude asks for, from the conversation (see Asking for a change)
uv run python tests/check_render.py       # measure the reel against the references
uv run pytest tests/engine                # the tests: no media needed, and no Claude
```

A run writes into `output/analysis/`: one folder for one recording at a time, so each run replaces
the previous run's files. It starts the edit in `output/edit/` and keeps what you saved there (see
[Outputs](#outputs)).
- Audio extraction, the sound proposal, ASR and visual analysis are cached there and reused until the source file
  (its path, size or modification time) or their settings change. A new recording is analysed
  from scratch, even under the same file name.
- Detection and reports are cheap and always rerun.
- An 8–9 minute recording takes about 1.5 minutes on an M2: ASR ≈ 45 s, visual ≈ 35 s, reports ≈ 25 s,
  sound ≈ 7 s.
- The input video is only ever read.

## Projects

A project is one reel with a folder of its own, so that several can go on side by side:

```bash
uv run reel new --video ~/Movies/REC.mov --script SCRIPT.md --name "First bread"   # makes projects/rec/
uv run reel analyze --project rec     # rec, or the folder's path
uv run reel sfx --project rec
uv run reel render --project rec      # also with --4k or --1080
```

- `reel new` prints one line of JSON: the project's `slug`, from the recording's file name, and its `folder`; or
  `"ok": false` and the `problems` it found, and then it made nothing. `--check` only looks, and makes nothing either
  way. The script is a `.md`, `.txt`, `.srt` or `.vtt`, kept as Markdown (see [The script](#the-script)); the script
  and the name can be left out.
- The folder holds `project.json` ([`shared.Project`](../shared/README.md)), one frame of the recording
  (`thumb.jpg`) and the script (`script.md`). The recording stays where it is and is only read. When it is moved, or is
  another size, the commands say so and stop.
- With `--project`, a command works in that folder instead of `output/`: `analysis/` (with `sounds.json` in it),
  `edit/` and `exports/` (`reel.mp4`, `reel-4k.mp4`, `reel-1080.mp4`). It runs from any folder, and the sounds come from
  the repository's `library/`. An option that names a file or a folder still wins.
- A project has one recording, so its edit stays when only the recording's time changed (a copy that was put back).
- For a project without a script, the analysis makes one from the recording, `analysis/script.generated.md`.
- Projects live in `projects/` at the root of the repository, or in `$REEL_HOME/projects/` when that is set, as the plugin does.
  `REEL_PROJECTS_DIR` puts them elsewhere.

Every command, with a project or without, logs its steps (`step asr 4/7`) and counts (`heard 40 of 512 seconds`), and at
its end `done`, if it ended well. It cleans up when it is stopped with SIGTERM: no ffmpeg and no temporary folder stays,
and it exits with 143.

## The creative analysis

Claude proposes the icons, texts, scenes, memes and sounds of a project whose scenes are picked, by the instructions of
`engine/creative/skill/SKILL.md`. It is the Claude of the conversation that opened the page: no command here starts one, and none needs a
sign-in.

```bash
uv run reel creative run --project rec      # what "Analyze" in the page starts; --icons 8-bit
uv run reel creative brief --project rec    # what Claude starts from; or --edit output/edit, which is the default
uv run reel creative check --project rec    # what the render would say of its proposals, or of yours
```

- `run` makes the brief, lays out a work folder, and **waits**: the server asks the conversation to have a helper do the work
  ([how](../server/README.md#claude-and-the-page)). It checks what comes back, sends back what the check refuses (twice
  at most; what is still refused is left out and listed), and puts the rest in the edit as proposals (`"by": "auto"`).
  They replace the proposals of the run before, which stay in `creative/history/<time>/`. What you kept or made
  (`"by": "user"`) stays as it is, and the cut, framing, colour and voice are not touched. `creative/report.json`
  ([`shared.Report`](../shared/README.md)) says what was added and why, what Claude asked for and which news it left out. While no
  conversation hears the page, and when the helper has been silent for 5 minutes (it can think that long), the page says what to write to Claude. After 25
  minutes of silence, the run gives up, and the edit stays as it was.
- **The helper** is an agent of the plugin, `agents/ideas.md`: it has the conversation's own model, at the effort `high` whatever the conversation is set
  to, and no tools for the web. At the highest effort the same ideas took 27 and 29 minutes, two thirds of it thinking.
- **The work folder** is `~/.this-must-be-the-reel/work-…/` (`REEL_DESK` puts it elsewhere), laid out as this repository is: the skill, the
  brief, the library without its memes, and the edit with only what you kept. The run holds it, and it goes when that ends. `begin.md` in it is all that the
  helper is told. It is in the home folder because Claude Code asks about every file that is written into its own.
- **The helper has no shell of ours.** It writes the entries, and has pictures and sounds made by requests, up to six at a time (`reel ask --work`):
  `find` and `take` for [logos and memes](#logos-and-memes-from-the-web), `draw`, `scene` and `sound` (`make_assets.py`: the skill's own pens, for lists that
  are checked), `article` and `quote` for [the news](#the-news). Nothing that it writes is run as a program, and what comes back is taken as untrusted: only
  plain files of the kinds an edit has.
- **The style of the icons** is hand-drawn, or `--icons 8-bit`. The scenes that Claude makes have it too, and so has what is added later by a wish. The pens
  are in the skill's folder: `hand.py`, and `styles.py`, which takes the same calls and paints them in its own way. Alone, `python styles.py` checks
  them, and `python styles.py pictures` draws its examples (`style_8-bit.jpg`) again. One more is a pen in its `STYLES`, a name in `shared.IconStyle`
  and in the page's `STYLES`, and a line in `SKILL.md`.
- **Logos and memes** it [finds on the web](#logos-and-memes-from-the-web), fresh ones for each video: a meme of the library is refused.
- `brief` writes `creative/` beside the edit: `brief.md` (what the reel says and when, the script, the logos and
  sounds of the library, the names of its memes, which Claude does not use again, what you kept and turned down), `storyboard/` (the reel's
  frames) and `memes/` (pictures of the logos).
- `check` says which entries of `overlays.json` and `sfx.json` the render would refuse, which it would leave out, when each
  one shows and how much they show in all, without rendering. It copies the library files they name into the edit (an
  icon from `library/logos/`, then `memes/`; a meme from `memes/`; a sound from `sfx/`), writes `creative/check.json`
  ([`shared.Check`](../shared/README.md)) and draws the reel with each overlay in place into
  `creative/check/<key>.jpg`, a meme's end too: only the frames that are missing or show something else than now, and all
  of them once the scenes, the framing or the colour changed. When it refuses
  an entry it still exits with 0 for a project or with `--json`; for an edit alone, without `--json`, it exits with 1.
  `--frames none` draws nothing; `--json` prints the check as JSON alone.
- `check --candidate FILE --json --frames none` checks `{"overlays": […], "effects": […]}` in place of the edit's files and
  writes nothing: 1.9 s for the 26 overlays and 8 sounds of the reel measured here, where the first check with its 33
  frames takes 14 s.

### Logos and memes from the web

`web_search.py` finds them, for the ideas and for a wish in the Creative step. `find` takes a few words and shows what
[Iconify](https://iconify.design) and [Wikimedia Commons](https://commons.wikimedia.org) have for a logo, or Giphy, Tenor and Imgflip for a meme: up to
six pictures of each, numbered on one sheet, a meme as three of its frames. `take` gets the picture of a number, whole.

- **Claude gives words and a number, never an address.** It has read your recording and script, and an address could carry out what it has read. The
  addresses are made in `web_search.py`, to those sites alone (`HOSTS`), and no redirect is followed. The sites get the words, and nothing else of yours.
- **Only pictures come in**, known by what is in them, 20 MB at most, under a name that is free. An SVG with a program in it is refused, and so is a
  file that `library/` has already.
- **What the reel shows goes into `library/`** as it came: a logo is there for the next video, and a meme counts as used. The rest is thrown away.
- The memes are read out of the sites' own search pages, as their programs' doors want a key. When a site changes its page, it finds nothing there and
  the others still do; when nothing is found anywhere, Claude asks you for the file.
- A search takes 1 to 3 s.

### The news

The links that the user pasted in the Creative step are in `creative/links.json` ([`shared.Links`](../shared/README.md)), 12 at most. Claude gives each
a place, on a split screen for at least 3 s, or says why it has none, which is written beside the link.

- **Only a link of that list is opened** (`article`), or one that the user wrote in the conversation, which is then on the list. The page is read
  as text, without its scripts, and Claude gets the first 16,000 letters.
- **Many newspapers let no program in**, whatever it calls itself (`web_search.article` tries two honest names, and pretends to be no browser). Claude then opens
  the page itself, in a tab of the pane beside the conversation, and hands the words in: the same request, with the `text` beside the `link`. Where it sees
  no more there (a subscription, a robot check), it does not go round that: it asks the user for the words, or leaves the link with that reason.
- **An article is a quotation.** Its headline, excerpt and marked words must stand on the page, or in the words that were handed in, letter by letter
  (`news_article.py`), or the picture is not made. It is drawn here, as a sheet with the newspaper's name, the date and the marker: no screenshot, and no picture of theirs.
- **Nothing lies over its words.** An icon, a text or a meme that shows while an article does is refused, with its name and its times (`news_article.covered`): Claude
  then takes it out or moves one of the two. Only a user who wants both gets both.
- The entry's note ends with the address, by which the page knows where a link shows.

## Asking for a change

What Claude asks for when the user writes a wish into the conversation (`tell wish`): JSON on stdin, a request or a list, and the answers on stdout.

```bash
echo '[{"do": "change", "step": "scenes", "changes": [{"do": "trim", "scene": "G04", "end": 44.1}]}]' | uv run reel ask --project rec
```

- The requests are `look`, `change`, `find`, `take`, `article` and `cover`. Each answer has a `text`, which Claude reads, and what the page or the server is
  to do with it. An answer that shows pictures puts them into `~/.this-must-be-the-reel/`, and names them.
- It **changes nothing**: the answer to `change` has the changes, checked, and the page makes them as its own buttons do, so
  they are shown, saved and taken back like any other. When one of them cannot be done, none is made, and the text says why.
- `look` is all that Claude knows of the video: the words with their times, the cuts, the settings, what is on screen, what the user has in front of
  them, and what can be changed there.
- **scenes**: `trim` a scene's start or end, bring back a `pause`, `cut` a stretch out, bring it `back`, another `take`, a `speed`, a
  `frame` (how close the picture is), `smoothness`, `color`, `sound`, a wrong `word` in the captions, `undo`. A `word` that the script
  writes is corrected there, and the page analyses again. One that was only heard has no script word to correct: the answer marks it
  `"own": true`, and the page saves it as a spelling of the user's own ([To correct a caption](#captions)).
- **creative**: `change`, `remove`, `keep` or bring `back` what is on the reel, `add` something (an emoji, a picture of the library, a
  drawing of its own, a sound, a meme or a logo that it [finds on the web](#logos-and-memes-from-the-web), [an article](#the-news)), ask the user for a
  `picture` that only they have or that it did not find, `undo`. An icon that it adds comes in with a
  sound: one made for this video before one of the library. Claude names it in the `add` (`"sound"`),
  and the answer has it as an `add` of its own, right after the icon's and on the icon as it is named in the end; with a `picture`, it
  stays in that change until the page has the file.
- An entry of the creative part must pass the render's own check. For a drawing Claude lists shapes and no more: the pen of the reel's style draws
  them, into an SVG or a PNG.

## The script

| given | becomes |
|---|---|
| `.md`, `.markdown` | itself |
| `.txt` | itself: blank lines separate passages, [brackets] are directions, and a line that starts with `#` is no heading |
| `.srt`, `.vtt` | their words: numbers, times, notes, styles and tags go. A gap of 2 s or more, or an empty subtitle, starts a new passage. A line that rolling captions repeat counts once. Their times are not used: they belong to one cut of the recording |

They can be UTF-8 or Windows-1252. Without `--script`, only a Markdown script is looked for in `input/`.

**Without a script** (`--no-script`, or a project that has none), the `detect` stage makes one from the transcript
(`write_script.py`), writes it to `script.generated.md` in the analysis folder, and goes on as with a given one:
1. The transcript is cut into pieces: at its full stops, at pauses of `take_gap_fallback_s`, and wherever the first three words of
   another piece come again, as somebody who breaks off and begins again makes no full stop. Pieces that share 70% of their words
   are one line, said again. In one breath (no pause of 0.5 s after a full stop between them), only if the
   second says all of the first. Two words by themselves ("And then") belong to one line only, as they are in many sentences.
2. An attempt is what was said up to a pause of `take_gap_fallback_s`, or up to a line it has already said.
3. Each line is taken from the last attempt that says it in full, with the next ones that are taken from there too: a paragraph.
   They stand in the order in which they were first said. In full is with 85% of the different words that any other attempt has, in
   a line of up to 7 words with all but one (not the one at the end), and with few of them twice.
4. What reads as a remark ("Okay, one more time.") is left out: up to 15 words by themselves between two pauses, in a recording
   that mostly repeats itself, or beside a longer line that two other attempts say without them. So are words that come back between
   other lines than before ("This one was pretty good."), all of them longer, when another line has come and gone in the meantime:
   who says the video or a part of it once more may come to a line after another one, but goes on as before.
5. Each line stands in the script or in the list of what was left out, with each of its words. So the list has the remarks, and
   each attempt with a word that the one in the script lacks: a slip, a word heard wrongly, or another sentence that is much like
   it. They are directions in the file, the same words once however often they were said:
   `[Left out at 0:56: That was the easy part.]`. A remark stands where it was made, and an attempt beside the passage that says
   the same: before it, if it was said before it.

Correct it before you trust the captions: they are the script's words. Names and punctuation are as heard. Its only [directions] are
the sentences that were left out: take away `[Left out at 0:56:` and the `]`, and the sentence is in the reel. To use your
correction, give the file with `--script`. How good it comes out is under [Accuracy](#without-a-script).

## Languages

A project has one language, `reel new --language it` for example (ISO 639-1); English without it. What depends on it is in `language.py`:

- **English** has a speech model of its own and rules that were tuned on real recordings. Nothing of it changed when the others came: the six reels
  made until then have the same scenes, captions and scripts as before, word for word.
- **The 24 others** share one speech model and one set of rules, made for none of them. Italian has a few more: its numbers in words, its everyday
  words and its pace. They are a **beta**: they were tried with the voices of macOS, and not with a real recording.
- **Doubt.** The analysis stops when the words say that it is another language than the one chosen, and the page asks which one it is. The English
  model is unsure of 1–2% of the words in the English reels, and of 39–84% in 21 talks in other languages. The other model tells English by its
  small words ("the", "and", "you"): 7–15% of all words in English, and none in those talks. The user's answer settles it, as a strong accent sounds
  much the same.

What was tried, on 30 December 2026: a text of 50 words or so with a false start and a line said twice, read by a voice of macOS in 21 of the languages (it
has none for Estonian, Latvian and Maltese), and talks of two minutes in Italian by three voices.

- With the text added, the scenes were right in all but Slovenian, and so were the captions, but for a few words in Danish, Greek, Romanian,
  Slovak and Swedish.
- Without it, the scenes were right too, but the captions show what was heard: numbers in digits, names as they sound ("KPT" for ChatGPT), a full stop
  or a comma at another place, and in Greek some endings of words are missing.
- Slovenian is weak: a part came out in Cyrillic letters, and the last passage was lost.
- A false start of three or four words before a pause stays in, as it does in English.

How well it hears differs a lot. NVIDIA's own figures for the model, in words wrong of 100 (FLEURS, on [its page](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)):
Italian 3, Spanish 3, Portuguese 5, German 5, French 5, Russian 6, Ukrainian 7, Polish 7, Dutch 7, Slovak 9, Czech 11, Romanian 12, Croatian 12, Bulgarian 13,
Finnish 13, Swedish 15, Hungarian 16, Estonian 18, Danish 18, Lithuanian 20, Maltese 20, Greek 21, Latvian 23, Slovenian 24.

The captions of Greek use a font of the computer, as the app's own has no Greek letters.

## Outputs

**`output/edit/`**: the edit. `reel render` reads these files and nothing else. Together they
are one description of the reel, split into six only to keep each easy to read; nothing in them is
repeated elsewhere.

| file | content |
|---|---|
| `cut.json` | which take of each scene plays, how fast, its shots (where the picture cuts and how each shot is framed, zooms included) and its words for the [captions](#captions). Automatic, until you save your own in the page (see [Scenes](#scenes-takes-cuts-framing-and-speed)) |
| `shots.json` | what you or Claude changed over the plan: where scenes start and end, pauses, passages cut out, framing, smoothness, and captions spelled your own way. Empty until then; the page's Scenes step writes it (see [Your own cuts](#your-own-cuts) and [Your own shots](#your-own-shots)) |
| `color.json` | the colour correction and the skin smoothing: the [house look](#the-house-look) until you save your own in the page (see [Colour correction](#colour-correction)) |
| `sound.json` | the sound of the reel (EQ, gate, compressor, loudness): the analysis's proposal, until you save your own in the page (see [Sound](#sound)) |
| `overlays.json`, `overlays/` | the icons, texts and memes over the talking head, and the icons' and memes' pictures: empty until you or an AI agent add some (see [Overlays](#overlays)) |
| `faces.json` | where the presenter's face is in the recording, to place the overlays by. Measured, not for editing |
| `sfx.json`, `sfx/` | the sound effects over the voice, and their sounds: empty until `reel sfx` proposes some, or you or an AI agent add them (see [Sound effects](#sound-effects)) |

Each scene in `cut.json` holds the picked take's shots and words, copied from `scenes.json` when it
is picked. That copy is the only one: the render reads them from `cut.json`, and `scenes.json` is
the menu of takes the page offers.

**`output/sounds.json`**: what each sound of `library/sfx/` goes with, how loud to play it and where it is from. `reel sfx`
chooses from it (see [Sound effects](#sound-effects)). `reel analyze` and `reel sfx` both write it again each time, in about
a second, and keep the entries you changed (`"by": "user"`). An unreadable file is set aside as `sounds.unreadable.json`.

**`output/analysis/`**: what the analysis found. The page reads it; the render never does.

| file | content |
|---|---|
| `analysis.json` | **The result**, Pydantic-validated (`shared.Analysis`, `schema_version` 3.0) |
| `scenes.json` | every scene with its usable takes and the left-out ones apart; each take with its clips, shots (cuts and framing), speed (see [Scenes](#scenes-takes-cuts-framing-and-speed)) and words for the [captions](#captions); and the sound the analysis proposes |
| `script.generated.md` | the script made from the recording, when none was given (see [The script](#the-script)) |
| `voice.wav` | up to 90 s of the recording's speech, in one-second pieces: what the compressor is fitted on, and what the page measures its preview's loudness on |
| `report/takes.csv` | one row per take: times, frames, passage, kind, rank, all metrics, flags, text |
| `report/boundaries.csv` | every boundary of all four kinds with its confidence and evidence |
| `report/timeline.md` | chronological: takes, take boundaries with their reasons, repairs, off-script speech |
| `report/passages.md` | script paragraph → passages → ranked takes, plus the review list |
| `report/sheets/passage_G*.jpg` | each take of a passage at start / 25 / 50 / 75 % / end |
| `report/sheets/boundaries_*.jpg` | each take boundary: last frame before, middle of the gap, first frame after |
| `report/review.html` | the video with a button per take and per boundary: play a take, hear a cut |
| `source.json`, `audio.json`, `voice.json`, `transcript.json`, `visual.json` | cached stage results (probe, audio levels, the sound proposal, ASR words, faces and shots). One that cannot be read, such as one of another version of the app, is made again |
| `recording.mp4`, `recording.json` | the ordinary copy of a phone's recording, and what it was made from. Only when one is needed (see [copy](#how-detection-works)) |
| `audio16k.wav`, `audio_envelope.npy`, `scenedetect_stats.csv` | intermediate data kept for inspection |

What `analysis.json` holds, with times in seconds of the source and frames at the source frame rate:

- **Four kinds of boundary, kept apart**, in `boundaries`:
  - `shot`: a physical camera cut.
  - `take`: a new attempt. Subtypes: `retake`, `next_passage`, `earlier_passage`, `skip_ahead`.
  - `speech`: a pause, or a `repair` / `continuation` kept inside a take.
  - `script`: a sentence or paragraph transition inside a take.

  Each has a confidence, a `needs_review` flag and its raw evidence: pause, script jump, remark,
  camera cut, face shift and motion.
- **`takes`**: each continuous attempt has:
  - its edges twice: the ASR word edges (`asr_start`/`asr_end`) and the edges refined on the audio
    envelope (`start`/`end`);
  - its words, script range and per-sentence segments;
  - its `kind` (`complete` / `partial` / `false_start`), metrics and flags.
- **`groups`**: the passages the presenter actually repeated, which can be a paragraph, two
  paragraphs, or half a sentence. Every take of a passage is a ranked `Candidate` with per-criterion
  scores. Nothing is discarded: the best take is marked, never chosen by deleting others.
- **`alignment`**: every ASR token, labelled `match` / `near` / `sub` / `ins` / `off` against the
  script, with its run and take.
- **`off_script`**: everything said outside the script, such as "Once more, just in case." or
  asides in another language.
- **`review`**: what a human should check.

## Scenes: takes, cuts, framing and speed

`scenes.py` turns `analysis.json` into `scenes.json` and the automatic `cut.json`. The
fields of both files are described in [`shared`](../shared/README.md); this is how
their values are worked out.

A **scene** is a passage of the script as it was attempted in the recording: a paragraph, two
paragraphs, or half a sentence recorded on its own (a take group in `analysis.json`).
- A take is **usable** when it says at least 85% of the scene. If no take does, the incomplete
  ones are usable, and the scene is flagged.
- False starts and attempts abandoned partway are **left out**, each with its reason. They are
  kept, so they can still be picked.
- The **automatic pick** is the usable take that leaves out the fewest words that another take says, and of several such
  takes the top-ranked: what was said goes before a better picture or sound. A small word by itself ("the", but not "not") does
  not count, as the recognition drops one now and then. What a take says twice, as it goes back in itself, counts as left out
  too, but for as much as the top-ranked take says twice. More words that are in no script ("sorry, let me see") than in the
  top-ranked take count as one word left out.

Every take is cut and framed on its own, so whichever take is picked plays exactly as planned. The
targets come from three finished reels, the references, which were measured frame by frame and are not in
this repository; [Accuracy](#the-edit-against-the-reference-reels) sets the result
against them.

**Cutting** (`cuts.py`): what plays, and where the picture cuts.
- **Edges.** A take runs from its first to its last word, moved onto the sound itself: the
  transcript's word times can sit up to ~0.8 s inside the silence around a word. It keeps 0.05 s
  before the first sound and 0.2 s after the last (0.3 s at the end of the edit, so it runs on about
  0.2 s like the references).
- **Pauses.** Every silence of 0.3 s or more inside a take is shortened by cutting out its middle,
  down to 0.14 s inside a sentence, 0.2 s at a sentence end and 0.35 s where the script has "...".
  A cut that would save under 0.12 s is skipped. The cut sits in silence, at least 0.05 s from
  either word, so no word is clipped and the delivery keeps its rhythm. What remains are the take's
  `clips`.
- **Beats.** A word the script stresses gets a punch-in: one in capitals ("NOT", "SAFETY", but not an
  acronym like "AI", which the transcript writes in capitals too, even if it also hears it as "eye"), or the
  first word after a scripted "...". The punch-in is held, never flashed: it runs to the last break of
  the script, or cut, that comes 1 to 3 s later, so it ends on a cut that is there anyway where one is
  near. It is an extreme close-up up to 1.6 s and a tight close-up beyond. Where no break is that
  near, a word in capitals is held for 1 s alone and a word after "..." gets no punch-in. Nor does a
  word that would leave under a second of the take before or after it. Beats are at least 4 s apart.
  The references cut 1 to 5 ECU beats of 0.28-0.64 s per reel. A close-up that short looks like a
  flash, so here a framing is kept for a second or not cut to (`HOLD_S`).
- **Splits.** A stretch longer than 5.5 s is cut into even pieces, at the word boundary nearest to
  each even point, preferring script breaks and pauses. A take that would otherwise be one shot is
  split in two, so it can open wide and end close.
- Picture-only cuts (beats, splits) fall between two words, at the quietest 10 ms.

**Framing** (`framing.py`): the references' framing, not a centred face.
- **A shot's crop never moves.** It is worked out once, from the median of the shot's face samples.
  Its zoom gives the face its level's width, and its position puts the eyes on `eye_target` (52%
  across, 44% down; 41% down in an ECU), as near as the frame edge allows. A nod or detector jitter
  cannot move the picture.
- **Levels**, as face width over frame width, at the middle of the references' bands: medium 33%,
  close 41%, tight 50%, ECU 60%. Beats are tight or ECU. Every other shot is medium or close,
  chosen by an exhaustive search so that:
  - a take with more than one shot opens medium and ends close, so every cut between takes is a
    punch-out, a deliberate change of framing rather than a jump in head position;
  - a split changes level;
  - no framing stays for less than a second (`HOLD_S`) before the next change, where the cuts allow
    it: a short answer between two pauses keeps the framing of the shot beside it;
  - about 62% of the time is close (the references: 48-73%);
  - punch-ins, punch-outs and same-framing cuts come about a third each, as in the references.
- **Holds.** A cut that keeps the level keeps the crop too, unless, under it, the eyes would land
  more than 4% across or 3% down from where they were, or the face would change size by more than
  10%. Small moves never reframe.
- **Zooms.** A take's last shot, if it is close and lasts at least 3 s at its speed, pushes in
  ×1.27 over its last 1.6 s. The zoom eases in, holds the eyes where they are and ends on the cut,
  as the references' 0-3 zooms per reel all do.

**Speed.** Each scene is sped up by 1× to 1.2× (`max_speed`; 1.2 is allowed, 1.21 is not):
- A take's `pace` is syllables per second of its clips, its pauses already shortened. Syllables are
  counted from the recognised words with a vowel-group rule, about ±10% a word.
- Each take's `speed` is 4.8 / `pace`, kept within 1-1.2× and rounded to 0.01. The target,
  `pace_target` (4.8), is where the reference reels are: 4.56-4.95 with the same counter. In Italian,
  which is spoken faster, it is 5.4.
- A scene already at or above the target stays at 1×, and a slow, dramatic one stops at 1.2×.

**Re-running the analysis** rewrites `scenes.json` and the automatic choices in `cut.json`:
- `auto` choices follow the new automatic pick and speed.
- What the user chose for a scene holds, also where its take is longer, shorter or divided now, for example because a sentence was
  put back in the script. It is the same take when the two share at least half of the shorter one.
- A take that they picked stays, and so does one that they cut something out of, or left out altogether: with another take, that
  would be back. A take that they only made faster or slower, longer or shorter, or framed themselves stays as long as it says all
  of its scene. A speed stays while it is within the limit.
- A take that says all of a scene goes before one that says a part of it, also where the user did not touch it. So a choice for a
  scene that is no longer in the script is not taken for another one. Where a scene that they left out and another one become one,
  both play.
- Every picked take's shots are copied again from the new `scenes.json`: shots are automatic, so a
  hand edit of a shot in `cut.json` is replaced. [Your own cuts](#your-own-cuts) and [shots](#your-own-shots) go in
  `shots.json`. There it changes one thing: a scene that you made longer or shorter (`edges`) plays as planned again where a take that
  did not play before has a part of it, its own or that of the scene beside it. Otherwise, a sentence that was put back in the script
  would be cut off, or play twice. The log says which scene, and the file as it was is kept as `shots.<time>.json`.
- If one of these choices no longer fits, the old file is kept as `cut.<time>.json` and that scene goes
  back to automatic.
- A new recording starts a new edit: the previous recording's whole edit is set aside as
  `output/edit.<time>/`.

### Your own cuts

The pauses are shortened for you. To leave out anything else (a sentence, an aside, a pause you find too long), add its
stretch of the recording to `cuts` in `output/edit/shots.json`. The page's Scenes step writes that file, or you do, or an AI agent.
Another take never changes it, and a new analysis only its `edges` (above).

```json
{
 "cuts": [
  {"start": 198.23, "end": 200.28, "note": "the aside about the weather"}
 ]
}
```

- `start` and `end` are seconds of the recording. Take them from the words in `cut.json`: about 0.1 s after the `end` of
  the last word that stays, and 0.05 s before the `start` of the next one.
- The captions leave out what is said in it, and the overlays and sounds that go with [words](video/OVERLAYS.md) move with the
  rest. What a cut leaves of a shot, when shorter than 0.1 s, goes to the shot beside it, or goes too.
- A mistake stops the render, which says where it is. A cut in a moment that the reel doesn't play (its scene plays
  another take) does nothing, with a warning, until that take is back.
- Cuts that cover a whole scene leave it out. Cuts that leave nothing at all are a mistake.

Three more fields of the same file say more of what is planned, or less:

- `edges`: from where to where a take plays, `{"start": 12.1, "end": 18.4}`, to make a scene longer or shorter at its ends. An edge is
  about the take whose planned time it shares. `words` are what is said in the time that it adds; the page fills them in.
- `keeps`: stretches that play although the plan leaves them out: part of a pause inside a take.
- `smoothness`: `{"closeups": 1, "zooms": 1, "pauses": 0}`, how calm the whole reel is: how much closer the closer shots come (0: all of a
  take as wide as its widest), how far the slow zooms go (0: none), and the seconds that each shortened pause keeps more, or less.

They apply in this order: smoothness, edges and keeps, cuts, then your own shots.

### Your own shots

To frame a moment another way than planned (a close-up held longer, a zoom of your own, or none), add a shot to `shots`,
in the same file. This one holds a close-up for 1.2 s of the recording, where the plan had 0.48 s:

```json
{
 "shots": [
  {
   "start": 17.765,
   "end": 18.965,
   "cut": "beat",
   "level": "ecu",
   "crop": {"zoom": 2.1498, "x": 0.4265, "y": 0.5028},
   "note": "the close-up on 'not' held until the end of the sentence"
  }
 ]
}
```

- `start` and `end` are seconds of the recording. Between them your shot shows in place of what is planned, and the
  planned shots around it make room. An edge within 0.1 s of a planned cut moves onto it, so that nothing flashes by in
  between.
- The fields are a planned shot's ([`shared`](../shared/README.md#scenesjson) explains them): copy the
  nearest one from `cut.json` and change it. For a push-in, add `crop_end`, and `zoom_from` if it starts later than the
  shot. A crop that would reach outside the recording's frame is moved inside.
- It changes the picture, not what plays: over a shortened pause, or a cut of your own, your shot shows on both sides of
  it.
- Where two of your shots overlap, the later one in the file shows.
- A mistake stops the render, which says where it is. A shot for a moment that the reel doesn't play (its scene plays
  another take) is left out, with a warning, and is back as soon as that take is.

The render, the sound effects' proposals and the page's preview all play your cuts and shots this way
(`shared.with_own_shots`).

## Render

`reel render` turns the edit into the video. It reads `output/edit/` and nothing else: `cut.json`,
`color.json` and `sound.json`, and, when they are there (an older edit has none), `shots.json`, `overlays.json` with its
pictures and `faces.json`, and `sfx.json` with its sounds. If one of the first three is missing it stops and says so; `reel analyze` writes
all of them. It works in two steps:
- **The timeline**, worked out in memory and not saved: every shot of `cut.json`, yours over the planned ones, in order at its
  scene's speed, on the output's frame grid, so sound and picture stay in sync across any number of
  cuts. Shots that touch play as one clip, also from one scene to the next; between two clips, time
  is cut. Each caption word is placed where it plays, and the words are grouped into pages. Another
  renderer can draw the same edit from the same files.
- **`output/reel.mp4`**: 720×1280, 25 fps, H.264 + AAC 48 kHz, the references' format.
  - Every frame gets the skin smoothing, then the colour correction, in `color.json` (see
    [Colour correction](#colour-correction) and [Skin smoothing](#skin-smoothing)), then its overlays
    (see [Overlays](#overlays)), then its caption (see [Captions](#captions)).
  - The file is tagged BT.709 (primaries, transfer and matrix), like the source and the references.
    FFmpeg 8 takes these tags from the frames and ignores `-color_trc` and the like, so `setparams`
    sets them. Before this fix, transfer and primaries came out as "unknown".
  - A static shot is cropped to whole pixels and scaled with an area filter. A zoom is warped with
    sub-pixel precision, so it glides instead of stepping a pixel at a time.
  - Sound is cut on the same frame grid and sped up with pitch kept (ffmpeg `atempo`). It fades over
    5 ms at every cut in time and is mixed to the same voice on both channels. Then it goes through
    the EQ, the gate and the compressor in `sound.json` (see [Sound](#sound)), one gain brings the whole reel to
    its loudness (-15.5 LUFS, measured on the reel first), and a limiter keeps peaks under -1.5 dBFS.
    The sound effects are mixed over that finished voice (see [Sound effects](#sound-effects)).
- **`output/reel-4k.mp4`** (`reel render --4k`, or Export 4K in the page): the same edit at
  2160×3840, to post on Instagram and TikTok.
  - Every frame is drawn at 4K, so the overlays and the captions are sharp at that size. The recording
    is 1080×1920, so the picture is scaled up from it (bicubic, zooms too), after the skin smoothing and
    the colour correction at the recording's size: 5× faster than at 4K, and within 2 levels of it (a
    mean of 0.1).
  - H.264 High at CRF 17 like `reel.mp4`, but with x264's faster preset: medium manages about 5 frames
    a second at 4K on an M2. x264's rate control holds every render's video to about 25 Mbit/s (a 2 s
    buffer), the most [Instagram's publishing API](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media) takes: the 58 s reel came to 186 MB at 4K,
    25.5 Mbit/s with its sound.
  - That API takes at most 1920 px across, so a scheduler that posts through it can't take the 4K
    file: post it in the app, or post `reel.mp4`. [TikTok's](https://developers.tiktok.com/doc/content-posting-api-media-requirements) takes up to 4096 px a side and 4 GB.
  - It gets its own `reel-4k.srt` and `reel-4k.captions.md`.
- **`output/reel-1080.mp4`** (`reel render --1080`): the same edit at 1080×1920, drawn at that size as `reel.mp4` is at
  720×1280, with its own `.srt` and `.captions.md`. The current reel, 78 s, took 2 min 25 s on an M2, its
  captions' check included, and came to about 16 Mbit/s.
- **`output/reel.srt`**: the same captions as subtitles, to upload as the platform's own captions too.
- **`output/reel.captions.md`**: the captions checked against a fresh transcription of the reel (see
  [Captions](#captions)).

A one-minute reel renders in about 45 s on an M2, about 20 s more with the skin smoothing on, and
about 20 s more for the captions' check. At 4K it took 6 min (5 min 40 s to the video), while other
jobs kept the M2's load average at 16-26; x264 does most of the work. The source is only read.
`tests/check_render.py` measures a render the way the references were measured (see
[Accuracy](#the-edit-against-the-reference-reels)).

### Colour correction

`color.json`, in `output/edit/`, holds eight values: seven for the colour and one for the
[skin smoothing](#skin-smoothing). A new edit starts with the [house look](#the-house-look). You
change them in the page (Color, in Scenes), which previews them live, and `reel render` applies them to every
frame. Every value at 0, and saturation at 1, leaves the picture as recorded.

| value | range | what it does |
|---|---|---|
| `exposure` | -2 to 2 | stops: +1 doubles the light |
| `contrast` | -1 to 1 | an S-curve around middle grey; below 0 flattens |
| `highlights` | -1 to 1 | brightens (darkens) the upper tones; white stays white |
| `shadows` | -1 to 1 | brightens (darkens) the lower tones; black stays black |
| `temperature` | -1 to 1 | cooler (blue) to warmer (amber); ±1 is a quarter stop on red and blue |
| `tint` | -1 to 1 | greener to more magenta; ±1 is a quarter stop on green |
| `saturation` | 0 to 2 | 0 is black and white |
| `smoothing` | 0 to 1 | smooths the skin: pores, fine lines and small blemishes fade, the eyes, brows, lips and stubble stay sharp |

The steps run in that order:
1. the skin smoothing;
2. white balance and exposure, in linear light (white balance alone keeps grey as bright);
3. contrast, highlights and shadows, as a curve;
4. saturation, around Rec. 709 brightness.

`shared.color_tables` turns the values into a 256-step curve per channel and a 3×3 matrix. The
renderer applies exactly those (OpenCV `LUT` and `transform`), and the page shows them as an SVG
filter. In Chromium the filter came within 2 levels of 255 of them (mean 0.3) on test ramps.

#### The house look

The house look was chosen on our first test recording: contrast +0.05, shadows -0.16,
temperature -0.10, tint -0.35 and saturation 1.10, with exposure and highlights at 0. Against the
recording it is a little cooler and less magenta, slightly more saturated, with deeper shadows.
It also has a skin smoothing of 0.1, a tenth of the full strength.
It is kept in `shared/defaults/color.json`, so:
- every new edit starts with it: `reel analyze` copies it into `output/edit/color.json` when there
  is none;
- in the page, the look "Automatic" goes back to it;
- changing the house look means editing that file; edits that already exist keep their own colour.
  An edit from before the skin smoothing has none until you set it.

A colour saved in the page belongs to that edit. A new recording starts again from the house look.

On the reel's frames it clips almost nothing. Pure black goes from 0.60% to 0.70% of values, mostly
the dark chair, and pure white from 0.001% to 0.006%. Mid-tones come out 3 levels darker.

The first colour values, before this look, were fitted to the references: temperature
-0.05, tint +0.15 and saturation 1.05.

| CIELAB L, a, b | skin | wall |
|---|---|---|
| the references (mean of the three) | 55.1, 29.8, -18.9 | 58.9, 10.7, -25.5 |
| the recording, uncorrected | 54.1, 27.3, -15.0 (ΔE 4.8) | 58.4, 9.6, -24.3 (ΔE 1.6) |
| the recording, with the fitted values | 54.3, 29.4, -16.7 (ΔE 2.4) | 58.6, 11.0, -26.4 (ΔE 1.0) |
| the rendered reel, with the house look | 52.6, 30.9, -18.5 (ΔE 2.7) | 57.6, 8.2, -30.2 (ΔE 5.5) |

How to read it:
- The recording is already close to the references. A ΔE around 2 is about the smallest difference
  people notice side by side.
- The fitted values leave the references' slightly bluer skin. A correction of the whole picture
  can't make the skin bluer without making the wall bluer too, so that difference most likely comes
  from the lighting on those days rather than from a grade.
- The house look makes that trade. Its skin hue matches the references' (a and b within about 1),
  a little darker (L 2.5 lower), and its wall is bluer than theirs (ΔE 5.5).
- Measured as the mean colour of the inner face and of the wall beside the head, over 40 frames of
  each video, with captions and burn-ins masked. The last row was measured on `output/reel.mp4`.

#### Skin smoothing

`smoothing` evens out the skin, from 0 (off) to 1. `shared.skin_tables` says what it does to a
frame, before the colour correction:
1. **Blur.** The frame is blurred with a Gaussian of 0.6% of the recording's width (`SKIN_BLUR`,
   6.5 px of a 1080-wide recording). The blur belongs to the recording, so it zooms with the picture.
2. **Detail.** The frame minus its blur is its detail. Faint detail, a few levels of 255 like pores,
   fine lines and small blemishes, is taken away: most of it at 1, about half as much at 0.5. Strong
   detail, tens of levels like the edges of the eyes, brows and lips and the stubble, stays. At 13
   levels (`SKIN_DETAIL`, 0.05) 37% goes at full smoothing, at 30 levels almost nothing.
3. **Skin only.** It applies where the blurred frame is red: its redness, R minus the Rec. 709 luma,
   takes it from nothing at 0.01 to all of it at 0.04 (`SKIN_REDNESS`).

The renderer applies these tables with OpenCV, about 14 ms a frame on an M2. The page previews
the same tables in its SVG filter (see [its preview](../ui/README.md#the-preview)).

The thresholds were measured on 40 blurred frames of our first test recording: inside the face, 99% is
redder than 0.05; elsewhere, 90% is under -0.007. On the frames checked, the mask covers the face,
ears, neck and hands, and the cap, which is pale pink in this light. The hair, the sweater, the chair
and the wall stay out, but for a faint patch of the dark shadow beside the head. A textbook skin
detector would miss this skin: in the room's blue-purple light its blue chroma is above neutral
(Cb 0.54), where such detectors expect skin below it.

On the reel's frames, 0.5 shows only when flipping between it and the recording; 1 is clearly
smoother and still looks like skin. Nobody has judged either on a phone yet.

### Sound

`sound.json`, in `output/edit/`, holds the sound of the reel: an EQ, a gate, a compressor and a loudness. The
analysis writes its proposal there (`by: auto`). You change it there, or by asking Claude for it, and the page plays it
live, and `reel render` applies it to the whole reel.

| value | range | what it does |
|---|---|---|
| `highpass` | 20 to 300 Hz | cuts what is below it, 12 dB an octave |
| `low_freq`, `low_gain` | 50 to 1000 Hz, ±12 dB | a low shelf: the body of the voice |
| `mid_freq`, `mid_gain`, `mid_q` | 100 to 12000 Hz, ±12 dB, Q 0.3 to 8 | one peaking band; a higher Q is narrower |
| `high_freq`, `high_gain` | 1000 to 16000 Hz, ±12 dB | a high shelf: presence and air |
| `gate_threshold`, `gate_range` | -90 to -30 dBFS, -40 to 0 dB | the gate: what is quieter than the threshold is turned down, by up to the range (0 dB: no gate) |
| `threshold`, `ratio` | -60 to 0 dBFS, 1 to 20 | the compressor: over the threshold, the level rises 1/ratio as fast |
| `attack`, `release` | 1 to 200 ms, 10 to 2000 ms | how fast it acts, and lets go |
| `loudness` | -30 to -6 LUFS | the level of the whole reel |

The filters are ffmpeg's (`shared.sound_filters`): `highpass`, `lowshelf`, `equalizer`, `highshelf`,
`agate` (see [The gate](#the-gate)) and `acompressor` (RMS detection, a 9 dB knee), then the gain to
the loudness and `alimiter`. The defaults change nothing but the level.

**The proposal** makes the voice sound like the talking-head speech of the three reference reels:
- **Tone:** the EQ whose result is closest to their long-term spectrum, third octave by third
  octave from 100 Hz to 12.5 kHz. Below 100 Hz their pauses are as loud as their speech, a hum and
  not the voice, so the fit leaves it out. A pattern search moves the eight EQ values; every dB of
  gain also costs a little, so the EQ stays as gentle as the fit allows.
- **Evenness:** of 30 compressors tried through ffmpeg itself on `voice.wav` (thresholds from 9 dB
  under the median speech level to 6 dB over it, ratios 1.25 to 4), or none, the one whose spread
  of 50 ms speech levels comes closest to theirs: from the median down to the 10th percentile, and
  up to the 90th and the 99th.
- **Quiet between words:** a gate 33 dB under the median speech level, after the EQ, that turns
  what is quieter down by up to 18 dB (see [The gate](#the-gate)).
- **Level:** -15.5 LUFS, as the references.

Both are measured on speech only (frames within 20 dB of the loudest), mixed as the render mixes, so
a threshold in dBFS means the same in the fit as in the render.

For our first test recording it proposes a high-pass at 91 Hz, a low shelf of +2.8 dB at 204 Hz,
-6.2 dB at 3.73 kHz (Q 2.5), a high shelf of +5.8 dB from 5.05 kHz, a gate at -72.5 dBFS and a
1.25:1 compressor over -48.5 dBFS. Measured on `output/reel.mp4` before there was a gate; the gate
changes none of these figures but the true peak, to -1.5 dBTP:

| | before (no EQ, `loudnorm`) | with the proposal | the three references |
|---|---|---|---|
| tone: RMS distance from the references' mean spectrum | 2.45 dB | 0.85 dB, no third octave off by more than 1.8 | 0.47 to 0.55 dB each |
| spread of 50 ms speech levels: low / up / top | 9.2 / 4.8 / 7.0 dB | 9.0 / 4.4 / 6.3 dB | 9.4 / 4.2 / 6.3 dB (their mean) |
| loudness, loudness range | -15.6 LUFS, 3.1 LU | -15.5 LUFS, 2.9 LU | -15.4 to -15.6 LUFS, 1.9 to 2.7 LU |
| true peak | -1.9 dBTP | -1.4 dBTP | +0.1 dBTP |
| crest factor (median of 0.4 s blocks) | 14.5 dB | 14.8 dB | 13.9 to 14.1 dB |

How to read it:
- **The EQ is the big change.** The recording had more around 3 to 4 kHz, and less body and less air
  above 5 kHz, than the references. Their extra air is in all three reels, though what plays under
  their speech differs, so it comes from how their voice was processed.
- **The compression is gentle** because the recording is already nearly as even as the references.
- **Peaks:** they stand a little further over the speech than in the references, most likely from
  the high shelf lifting sharp consonants. The limiter touches 0.003% of samples.
- **Picture and sync are unchanged.** The video stream is bit-identical to the render before, and
  its sound lines up with the previous render's at 0 ms.
- **Measured, not judged by ear.** Nobody has listened to the proposal against the references yet,
  and it matches the average of three reels, not a taste.

`sound.json` belongs to the recording. A new analysis writes a new proposal unless the file holds
settings you saved (`by: user`): those stay, the log says what it would have proposed, and
the proposal is back once the file is deleted and the analysis has run again. An unreadable file is set aside as
`sound.unreadable.json`. Without `sound.json`, `reel render` stops and says so.

#### The gate

The gate (ffmpeg's `agate`) turns down what is quieter than `gate_threshold`, by up to `gate_range`:
the room and the small noises between words. It sits after the EQ, so it hears what the reel will
play, and before the compressor, which would narrow the gap between the words and the noise. Its
slope and timing are the same for every recording (`shared.sound.GATE`):
- it opens within a fraction of a millisecond, so no word's first consonant is softened;
- it closes about 0.1 s after a word: inside the pauses the edit leaves (0.14 to 0.35 s), yet after
  the word's tail has died away. With ffmpeg's default release (250 ms) it never closed in them;
- under the threshold it turns down fast: a steady tone 3 dB under loses 3 dB, 6 dB under 13 dB, and
  4 dB more for every dB lower, down to the range.

The proposal puts the threshold 33 dB under the median speech level after the EQ (`GATE_UNDER` in
`voice_sound.py`), with a range of -18 dB. For our first test recording that is -72.5 dBFS. Measured on the
same edit rendered without and with it (`output/edit/`, 58.4 s):

| | without the gate | with it |
|---|---|---|
| speech: 10 ms frames within 30 dB of the speech level (86% of the reel) | | the same: median 0.000 dB, 0.1st percentile -0.01 dB |
| the first 20 ms of each of the 22 words that follow a pause | | median -0.00 dB, worst -0.26 dB |
| the 60 ms after each of the 23 words that end on a pause (40 dB under the speech) | | median -1.7 dB, 10th percentile -3.5 dB |
| the pauses: median of their 10 ms frames (40 dB or more under the speech) | -63.7 dBFS | -80.9 dBFS |
| the pauses' energy, 20 pauses | | median -13.1 dB, 90th percentile -7.9 dB |
| the quietest 1% and 5% of the reel | -70.4 and -61.7 dBFS | -88.3 and -77.9 dBFS |
| loudness, loudness range, true peak | -15.5 LUFS, 2.9 LU, -1.4 dBTP | -15.5 LUFS, 2.9 LU, -1.5 dBTP |

How to read it:
- **The words are untouched**, from their first millisecond. Only their faint tails, 40 dB under the
  speech, end a little sooner.
- **The pauses are about 13 dB quieter.** A noise louder than the threshold (a breath, a click, the
  chair) opens the gate and comes through as recorded.
- **Tuned on one recording.** A threshold closer to the speech starts to soften the starts and tails
  of words; a deeper range changes little, since the edit's pauses are too short for the gate to
  close further.
- **Measured, not judged by ear.** Nobody has listened to it yet.

### Overlays

Icons (an SVG or PNG) and texts (words or emoji) over the talking head, all described in `overlays.json`: when each
shows, whether it sits above the head, over it or follows it, whether it slides or fades in, and, for an icon, whether
confetti bursts from behind it. Memes too: animated GIFs or still pictures over the whole frame, over its top half with the
presenter below, or in its middle, never stretched. You or an AI agent write the file; adding an overlay never needs a change to the code.
[OVERLAYS.md](video/OVERLAYS.md) says how, field by field, how they are drawn, and what the reference reels do with theirs.

- **Checked first.** A wrong field, a missing picture or a character that cannot be drawn stops the render before
  its first frame, naming the entry.
- **On its words.** An overlay goes with words that are said and stays until the next cut, the end of its scene or other
  words: it moves and lasts with the reel when you change a take, a speed or a trim. Or it is on a second of the
  recording, and is left out when its scene plays another take.
- **By the head.** `faces.json` has the face the analysis found, 5 times a second; the render takes it through each
  shot's framing and zoom. The top of the head is a quarter of the face's height above the face, as measured on
  this presenter, with a cap on (`CROWN` in `overlays.py`).
- **Cheap.** Less than 10 ms a frame, at 4K too. Memes take more: at 4K, 0.05 s (centred) to 0.2 s (full screen).

### Sound effects

Short sounds over the voice, all described in `sfx.json`: which sound, when, for how long and how loud. An effect can be
on a second of the recording, or stay with an overlay, with words that are said or with a scene, wherever the cut moves
them. [SFX.md](video/SFX.md) says how to add one, field by field, how they are mixed, and where the sounds are from.

- **From your library.** Put a sound in `library/sfx/`, named for what it goes with (`coin-drop.wav`), and that is all: the
  analysis works out the rest into `output/sounds.json`. It goes by the name, and does not recognise a sound by listening.
- **Proposed, then yours.** `reel sfx` puts those sounds on the moments they go with: an icon's confetti, a
  meme in a pause, an emoji, a call to action. Never two within 4 s, and running it again keeps what is yours.
- **Checked first.** A wrong field, a missing file or one that is no sound stops the render before its first frame,
  naming the entry. An effect whose moment the cut leaves out is left out, and the log says so.
- **The voice stays as it is.** The effects are added to the finished voice. Where the two would pass -1 dBFS, the effects
  give way for those few milliseconds, never the voice, however many play at once.
- **Measured, not judged by ear.** The analysis measures each sound, and sets its volume for them all to seem about as loud:
  the loudest 1/8 s of each, in dB(A), 13 dB under the voice's loudness. Whether that is right is for your ears.

### Captions

The captions are the script's words, timed on the voice and drawn like the reference reels' captions. How each step works is in
`engine/analysis/caption_words.py` (the words), `engine/video/captions.py` (the pages and the look) and
`engine/video/check_captions.py` (the check).

- **The words**, worked out by `reel analyze` for every take of every scene (`scenes.json`) and copied
  into `cut.json` with the picked take:
  - a word that was said is spelled as the script writes it, names and capitals included, even where
    the transcription is sure of another word: it hears "cloth" for "Claude";
  - except what is heard surely to be another form of the same word ("feels" for "feel"), another
    everyday word ("Now" for "So") or a contraction said in full ("I would" for "I'd"): that is
    captioned as said. Not so the script's word with the next word's first sound on it ("as" for "a"
    before "sweetheart"), which stays as the script writes it;
  - a word said off the script is captioned as heard when the transcription is sure of it and it is
    not a filler ("I guess a walk a day keeps..."); otherwise it is left out, and so is a script
    word that was not said;
  - each word's start and end are moved onto its sound in the waveform: the transcription can put a
    take's first word 0.4 s before the voice.
- **Their place in the reel**: each word through the cut and the speed, to when it plays.
- **Pages** of 1 to 3 words and at most 16 characters, on one line. A new page starts after a
  sentence, after a clause, after a pause, at a change of take, and before a page lasts over 2.2 s. A
  page appears 0.05 s before its first word is heard, and stays until the next one when the gap is
  under 0.6 s.
- **The look**: white Geist ExtraBold (OFL licence, in `engine/assets/`) with a black outline,
  centred, with 29 px capitals on a baseline at 920 of 1280 px, as measured on the references;
  punctuation kept; no highlight.
- **A subtle entrance**: each page fades in and slides up 8 px into place over 0.15 s, easing out, so it
  is solid by its third frame (`ANIM_S` and `SLIDE` in `captions.py`); it leaves at once, as the next
  page comes in. This is not from the references, which have no animation; it was asked for.
- **Its size adapts to the page**: a page narrower than half the frame is drawn larger, outline
  included, until it is half the frame wide, by at most 25% (`GROW` and `WIDE` in `captions.py`). This
  is not from the references, which keep one size on every page (all 417 of their pages measured); it
  was asked for, to read better. On the dev reel, 53 of the 80 pages are drawn 25% larger, 26 by less,
  and 1 at the references' size.

On the dev recording's reel, against the three reference reels:

| | this reel | the references |
|---|---|---|
| words per page | 2.2 | 1.9–2.3 |
| median page | 0.72 s | 0.56–0.68 s |
| page changes back to back | 97% | about 70% |
| time with a caption on screen | 98% | 91–94% |

**The check.** `reel render` then transcribes the finished reel afresh and looks for every caption
word in it, heard while its page is on screen (0.3 s either side). A word it doesn't find gets a
second listen to the seconds around it, on their own, since what the transcription recognises
depends on the context. The result is in `output/reel.captions.md`, and each word still to check is
logged as a warning:
- "To check": caption words not heard, or heard at another time, and words heard that no caption
  shows;
- the words where the captions follow the script over what the transcription heard: listen to those.

On the dev recording's reel (8 scenes, 181 words), 180 words were heard while on screen, 3 of them
only on the second listen ("a day keeps", heard as "that they keep" at 1.2x and as "today keeps" in
some contexts). The one left to check is "Claude", which the transcription hears as "cloth" or
"clue" every time: the caption is right, and the transcription can't spell the name. A page appears
a median 0.03 s before its first word is heard. The check is a second transcription, not a person:
it confirms the captions match the speech as far as that transcription can tell, and a word that
the script and both transcriptions got wrong the same way would pass.

**To correct a caption**, correct the script (`input/*.md`), adding a word said off it if needed, and
run `reel analyze` again, which keeps what you saved (see
[Scenes](#scenes-takes-cuts-framing-and-speed)). The captions are automatic, like the shots: a hand
edit of `cut.json` is replaced at the next save or analysis.

A word that was only heard has no script word to correct: one said off the script, or one that the analysis could not pair
with the script's word, so that it is captioned as the transcription heard it. Give it a spelling of your own, in `spelled` of
`output/edit/shots.json`:

```json
{
 "spelled": [
  {"wrong": "eyes lop", "right": "AI slop"}
 ]
}
```

- Wherever the captions read `wrong`, as one word or a few in a row, they read `right`: in every take, whatever the capitals
  and the punctuation around them, which stays ("eyes lop," becomes "AI slop,"). So give enough words that only what you
  mean reads so.
- As many words as before keep their times; more or fewer share the time of all, by their length.
- A new analysis and another take never change it, and everything that reads the edit reads it
  through it (`with_own_shots`). Where a later analysis pairs the words by itself, the entry finds nothing and does nothing.
- Told in the conversation, Claude does whichever of the two fits: "the caption says eyes lop, it should say AI slop".

### Cover

The still that stands for the reel on a profile and in a feed, 1080×1920, as `cover/cover.json` beside the edit has it (`Cover` in
[shared](../shared/cover.py)). The page's Export stage makes and changes it; `reel cover` draws it to
`cover/cover.jpg`, and `reel render --4k` or `--1080` beside the video, under the video's name, unless `with_video` is false.

- The photo is a real frame of the recording (`at`, in its seconds), with the reel's colour and skin smoothing, laid so that the face has the
  same size and place in every cover (`zoom` changes how close).
- With `cutout`, the presenter is cut out like a paper sticker, and the headline goes behind their head. Where the head would hide it, as in most wide
  recordings, it goes in front, below the chin. macOS finds the person itself (Vision's person segmentation, through `osascript`), and elsewhere a
  small model does (MODNet). A chair right behind the shoulders can leave a bump in the outline, with MODNet a little more often.
- The headline is drawn like the captions; the last of several lines is amber, and larger. It stays in the 3:4 middle that a profile's grid shows.
- `items`: stickers, from the edit's `overlays/` or the cover's own folder (.svg or .png), and speech bubbles and name tags, lettered with the
  creative analysis's [pen](creative/skill/hand.py): capitals, digits and a little punctuation.

The page's "Generate cover" takes the sharpest moments that look into the camera, and Claude, who sees them in the conversation (the request `cover`,
[above](#asking-for-a-change)), picks a face, a headline in the language of the video, and stickers among the reel's own icons, three times. When no
conversation hears the page, `reel cover --auto --project rec` gives plain ones, with the reel's first words. It prints their settings and writes nothing.

## How detection works

0. **copy**, only when it is needed: a phone's recording is on its side, in HDR, in HEVC or of an uneven frame rate. All that follows then works on an
   ordinary copy of it, `analysis/recording.mp4` (`phone_video.py`). It is made once, and takes longer than the rest.
1. **probe**: ffprobe metadata. It warns on variable frame rate.
2. **audio**: a 16 kHz mono copy of the audio and a 10 ms dB envelope. From these it gets the noise
   floor, the speech level and a speech threshold.
3. **asr**: Parakeet TDT (sherpa-onnx, CPU) on chunks of up to 25 s, cut at silences. It returns
   word timings and confidences. If they say that it is [another language](#languages) than the project's, the analysis ends here.
4. **visual**: PySceneDetect `AdaptiveDetector` finds shot cuts. OpenCV YuNet looks for the face
   5×/s, recording position, eye midpoint, size, yaw and sharpness. It also stores per-frame
   motion and brightness.
5. **script**: the given one, or the one [made from the transcript](#the-script). Markdown is split into paragraphs, sentences and normalised tokens:
   - numbers are spelled out and contractions expanded, so "doesn't" and "does not" match;
   - hyphens are split;
   - sections such as `## Sources` are skipped, and so are directions in square brackets
     (`[Tetris on screen]`).
6. **alignment** (`match_script.py`): one global Viterbi pass over the whole transcript.
   - At any word the speaker may continue, skip script words, insert words, go off-script, or
     **jump** to any script position (a restart). Jumps are cheapest at sentence or paragraph
     starts after a pause.
   - Word similarity is fuzzy (difflib), with exact matching for short words.
   - One correction after the pass: two misheard words before a pause score better as off-script words, with a new run after
     the pause, than as substitutions, so the take would lose script words that were said ("when you put out the eyes lop,
     [pause] I don't blame": "AI slop" missing, "eyes lop" in the captions). Where the run carries on a few script words
     further after such words and their consonants sound like those of the words it skipped (`BRIDGE`), they are those words.
     Words that do not sound like them ("five questions is what" for "five without sweating") stay off-script.
   - The same where a run ends inside a sentence: the words said in one breath with it are the rest of that sentence where
     they sound like it ("such as with art." for "such a sweetheart."), so the take is whole and its captions end on the
     script's words. A script word heard as two ("with art") takes the time of both.
   - Whole-recording consistency is what separates a real restart from a word that merely recurs.
7. **takes** (`takes.py`, the attempts in `attempts.py`):
   - Aligned runs are split at long pauses, then joined into takes unless something says a new
     attempt began: a restart, an isolated remark, or a pause longer than the **take gap**.
   - The take gap is learned per recording with Otsu's method on the word pauses (1.40 s and 1.13 s
     on the two test recordings).
   - One to three words in one breath with what follows, but matching another place in the script, open
     what follows ("Now, the AI agents…", where the script's "Now," opens another paragraph).
   - Stray matches are demoted to off-script.
   - One to three words that match the end of the sentence before, then a pause, then the take's own first
     sentence, are a remark and not its opening ("Another one. In three days…", heard as "…each other. In three
     days…"). Left in, they would cut that word off every take of the passage before.
   - In-flow words at a take's edges ("I guess…", a misheard last word) are kept with it.
   - Not across a sentence end of the transcript, though: off-script words that stop there are the end of a
     remark, however close the take ("Yeah, I already started. In three days…").
   - Short restarts are kept inside the take as repairs.
   - A script said less than half in the takes stops the analysis, which names the file and the share found:
     it is not this recording's script. A recording's own script is said 99.7–100 % (two recordings),
     another reel's script or other English text 3–34 % (eight pairings), in pieces of a few words.
8. **passages** (`passages.py`): takes covering overlapping script ranges are grouped. A take's range runs from its
   earliest to its latest script word, so an attempt that goes back and stops before where it began
   is one more take of its passage, not a passage of its own. One to three words are no
   passage of their own where longer takes say them too. Kinds and per-passage candidates follow from
   that.
   - What only a take over several passages says is in a passage too, so no script word that was said is
     lost: the rest of a sentence goes to the passage that has a part of it, and whole sentences are a
     passage of their own.
   - Each of those passages has only its own part of the take. Off-script words that open the take are in
     its first passage. Words that the take goes back for over the edge of a passage count once.
   - One take plays for a passage. So what no take says whole, though several together do (sentences 1 and 2, then
     2 and 3), is divided between its sentences: into as few passages as can be, each with a take that leaves out no
     more of it than any other. A small word by itself ("the", but not "not") does not count: the recognition drops one now and then.
9. **boundary confidence** (`boundaries.py`): a noisy-OR of the evidence: pause vs the take gap, restart distance,
   isolated remark, camera cut in the gap, and face shift. A decision below `review_below` (0.6)
   is flagged for review.
10. **ranking** (`rank_takes.py`, preliminary): weighted completeness, script fidelity, ASR
    confidence, fluency, audio level, face presence/size, and sharpness.
11. **scenes** (`scenes.py`, `cuts.py`, `framing.py`): usable takes, cuts, framing and speeds, as
    [above](#scenes-takes-cuts-framing-and-speed).

### Decisions

- **Python, not the TypeScript of an earlier project.** Its ideas worth keeping were reused:
  - Parakeet via sherpa-onnx;
  - number normalisation;
  - fuzzy word similarity;
  - per-stage caching;
  - review flags.

  Its per-sentence local alignment, ad-hoc sentence merging and roughly 40 unvalidated env
  settings were not.
- **Parakeet over Whisper.** Whisper tends to tidy disfluencies and can drop repeated phrases, which
  is exactly what retake detection needs to see. Parakeet TDT transcribes verbatim, gives token
  timings and runs an 8-minute file in about 40 s on CPU.
- **Not installed:**
  - MediaPipe, because YuNet in OpenCV, already needed, does the face and eye job;
  - PyAV, because ffmpeg pipes suffice.
- **Pauses come from ASR word gaps, not the energy envelope.** Between takes, breaths and chair
  noise break up the energy silences. The envelope is used to refine edges and as evidence.
- **Visual evidence never decides on its own.**
  - A camera cut raises the confidence of a take boundary.
  - A cut inside a take is flagged for review.
  - The engine never splits on a cut, because in already-edited footage a cut is not a new take.
- **Semantic similarity is never used for timing.** Every boundary sits on ASR word times.

## Configuration

All settings are optional. Unknown keys are rejected. Pass them with `--config file.toml`:

```toml
non_spoken_headings = ["sources", "references", "links", "notes"]  # sections never spoken
min_pause_s = 0.3            # shorter gaps are not reported as pauses
# take_gap_s = 1.5           # fix the take gap instead of learning it
take_gap_fallback_s = 1.5    # used when there are fewer than 20 pauses to learn from, and to make a script from the recording
review_below = 0.6           # confidence under which a decision is flagged for review
# asr_model = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"  # a folder in models/, instead of the one for the project's language
asr_max_chunk_s = 25.0
analysis_width = 270         # frames are analysed at this width
face_fps = 5.0

[framing]                    # static crops at framing levels, see Scenes
eye_x = 0.52                 # where a shot puts the eyes: the references put them 52-65% across ...
eye_y = 0.44                 # ... and 43-45% down
max_zoom = 2.4               # the tightest crop: 2.4x of a 1080-wide frame is 450 px, upscaled 1.6x

[scoring]                    # relative weights of the preliminary take ranking
completeness = 0.30
fidelity = 0.25
asr_confidence = 0.10
fluency = 0.15
audio = 0.05
face = 0.10
sharpness = 0.05
```

The speed limit (1.2×) is fixed in `scenes.py` (`MAX_SPEED`) and written into `scenes.json` as
`max_speed`, which the page and the save check both follow. The values the edit takes from the
references (pause lengths, beat lengths, framing levels, zoom) are constants at the top of `cuts.py`,
`framing.py` and `scenes.py`, each with where it comes from.

## Accuracy

Measured on two recordings, against a ground truth: every take in them, written down beforehand. **It was annotated by
Claude (an AI), not by a person**, from the ASR transcript and frames. Neither the recordings nor what is said in them
is in this repository.

| | dev (8:09) | held-out (9:01), first run | held-out, after fixes |
|---|---|---|---|
| takes found (recall) | 35/35 | 19/19 | 19/19 |
| detected takes that are real (precision) | 35/35 | 19/21 | 19/19 |
| take start on the right word | 35/35 | 19/19 | 19/19 |
| take end on the right word (±0.5 s) | 35/35 | 11/19 | 18/19 |
| complete vs incomplete | 35/35 | 19/19 | 19/19 |
| takes grouped with the right passage (pairs) | 72/72 | 32/32 | 32/32 |
| off-script remarks kept out of takes | 12/12 | 12/19 | 19/19 |
| camera cuts | 0/0 | 1 found, 1 real¹ | 1/1 |

The held-out recording's script was itself reconstructed from the recording, so fidelity scores are optimistic on it.

¹ The held-out annotation first said "no cuts" because cuts weren't checked while annotating.
The frames confirm the detected cut is real: the recording was paused between two sections.

To measure it on a recording of yours, write its takes down first (`evaluate.py` says how):

```bash
uv run reel analyze --video REC.mov --script SCRIPT.md --analysis output/heldout --edit output/heldout-edit --until detect
uv run reel evaluate --truth TRUTH.json --analysis output/heldout
```

It gets its own folder, so checking it doesn't replace your run.

**How to read this:**
- **The dev numbers are not evidence of accuracy.** The detector was developed and tuned on that
  recording.
- **The honest out-of-sample result is the "first run" column**:
  - the held-out ground truth was written before the detector ever ran on that recording;
  - takes, their passages and their kinds were all right;
  - takes ended in the wrong place, or absorbed a remark, 8 times in 19, and 2 spurious takes appeared.
- **Those failures were fixed**, so the last column is a second development set, not a test:
  - trailing "Okay." remarks were absorbed;
  - a mid-sentence repair was split off as a new take;
  - "Plan, plan, plan" was taken for a take;
  - a misheard last word was cut off;
  - "does not" vs "doesn't" didn't match.
- **The one remaining disagreement is a judgment call** on an abandoned take: whether a 3-word
  retry fragment belongs to it.
- **Same ASR on both sides.** The ground truth uses the same ASR as the detector, so words the ASR
  missed or invented can't show up here. "Right word" means the right ASR word.
- **ASR word edges vs voiced audio:** they enclose it. The onset is a median 0.14 s after the word
  start, and the last voiced frame is a median 0.27 s before the word end, so cuts at take edges
  don't clip speech in the typical case.
- **Small sample:** two recordings, one presenter, one room and microphone. Expect new failure
  modes on other material until there are more annotated recordings.

### Without a script

The same recording analysed with its script and without one, measured on two recordings:

| | held-out, with its script | without, first run¹ | without, now |
|---|---|---|---|
| takes found / detected takes that are real | 19/19, 19/19 | 19/19, 19/19 | 19/19, 19/19 |
| take start on the right word | 19/19 | 19/19 | 19/19 |
| take end on the right word (±0.5 s) | 18/19 | 16/19 | 17/19 |
| complete vs incomplete | 19/19 | 16/19 | 18/19 |
| takes grouped with the right passage (pairs) | 32/32 | 32/32 | 32/32 |
| off-script remarks kept out of takes | 19/19 | 18/19 | 18/19 |
| script: words / of the given one's 357, in order | - | 355 / 341 | 355 / 342 |

| a third one (12:05), against **its own scripted run**² | first version | now |
|---|---|---|
| takes: detected / the scripted run's 47 found | 63 / 46 | 47 / 47 |
| take start, end on the same word (±0.5 s) | 43/46, 44/46 | 47/47, 46/47 |
| complete vs incomplete | 39/46 | 47/47 |
| pairs in the same passage: precision, recall | 106/148, 106/106 | 141/141, 141/141 |
| off-script remarks kept out of takes | 23/49 | 45/49 |
| passages (the scripted run: 9) | 12 | 9 |
| script: words / of the given one's 260, in order | 306 / 245 | 262 / 247 |

¹ The first version was written on the transcript of the third one, before the held-out transcript was read (its script and
these notes had been).
² There is no ground truth for this recording: the figures say how alike two runs are, not how right either is.

- **"Now" is up to version 0.1.2.** The rules that make the script have changed since, so these figures have to be measured again.
- **Tuned on these two, one presenter, one room.** Only the "first run" column is out of sample. The ground truth was made by an AI
  and not verified by a person, and the held-out script was itself reconstructed from the recording.
- **The takes come out almost the same; the text does not.** 13 of 260 and 15 of 357 words of the scripts are missing or heard as
  others: "OpenAye" for OpenAI, "Asmulia" for "a small AI", "Dairy eye budget" for "their AI budget", "massage board". They would
  be in the captions.
- A word cut in two by a pause can stay as a passage's stray opening ("budget. No surprise.").

```bash
uv run reel analyze --video REC.mov --no-script --analysis output/heldout-none --edit output/heldout-none-edit --until detect
uv run reel evaluate --truth TRUTH.json --analysis output/heldout-none
uv run reel evaluate --truth output/heldout/analysis.json --analysis output/heldout-none   # one run against another
```

The scripts' other formats change nothing: the same script as `.txt`, `.srt` and `.vtt` gave the same `scenes.json` and
`analysis.json` as the `.md` (47 takes, 9 scenes), but for the time and the script's path.

### The edit against the reference reels

`tests/check_render.py` measured `output/reel.mp4` (the picks in `output/edit/cut.json`:
scene 1 by the user, the rest automatic). It ran face detection on every frame and a fresh
transcription. The figures of the three reference reels were measured the same way:

| | this edit (58.4 s) | the three references |
|---|---|---|
| shots per minute | 27.8 | 16-31 per minute of talking head |
| shot length: median / p10-p90 / longest | 1.56 / 0.73-4.39 / 5.08 s | 1.36-3.80 / 0.32-0.93 to 4.12-7.48 / 8.68-16.44 s |
| time per level | close 52%, medium 45%, tight 2%, ECU 1% | close 48-73%, medium 26-42%, wide 0-12%, ECU 1-3%, tight 0-2% |
| cuts: punch-in / punch-out / same framing | 10 / 10 / 6 | about a third each |
| eye line (down) | 44%, ECU 40% | 43-45%, ECU ~41% |
| eyes across | close 52%, medium 46% | 52-65% (single shots 34-75%) |
| crop movement inside a shot | none (0.000 px a frame) | none |
| eye movement on screen inside static shots | median 3.9 px a frame, p90 10.4 | median 3.8-4.4, p90 10.2-11.1 |
| eye jump at cuts that keep the framing | median 2.9% across, 1.3% down | median 4.8-6.2% across, 0.6-1.9% down |
| zooms | 2: ×1.25 over 1.6 s, easing in to 1.3% a frame, ending on a cut; as drawn, within 0.3% of the plan, never stepping back | 0-3: linear 0.7% a frame, or easing in 1.4 to 3.8%; always ending on a cut |
| pace | 4.71 syllables/s | 4.56-4.95 |
| speech starts / the file runs on after it | 0.03 s / 0.23 s | 0.02-0.08 s / 0.14-0.24 s |
| loudness | -15.5 LUFS | -15.4 to -15.6 |
| cuts in time that touch speech | 0 of 38 cut points above the speech threshold | cuts at word boundaries |
| words heard in the render | all 183 of the picked takes; 6 come out differently, all mishearings (≥ 0.36 s from any cut), or "ChatGPT" heard whole as one word | - |

**How to read this:**
- **Wobble.** The previous framing followed the eyes: its crop moved more than half a pixel in 87%
  of frames, a median 1.4 px a frame and 2,728 px of travel over the 64 s edit. Now no crop moves
  inside a shot. What moves on screen is the presenter, by as much as in the references.
- **Not reached:**
  - There are no long shots. The references let some stretches run 9 to 16 s, while here every
    pause over 0.3 s is shortened with a cut, so the longest shot is about 5 s.
  - Medium shots put the eyes 46% across, not 52%. The presenter sits left of centre in this
    recording, and a medium shot cannot move them over without zooming in to a close-up.
  - The pace of single scenes ranges from 3.3 to 6.0 syllables/s. The script's "..." beats are slow,
    and a quick aside cannot be slowed: speeds only go from 1× to 1.2×.
- **Automatic measures, not taste.** Nobody has watched every cut for taste. Cuts are planned from
  the sound and the script, so a cut can land on a blink or mid-gesture. The contact sheet of every
  cut (last frame before, first after) showed none that jumps in framing.
- **One recording, three references.** The constants were tuned on this recording, so these
  figures are a development result, not a test.

## Limitations

- **4K is scaled up.** The recording is 1080×1920, so the picture in `reel-4k.mp4` has the recording's
  detail, scaled up. Only its overlays and captions are drawn at 4K.
- **ASR mishears names**: "Entrophic" for Anthropic, "Chloe" for Claude. Asides in another language
  come out as English-looking nonsense. They are still kept out of takes, but their text is wrong.
- **A script made from the recording can lose or invent a line.** In a recording that mostly repeats itself, a passage of up to 15 words
  said once, by itself, reads as a remark and is left out (and stands there in brackets). Two sentences a pause apart that share 70% of their
  words count as one said twice, and only the last is there, also where both were meant ("You don't need a camera. You don't need a studio.").
  The other one stands in brackets too, unless all its words are in the one that is there ("You need a studio. You don't need a studio.").
  In the same breath (less than 0.5 s apart) both are there, and both play, unless the second says all of the first ("You can do it. You can
  do it today."). The same sentence at the beginning and at the end, on purpose, is there once, at the beginning, however far apart. A remark
  longer than 15 words becomes a passage (10 in the other languages).
- **A word that was said can be missing.** One take plays for a scene, and a scene is divided only between sentences: where two takes
  of a sentence each lack another word, one of the two words is gone. So is a word that only a take has that goes back in itself, and
  says more words twice than it saves.
- **The captions trust the script.** A word said a little differently from the script is captioned
  as the script writes it, but for the few cases in [Captions](#captions), and a typo in the script is a
  typo in the captions. The check's own transcription mishears names ("cloth" for "Claude"), so it
  can flag a right caption. `reel.captions.md` lists every word where the captions and a
  transcription disagree, to listen to.
- **Thresholds are tuned on two recordings.** The take gap is learned, but these are fixed:
  - the 0.5 s "in flow" limit;
  - 3-word lead-ins and tails;
  - the restart distances 6 and 15;
  - the half of the script that must be said: a recording of less than half of its script is stopped
    like another recording's script, so cut the script down to what was recorded.
- **The candidate ranking is preliminary and unvalidated.** Margins between the top two takes are
  under 0.02 in most passages, which it reports as close calls. It doesn't judge delivery,
  intonation or facial expression.
- **What counts as a passage comes from the data.** If every attempt at a paragraph stops at the
  same place, that shorter passage is what gets grouped. That's correct for halves recorded
  separately, but it can hide that the script's ending was never said. That case is reported:
  "never said in any take".
- **Single presenter; one face is tracked.** There is no lip-sync or speaker check.
- **Close-ups upscale.** The output is 720 wide, as the references are, so medium and close shots of
  a 1080-wide recording are scaled down. An ECU crops about 540 px and scales it up 1.33×, which is
  slightly soft.
- **The framing sees the face 5 times a second.** A shot shorter than 0.2 s takes the two nearest
  samples. Without a face, a shot is framed as if centred, and its take is flagged.
- **One colour correction for the whole picture.** Every shot and every pixel gets the same
  correction: there is no shot matching, no selective change but the skin smoothing, and no LUT
  files. Temperature and tint use this engine's own scale, not Kelvin.
- **The skin smoothing finds skin by its redness alone.** That holds in this room's light, where
  little else is red. A skin-toned wall, wood or brown hair would be smoothed too, and skin in a
  strongly blue light would be left out. The face detector the analysis already runs (YuNet) could
  draw the mask instead.
- **One sound for the whole reel, fitted by measurement.** Four filters, a gate and one compressor,
  the same for every scene. The gate works only between words: noise under the speech stays, and a
  noise louder than its threshold opens it. There is no noise reduction, de-essing or room correction.
- **Pace counts syllables by rule**, not from a pronunciation dictionary. It is about ±10% a word,
  less over a scene, and it measures speech rate only, not perceived energy.

## Layout

```
engine/
  __main__.py          command line (`reel`)
  config.py            settings (Pydantic, TOML) and input discovery
  project.py           projects: making one (`reel new`), checking a recording, finding the one `--project` names
  script.py            the script, from Markdown, text or subtitles → paragraphs, sentences, normalised tokens
  language.py          what depends on the language spoken: how words are compared, fillers, pace, and the doubt that it is the one chosen
  progress.py          how far a long piece of work is, as lines of the log, which the page shows
  ffmpeg.py            ffprobe / ffmpeg: how they are run, probe, audio extraction, frame reading
  download_models.py   the models that the analysis and the cover need: whether they are here and whole, and fetching them
  assets/              the captions' font (Geist ExtraBold) and its licence (OFL)
  analysis/            finds the takes, plans the cuts
    stages.py          stages, caching, starting the edit
    phone_video.py     an ordinary copy of a recording that is on its side, in HDR, in HEVC or of an uneven frame rate
    loudness.py        envelope, levels, silences, edge refinement
    transcribe.py      chunking, Parakeet transcription
    visual.py          shot cuts, faces and eyes, motion, brightness
    write_script.py    the script made from the transcript, when none is given
    match_script.py    global jump alignment of speech to script
    takes.py           each take with its measurements, and what a person should look at; the whole way to these
    attempts.py        which words are one attempt at the script: the take gap, restarts, remarks
    passages.py        the passages that the takes repeat, and what each take has of one
    boundaries.py      where takes, sentences, pauses and shots end, and how sure that is
    recording.py       what these four ask of a recording: the words with their places in the script, the sound, the picture
    rank_takes.py      preliminary take ranking
    scenes.py          scenes.json and the automatic cut.json: usable takes, their cuts, framing and speeds
    cuts.py            clips (pauses shortened) and shots (beats, splits) of a take
    framing.py         static crops at framing levels, holds, push-in zooms
    caption_words.py   the words of the captions: which ones, how they are spelled, and when they are heard
    voice_sound.py     the sound proposal: EQ and compressor fitted to the references, the gate; voice.wav
    report.py          CSV / Markdown / contact sheets / review.html
    evaluate.py        comparison with a ground truth, or with another analysis
  creative/            the ideas, and the cover
    brief.py           the creative analysis: the brief Claude starts from (`reel creative brief`)
    check.py           the check of the overlays and sounds (`reel creative check`)
    ideas.py           the run that waits for Claude's ideas: the folder it works in, and bringing back what it made
    claude_requests.py what Claude asks for in the conversation: a look, changes to the edit, a search, a cover (`reel ask`)
    claude_scenes.py   the step Scenes for Claude: how it works there, what it reads, and whether a change fits
    claude_creative.py the same of the step Creative
    make_assets.py     an icon, a scene or a sound from a list that Claude sends
    web_search.py      the logos and memes that Claude finds on the web, and the pages of the news that the user linked
    news_article.py    an article for the split screen: its page with the marker, and the check that its words are the article's
    cover.py           the cover: the photo, the cut-out (on macOS with assets/person_mask.js), the headline, the stickers
    skill/             what Claude works by when it makes the ideas: the instructions (SKILL.md), and the pens (hand.py, styles.py)
  video/               what an edit looks and sounds like, and the final video
    timeline.py        what plays on which frame of the reel, and when each word is heard: worked out from the edit, and never saved
    render.py          output/edit/ -> output/reel.mp4 (reel-4k.mp4 at 4K, reel-1080.mp4 at 1080p): the skin smoothing, the colour, the sound, the overlays, the captions
    captions.py        the captions: their pages, the drawing and the .srt
    check_captions.py  the check of the captions: a fresh transcription of the finished reel
    overlays.py        the overlays: their pictures and GIFs, places by the head, entrances and confetti, as overlays.json says
    sfx.py             the sound effects: what the library's sounds go with, proposing them (`reel sfx`), and mixing them over the voice, as sfx.json says
    OVERLAYS.md        how to write an overlay, how they are drawn, and what the reference reels do
    SFX.md             how to propose and write sound effects, how they are mixed, and the library's sounds and licences
```

`tests/engine/` has a file for each part. `test_takes.py` there makes a recording and goes the whole way with it: takes, cuts, framing, colour, sound.
`tests/check_render.py` measures a render against the reference reels. The downloaded models are in `.data/models/`, which is not in version control.
