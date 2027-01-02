# UX: four steps from a recording to a finished reel

For whoever works on the page. The people who use it talk to a camera and want to post it: they have never edited a video, and know
nothing of what runs underneath. This file owns the flow, the words on the screens and the error texts; [design.md](design.md) owns the
look, [contracts.md](contracts.md) the files, the commands and the routes.

## The rules

1. **One thing at a time.** Four steps: Upload, Scenes, Creative, Export. They stand at the top of every page, with where you are and what
   is behind you. Every step is laid out the same: the preview on the left, and beside it what there is to do and the controls for it. One big
   button leads on, at the bottom right, and says where to. Every step that was reached can be gone back to.
   Most people will use it on their phone: every step is laid out for one hand first, with the preview on top, and a wide window adds to that
   ([design.md](design.md), "In one hand").
2. **Show it.** The video as it will be is on every step after the first, and a change plays at its spot: the cut, the take, the idea.
   No tables, and no numbers but times and a scene's speed.
3. **Say it in your own words.** The page has no chat: it stands beside a conversation with Claude, the one that
   opened it, and that is where they write. Claude sees where the video stands and what is open in the page, so "this cut" is enough. It can do
   what the buttons do and more, the page plays what it did, and that is undone like anything else. The page starts no Claude of its own: what it
   wants of Claude (the ideas, a cover, the news) goes to that same conversation. Where nobody hears it, it gives the sentence to write there.
