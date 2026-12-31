# Sound effects: short sounds over the voice

Every sound effect is an entry in `output/edit/sfx.json`. The render plays what the entries say and knows no particular
sound or moment: a new effect is a new entry, never new code. The voice stays as it is: the effects are mixed on top.

The file is separate from the overlays' (`overlays.json`, [OVERLAYS.md](OVERLAYS.md)), and an effect can follow an
overlay. `reel analyze` starts it empty, `reel sfx` proposes effects into it, and you or an AI agent change them.

With `--project`, for a reel with a folder of its own ([Projects](README.md#projects)), read `projects/<slug>/edit/` for
`output/edit/` and `projects/<slug>/analysis/sounds.json` for `output/sounds.json`. The library is the same one.

**Contents**: [Proposing effects](#proposing-effects), [Adding an effect by hand](#adding-an-effect-by-hand),
[How they are mixed](#how-they-are-mixed), [The library](#the-library), [What the reference reels do](#what-the-reference-reels-do)

## Proposing effects

Once the overlays are in the edit:

```bash
uv run reel sfx      # library/sfx/ -> output/sounds.json -> output/edit/sfx.json, and the sounds it uses -> output/edit/sfx/
uv run reel render
```

It puts the sounds of `library/sfx/` on the moments they go with. `output/sounds.json`, which the analysis makes from the
sounds ([The library](#the-library)), says which moments, with these cues:

| cue | the moment | what it reads |
|---|---|---|
| `confetti` | an icon lands with its confetti | `overlays.json` |
| `meme` | a meme, or a picture over the face (`overlapping`), lands while nothing is said: a joke or a reaction | `overlays.json`, the words' times |
| `reveal` | any overlay that fades in: it shows, rather than lands | `overlays.json` |
| `graphic` | any overlay that slides in lands | `overlays.json` |
| an emoji: `💰` | a text that shows it lands | `overlays.json` |
| words: `in the comments` | they have just been said, or an overlay that shows them lands (or an icon named so) | `cut.json`, `overlays.json` |
| `beat` | the cut to a close-up on stressed words | `cut.json` |
| `zoom` | a slow zoom starts | `cut.json` |
| `scene` | the cut to another scene | `cut.json` |

- **Few of them.** Two proposals are never within 4 s of each other (`APART_S` in `sfx.py`). The sounds that come first
  in `sounds.json` go first: the most telling ones.
- **Yours stay.** Running it again replaces the entries it proposed (`"by": "auto"`) and keeps yours (`"by": "user"`),
  and proposes nothing within 4 s of them. To keep a proposal you changed, set its `by` to `user`.
- **No sound goes with `beat`, `zoom` or `scene` so far**, to keep them few: the reference reels have no sound effects.

It matches cues and does not judge the joke: read the list it prints, and delete what does not help.

## Adding an effect by hand

1. **Put the sound** in `output/edit/sfx/`: a `.wav`, `.mp3`, `.m4a`, `.aac`, `.ogg`, `.opus`, `.flac` or `.aiff`, mono or
   stereo, at any level. The silence it starts with does not count.
2. **Add the entry.** Only `asset` and one of `at`, `overlay`, `words` and `scene` are needed:

   ```json
   {
    "effects": [
     {"asset": "sfx/sparkle.wav", "overlay": "overlays/claude.svg", "event": "landed", "volume": -12},
     {"asset": "sfx/pop2.wav", "words": "makes Claude", "event": "end", "offset": 0.1},
     {"asset": "sfx/rain.wav", "scene": "G03", "dur": 6, "play": "loop", "volume": -24, "fade_in": 1, "fade_out": 1.5}
    ]
   }
   ```

3. **Run `reel render`.** It checks the whole file, and reads every sound, before the first frame. A mistake stops it and
   names the entry (`effects.0` is the first). The log says from when to when each effect plays. One whose moment is not
   in the reel is left out, and the log says so.

| field | default | what |
|---|---|---|
| `asset` | needed | the sound, from the edit folder: `sfx/sparkle.wav` |
| `at` | one of these four | a second **of the recording**, as an overlay's `at` |
| `overlay` | | an overlay, as `overlays.json` has it: its `asset`, or its `text`. The effect moves with it |
| `words` | | words said one after the other. Capitals and punctuation do not count |
| `scene` | | a scene of `cut.json`: `G05` |
| `nth` | `1` | which one, when the overlay is in `overlays.json`, or the words are said in the reel, more than once |
| `event` | `start` | the moment of the overlay, words or scene: its `start`, its `end` or, for an overlay, when it has `landed`: it is in place, and its confetti bursts |
| `offset` | `0` | seconds of the reel after that moment, or before it when negative |
| `dur` | the whole sound | how long it plays, in seconds of the reel: it stops at the moment + `offset` + `dur` |
| `volume` | `-14` | dB against the voice, up to 6: at `0` its loudest 0.4 s is as loud as the voice, whatever the level of its file. A click needs about 5 dB less than a bell to seem as loud, as it is over before that: the analysis allows for it in the volumes it gives |
| `fade_in`, `fade_out` | `0` | seconds. Without them, 2.5 ms, which only keeps the ends from clicking |
| `play` | `once` | `once`, or `loop`: the file over and over, for its `dur` |
| `by` | `user` | whether anybody decided on it: `auto`, proposed, which the next `reel sfx` replaces; `user`, kept, or made by hand |
| `note` | `""` | for whoever reads the file: what it is on, whose sound it is |

Effects may overlap, each other and the voice. The page plays them in its preview, with the overlays, once the
check has mixed them; the exact mix is in an export. The same format for a program is `reel_ir.SoundEffects.model_json_schema()`.

## How they are mixed

`reel_pipeline/sfx.py` does it at the end of the render:

1. The voice goes through its own chain, to its loudness and limiter, exactly as without effects
   ([Sound](README.md#sound)). With no effects, the sound of the reel is the same, bit for bit.
2. Each effect is set against the voice's loudness (`loudness` in `sound.json`) and placed at its moment.
3. The effects are added to the voice. Where the sum would pass -1 dBFS, only the effects are turned down, for those few
   milliseconds, however many there are. So nothing clips, and no effect ever turns the voice down.
4. The sum is encoded, once.

`reel render` then transcribes the finished reel, effects included, and compares it with the captions
([Captions](README.md#captions)): a word that an effect covers shows up there.

## The library

`library/sfx/`, at the root of the repository, holds the sounds, for this video and the next ones. **To add one, put the file
there, named for what it goes with:** `coin-drop.wav`. There is no list to fill in.

| a word of its name | what it goes with |
|---|---|
| `sparkle`, `confetti`, `celebration`, `party`, `tada` | `confetti`, 🎉 🎊 🥳 🏆 🥇 ✨ 🎁 🍾 |
| `thumb`, `like`, `follow`, `subscribe` | 👍 ❤️, and the words `in the comments`, `leave a comment`, `leave a like`, `hit follow`, `follow me`, `follow for more`, `subscribe`, `link in bio` |
| `cash`, `money`, `coin` | 💰 💵 💸 🤑 💶 💷 🪙 💳 🏦 |
| `reveal`, `angel`, `choir` | `reveal` |
| `pop` | `meme`, `graphic` |
| `meme`, `graphic`, `beat`, `zoom`, `scene` | the cue of that name |

The first row that fits counts (`NAMES` in `sfx.py`). A sound whose name has none of these words is never proposed, only there
to be used by hand, and the log says so. The analysis goes by the name: it does not recognise a sound by listening to it.

`reel analyze` and `reel sfx` both analyse the folder, in about a second, and write what they find into `output/sounds.json`:

| field | what | how it is known |
|---|---|---|
| `file` | the sound | |
| `on` | the cues it goes with | by its name, as above |
| `seconds` | how long it is heard | without the silence before and after it |
| `volume` | what its effects start with (see the fields above) | measured, for all the sounds to seem about as loud: the loudest 1/8 s of each, in dB(A), is 13 dB under the voice's loudness. Never above -12 |
| `credit` | where it is from, and its licence | from its tags and, on macOS, the address it was downloaded from. What the file does not say, `credit` says is missing |
| `by` | `auto`, or `user` for an entry you changed | the analysis replaces its own entries and keeps yours |

The most telling sounds come first. Of two for the same moments, one whose file says it is CC0 comes first, as it needs no
credit.

The library is yours, so it is not in this repository. These six are a beginning, and free:

| file | what | from | licence |
|---|---|---|---|
| `sparkle.wav` | a quick run of small bells | [Gem Sparkle](https://freesound.org/s/878614/) by Qvantor | CC0 |
| `thumb-up.wav` | a like button's click | [Like Button Click - Thumbs Up Feedback SFX](https://freesound.org/s/714568/) by LilMati | CC0 |
| `cash-in.wav` | one strike of a bell | [bell ding 1](https://freesound.org/s/611113/) by 5ro4 | CC0 |
| `angel-reveal.wav` | a choir of angels, swelling | [Angel Reveal](https://freesound.org/s/608892/) by MarknKris1996 | CC0 |
| `pop2.wav` | a short pop | [Pop in sfx](https://freesound.org/s/824189/) by Sadiquecat | CC0 |
| `pop.mp3` | a quicker, brighter pop | [VS Pop_5](https://freesound.org/s/463395/) by Vilkas_Sound | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

The licences are as the sounds' pages said on 22 December 2026. Cut off the silence that a file starts with. CC0 asks for nothing. **CC BY asks for a credit where the
reel is posted.** `pop2.wav` always goes before `pop.mp3`, so that one is never proposed while both are there. If you use it
by hand, credit its author.

## What the reference reels do

They have no sound effects at all ([OVERLAYS.md](OVERLAYS.md#the-logic)): nothing in their sound marks the 56 visual events.
So when to use one, and how loud, are choices made here and not measured from the references: 12 to 18 dB under the voice,
and of what `reel sfx` proposes, one every 4 s at most. The creative analysis goes by its own rule: a sound with every icon (`.claude/skills/creative-analysis/SKILL.md`), and so
does Claude with each icon that it adds for a wish ([`reel ask`](README.md#asking-for-a-change)).