4. **Claude proposes, the user decides.** Every idea can be watched, kept, removed and put back.
5. **Nothing technical.** What only some need is behind a button (Color, Smoothness), what few need behind a fold in there. Settings that
   nobody can judge (the voice's EQ, the model, the budget) are not on the page: the engine's own choice holds.
6. **Nothing is lost.** Changes save themselves. Undo goes back step by step. What is left out or removed can be put back.
7. **Waiting is honest.** It says what it is doing and about how long, can be stopped, goes on when the page is left, and leads on by itself.

## The steps

### 1. Upload: `/`, then `/p/<reel>/analysis`

- In the place of the preview a field to drop the video on, all of which is the button that chooses one. Beside it the transcript, a file or pasted,
  marked optional. Both are copied into `input/`.
- The upload starts at once and is checked at its end (a picture, a sound, enough room). What is wrong is said there. While it runs it
  says how far it is, and to keep the page open.
- **You speak**, under the transcript: English, or what was chosen last, out of 25 languages. One whose tool is not on this computer yet says in a dialog
  that it needs a download, how big it is, and that it covers all the languages but English. Nothing is fetched before a yes, and Cancel
  leaves the choice as it was. A language that nobody has tried with a real video is marked (beta).
- **If it was forgotten**: when the video does not sound like the language chosen, the analysis stops there, and the page asks which one it is.
  It never changes that by itself, as a strong accent sounds much the same, and it asks once.
- **Analyze scenes** can be pressed while the video is still on its way. It starts the analysis, and Scenes opens when that is done.
  The first time on a computer, the tools for listening and seeing are fetched before. A phone's video is prepared first, which takes longer
  than all the rest. Both say how far they are.
- *Your videos*, below: each opens where it was left. In every step a link right under the video leads back to them. On a phone and in a low window the
  wordmark alone does.
- Gone back to later, it says how many scenes came from how many takes, and has the one thing to correct here: a word in the captions. In that
  text, what the analysis left out stands in brackets.

### 2. Scenes: `/p/<reel>/scenes`

The scenes in their order, beside the video, which stays while they move (in one hand: under it). At the bottom a bar with Undo and Next.

- **I left out 3 sentences that sounded like remarks or repeats**, a fold above the scenes: where nobody gave a script, the analysis may take for
  one what was meant. Each that does not play stands there with its time in the uploaded video and **Put it back**, which works the scenes out
  again, in seconds, and plays it where it is now. What the user cuts out themselves is not among them. With nothing left out there is no fold.
- **Watch this cut**, between two scenes, plays the passage from one to the next.
- **A scene** opens to its first and last picture, each with Earlier and Later (a quarter of a second); to its takes, each of which can be
  watched and used instead; to its speed; and to leaving it out.
- **Speed** is a slider from 1× to 1.2×. It stands at the take's automatic speed, and says so, until it is moved; *Automatic speed* then leads back. The
  scene plays when the slider is let go. Another take comes with its own automatic speed.
- **Color** and **Smoothness**, two buttons at the video, open a dialog each, beside the video (in one hand: under it), which stays in sight and can
  be played. Color: six looks, five sliders, the rest behind Fine-tune, and comparing with how it was filmed. Smoothness: Calm, Balanced or Lively, and
  three sliders (close-ups, slow zooms, pauses).
- **Claude, in the conversation,** cuts, extends, takes out silences, changes takes, speed, framing, color, sound and smoothness, and corrects a
  word in the captions. A note above the scenes says so, with two examples that fit what is open.

### 3. Creative: `/p/<reel>/creative`

- **Analyze**: Claude looks for the moments for memes, emojis, icons, animations and sounds, as the reference reels have them. 10 to 15 minutes,
  beside the conversation, which goes on meanwhile. The page says what Claude is at. *Skip this step* goes on without.
- **Icon style**: a card for each, with a wand drawn in it, Hand-drawn (unless the other is chosen) and 8-bit.
- **Do you talk about the news?**, optional: the links to the articles, pasted one by one or all together, 12 at the most: one too many stays in
  the field. Each shows on a split screen while the video speaks of it, with the words that matter marked. Later they are in the fold **News
  articles** above the ideas, each with when it shows, or in a sentence why it does not. A link that is added there comes in with *Show it in my
  video*, without a new Analyze.
- Then the ideas, each with its picture in place, what it is and when it comes (in one hand: a row each, with a small picture). Tapping one plays its moment and says why it is there.
  **Keep** and **Remove** on each, **Keep all** above; going on keeps what was not decided. Removed ones stay in a fold, with **Put back**.
- **Claude finds logos and memes on the web** by itself, and **asks you for a file** only where it found none: where to look for it, and a place to
  drop it.
- **Claude, in the conversation,** changes, removes and adds ideas ("Make this faster", "Add a troll face here"), draws simple pictures itself, finds
  memes and logos on the web, shows an article that is linked there, and asks for the rest. An icon that it adds comes in with a sound.
- **More ideas** runs it again, in the same icon style or the other: what was kept stays as it is.

### 4. Export: `/p/<reel>/export`

- The whole video once more, and beside it two cards: the video and its cover.
- **Export video**: in 4K, with the time left. Then *Show in Finder* and *Watch it*, words in the captions that may be wrong, and the credit a
  sound asks for. After a later change it offers to export again.
- **Generate cover**: a moment, a headline and a sticker, chosen by Claude. The words can be changed, or another one asked for. Where no
  conversation hears the page, it makes a plain one from the first words, says so, and gives the sentence that asks Claude for one.
- Where the page is not open on a Mac there is no Finder to show it in: *Save the video* and *Save the picture* take its place.

### Beside the path

| what | what the page does |
|---|---|
| something else is running | the button waits, with what for; one thing at a time runs on the computer. Only "Updating the preview…" makes room: it stops for what is started, and comes after it |
| it failed, or was cut off | the sentence from the table below, and Try again; what was there before stays |
| a sentence that is put back fits no scene | it says so, and that Claude in the chat can make the scene next to it longer |
| the scenes were worked out again since the step Scenes was opened, in another window or by a command | the next change, or Next, shows the new ones and says so. What the user cut stays where it still fits, a take or a speed that they chose just then does not. Undo starts over |
| the same since the step Creative was opened, also when the user went on there while a sentence is put back | the video goes on with the new ones by itself, or with the next change where the page did not see the work, as after a command. The ideas move along. Nothing else changes there, and Undo stays |
| a scene was changed, and the user went past Creative to Export. Or the scenes were worked out again while Export is open | the ideas are drawn again by themselves, once, with "Updating the preview…" in the bar. Then they stand where the finished video has them |
| a step cannot be opened | the sentence from the table below stays, with Try again |
| the recording was moved | the steps stay open, with where it was |
| one edit alone (`reel-ui --edit`) | Scenes and Export only, and no word of Claude |
| no conversation hears the page | what needs Claude gives the sentence to write there, with Copy |
| the app was closed | a note over the bar at the bottom says so, and goes when it answers again |

Keys: Space plays and pauses, ⌘Z or Ctrl+Z undoes. Neither acts while typing, and both have a button. Esc closes a dialog.

Sizes: under 720 px of width the video is on top and the list under it. From 720 px the video stands on the left, beside the list: so it is in the pane
beside a conversation in the Claude app, which is about 800 px wide. The page scrolls at every width, and the video and the bar at the bottom stay.
Only the field for the video goes along where the list "Your videos" is under it.

## Errors

Sentences, with what to do. The server and the commands send exactly these, by code; `{…}` is filled in. Developers: do not write a
second version elsewhere. In the code, `PROBLEMS` (`shared`) has those about a recording or a script, and `TEXT` (`server/errors.py`) those of the server.

| code | text |
|---|---|
| `no_file` | There is no file at {path}. |
| `not_video` | {name} is not a video that can be opened here. A MOV or MP4 file works best. |
| `no_picture` | {name} has no picture, only sound. |
| `no_sound` | {name} has no sound. The takes are found by what you say, so it needs one. |
| `no_ffmpeg` | The tool that reads videos is missing. Ask Claude to open the editor again: that fetches it. |
| `no_models` | The speech and face models are not on this computer yet. |
| `other_language` | This seems to be another language than the one that was chosen. (The page asks instead: "Is this English?") |
| `no_room` | Not enough room on the disk: {free} free, about {needed} needed. |
| `disk_full` | The disk is full. Make room on it, then try again. |
| `not_readable` | This computer did not let the app open {name}. Ask Claude to help you allow it. |
| `bad_script` | There are no spoken words in {name}. |
| `script_type` | {name} is not a .md, .txt, .srt or .vtt file. |
| `recording_moved` | The recording is not where it was: {path}. Put it back there to go on. |
| `recording_changed` | The recording at {path} is not the one this video was made from. Put the original back, or start again with this one. |
| `no_speech` | No sentence was said clearly enough to make a script from. Give a script, and run it again. |
| `busy` | {job} of "{project}" is running. One job at a time: wait for it, or stop it. |
| `job_failed` | {last line of its log} |
| `interrupted` | It was cut off when the app closed. Start it again. |
| `cut_off` | It was cut off before the end. Close other programs, then start it again. |
| `too_slow` | That took too long. Try again when nothing else runs. |
| `not_analysed` | The analysis has not run yet. |
| `scenes_first` | Save the scenes first: that is the button Next in the step Scenes. |
| `refused` | Not saved. {entry}: {why} |
| `changed_elsewhere` | The edit was changed somewhere else since you opened it. Reload to see it; your last change was not saved. |
| `nothing_left` | At least one scene has to stay in the video. |
| `library_type` | {name} does not work here. Use {types}. |
| `too_large` | {name} is too large ({size}; at most {most}). |
| `no_page` | This copy of the editor has no page. Get the complete one, as https://github.com/antonioru/this-must-be-the-reel says, or build the page in a terminal: cd ui && pnpm install && pnpm build |
| `offline` | The app is not answering. Ask Claude to open it again, then try once more. |

These are for Claude to read, in the conversation, and never on the page:

| code | text |
|---|---|
| `no_page_open` | The editor is ready, and no page shows it now. Open {url} in the browser pane, as the skill says, then ask again. |
| `page_busy` | The page is still at work on something. Ask again in a moment. |
| `page_silent` | The page did not answer in time. Look at what it shows, then ask again. |

The page's own, when the browser is the reason:
"This browser cannot play your video. Open the page in Chrome or Safari." · "The video did not start. Press play again." ·
"This browser plays the sound without the voice settings. The exported video has them."

## Words

Say "video", "scene", "take", "cut", "idea", "picture", "sound", "captions", "cover". Never "project", "reel", "recording", "asset", "overlay",
"render", "proposal" or a file's name such as cut.json on a screen. An error may say "recording" for the file that was uploaded, and name it. No exclamation marks but in Claude's
greeting, no praise. American spelling (Color, Analyze).

It is made for talking heads, as its name says, and the start page says so in its title and its first sentence: it must not read as an
editor for any video. The page speaks as "I", as Claude does, not as "we". The conversation beside it is
"the chat": "Tell Claude in the chat".
