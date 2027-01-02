# Overlays: icons, texts and memes over the talking head

Every overlay is an entry in `output/edit/overlays.json`. The render draws what the entries say and knows no
particular icon, text, meme or moment: a new overlay is a new entry, with an SVG or PNG for an icon and an animated GIF
or a still PNG for a meme, never new code.
The file is yours, or an AI agent's, to write: `reel analyze` starts it empty and never changes it.
In a [project](../README.md#projects), read `projects/<slug>/edit/` for `output/edit/`.

**Contents**: [Adding an overlay](#adding-an-overlay), [Memes](#memes), [Articles](#articles), [How they are drawn](#how-they-are-drawn),
[What the reference reels do](#what-the-reference-reels-do)

## Adding an overlay

1. **Choose the words it goes with**, spelled as the captions have them: two or three that the reel says once, and that
   every take of the scene says. This prints what each scene says:

   ```bash
   uv run python -c "import json; [print(s['scene'], ' '.join(w['text'] for w in s['words'])) for s in json.load(open('output/edit/cut.json'))['scenes']]"
   ```

2. **For an icon or a meme, add its picture** to `output/edit/overlays/`. For an icon, an SVG (sharp at any size, 4K too),
   or a PNG with a transparent background: its empty margins do not count. For a meme, an animated GIF or
   a still PNG ([which one, and how it is cropped](#memes)).
3. **Add the entry.** Only `type`, `words` (or `at`) and the `asset` or `text` are needed, and a meme's `layout`:

   ```json
   {
    "overlays": [
     {"type": "icon", "asset": "overlays/claude.svg", "words": "makes Claude", "until": "cut", "width": 0.5, "side": "right", "confetti": true},
     {"type": "text", "text": "not AGI 🤯", "words": "not AGI", "width": 0.6, "side": "top"},
     {"type": "text", "text": "💰", "words": "not AGI", "position": "tracking", "offset": [0.33, 0.25], "width": 0.17, "enter": "fade-in"},
     {"type": "meme", "asset": "overlays/shrug.gif", "layout": "top-half", "words": "nobody knows", "event": "end", "until": "scene", "side": "top"}
    ]
   }
   ```

4. **Run `reel render`.** It checks the whole file before the first frame. A mistake stops it and names the entry
   (`overlays.0` is the first), the field and what it accepts. The log says when each overlay shows in the reel.

| field | default | what |
|---|---|---|
| `type` | needed | `icon`, `text` or `meme` |
| `asset` | needed for an icon and a meme | the picture, from the edit folder: `overlays/claude.svg`. An `.svg` or a `.png` for an icon, a `.gif` or a `.png` for a meme |
| `layout` | needed for a meme | the part of the frame it covers: `full-screen`, `top-half` or `centred` ([Memes](#memes)) |
| `pattern` | none | for a meme: what shows where its picture is clear, as around the page of an [article](#articles). A picture from the edit folder, `overlays/pattern-stars.png` (a `.png`, a `.jpg` or a `.webp`): as wide as the meme's part of the frame, side by side as often as it takes, and it moves to the lower right all the time |
| `text` | needed for a text | one line in the captions' style: words, emoji or both. A character that is not in the captions' font nor an emoji (✓, ★, 你) is refused |
| `words` | one of these two | when it appears: as these words start, said one after the other. Capitals and punctuation do not count. It stays on them whatever moves: another take, speed or trim |
| `at` | | or a second **of the recording**, like every time in the edit, for what belongs to one take. When its scene plays another, the render leaves it out and says so |
| `nth` | `1` | which time, when the reel says the `words` more than once |
| `event` | `start` | which moment of the `words`: their `start`; their `end`, for a reaction in the pause after them; or the `cut` nearest to their start, up to 1 s from it |
| `until` | | until when it stays: `cut`, the next cut, but for a second at least; `scene`, the end of its scene; or words, the next time they are said. Until a cut or its scene's end, it moves with them |
| `dur` | `2` | or how long, in seconds of the reel, its entrance included |
| `position` | `above` | for an icon or a text, as the next two. `above`: above the head, or partly over it where the picture is higher than the room there: nothing leaves the frame. `overlapping`: over the head, centred on the face. Both keep still, and are placed again when the shot changes. `tracking`: starts above the head and follows it, larger as it comes closer |
| `path` | none | for an icon or a text that goes with something else than the head, a hand: the places its centre goes through, instead of `position`. They are those of one take, so it goes with `at`. Each is `[second of the recording, x, y]`, `x` and `y` as shares of the recording's frame: `[[120.76, 0.38, 0.66], [121.38, 0.58, 0.82]]`. Straight from one to the next, a point every frame or two where the hand moves fast |
| `offset` | `[0, 0]` | moves it from there, right and down, by shares of the frame's width and height: `[0.1, -0.05]` is 72 px right and 64 px up on 720×1280. With `tracking` it keeps this place by the head: `[0.33, 0.25]` is about beside it |
| `width` | `0.3` | how wide, as a share of the frame's width. The height follows the picture |
| `enter` | `slide-in` | `slide-in`, from outside the frame, or `fade-in`. There is no way to have none |
| `side` | `left` | the edge a slide comes from: `left`, `right`, `top` or `bottom` |
| `enter_dur` | `0.4` | how long the entrance takes, in seconds: 0.2 or more, and less than `dur` |
| `exit_dur` | `0.2` | how long the fade at its end takes, in seconds. `0`: none, it stays whole and goes with the cut, like the references' memes |
| `confetti` | `false` | for an icon only: a burst from behind it as it lands, fading until the icon goes. It needs a `dur` of about 2 s to play out |
| `by` | `user` | whether anybody decided on it: `auto`, proposed and not looked at yet; `user`, kept, or made by hand. It draws the same |
| `note` | `""` | for whoever reads the file: the word it is on, where the picture is from |

**Near a cut, with the cut.** Words within 0.25 s of a cut (`NEAR_S` in `overlays.py`) count as on it: what comes in or
goes with them does so on the cut, not a few frames beside it. It never comes in on the cut to another scene, though.

An icon or a text stays whole, 5 % from the edges of the frame when it fits. Every overlay is under the captions.
Overlays on screen together are drawn in the file's order and may cover each other: `offset` moves icons and texts apart.
The same format for a program is `shared.Overlays.model_json_schema()`.

## Memes

A meme is an animated GIF, or a still picture (a PNG), over one part of the frame:

| `layout` | what it covers | made for | what a GIF keeps |
|---|---|---|---|
| `full-screen` | the whole frame, 9:16: nothing of the footage shows | vertical GIFs | 9:16: all of it. 4:5: 70 % of its width |
| `top-half` | the upper half, 9:8. The presenter stays in view in the lower half | horizontal GIFs | 4:3: 84 % of its width. 16:9: 63 % |
| `centred` | the middle, 76 % of the frame's width and 32 % of its height (about 4:3), over the presenter's face. The footage shows all around | a reaction | 4:3: all of it. 16:9: 75 % of its width |

- **One rule for all three:** the GIF is scaled, never stretched, until it covers its part of the frame. What sticks out
  is cropped, as much on one side as on the other. So choose a GIF with its subject and its text in the middle, or crop
  the file first, as below.
- **It plays from its first frame, at its own pace,** for as long as it is on screen: over again when it is shorter, cut
  off when it is longer. To start it later, trim the file first, as below. What is transparent in it shows white, or
  its `pattern` when the entry names one. A still stays as it is.
- **`top-half` moves the picture down** with the GIF, until the face is in the middle of the lower half, as it would be
  behind the GIF otherwise. The caption goes up to the GIF's lower edge, off the eyes. Both go back during `exit_dur`.
  A `top-half` meme that begins on the frame where another ends with an `exit_dur` of `0` takes over from it: it is in
  place at once, with no entrance, and the picture stays down.
- **It comes and goes like the others:** `enter`, `side`, `enter_dur` and `exit_dur` are the same. A slide from the `top`
  suits `top-half`, and an `exit_dur` of `0` suits a meme that stays until a cut.
- **GIFs are small** (often 270 to 640 px wide), so they look soft, more so at 4K. Take the largest version of a file. A
  WebP or a web page saved under a `.gif` name is refused.
- **A still in another format** (WebP, JPEG) becomes a PNG with `ffmpeg -i in.webp out.png`.

To trim and crop a GIF without losing colours: here 2.4 s from second 1.4, and 294×270 px of the picture from x 93, y 0.
Keep the download as it is in `library/memes/`, and put the result in `output/edit/overlays/`:

```bash
ffmpeg -ss 1.4 -t 2.4 -i in.gif -vf "crop=294:270:93:0,split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1:dither=none" out.gif
```

## Articles

A newspaper's article on a split screen: its page over the top half (who published it, when, the headline, a few of its words), the
presenter in view below, and a marker that goes over the words that matter. It is a `top-half` meme whose picture is drawn from words.

- **In the page**, paste the links into the Creative step: "Do you talk about the news?". Claude finds the moment and the words, and the page is
  drawn. Or write it to Claude: "Show this when I say 700 dollars: https://…", and "Mark the second half instead" draws it again. A page
  that lets no program in, Claude reads in a tab beside the conversation. Where that does not do either (a subscription, say), give Claude its headline
  and the sentence, with the newspaper's name.
- **It is a quotation.** What is shown must be in the article, or in what you pasted, word for word (`…` stands for what is left out):
  anything else is refused. Give it the claim that it backs, 3 seconds or more, and a cut to go on.
- **Its background moves.** The picture is clear around the page, and the entry's `pattern` shows there: a picture that lies side by side as
  often as it takes and goes to the lower right all the time, slowly, so that the words stay easy to read. It is a picture of your
  `library/patterns/` (a `.png`, a `.jpg` or a `.webp` that goes on where it ends, as a wallpaper does): the next one for each article
  of a reel. The edit has its copy, `overlays/pattern-<its file name>`. With no pattern in the library, the page lies on a plain
  colour, which is part of its picture. An article made before the patterns moved has its background in its picture too, and stays as
  it is.
- **By hand**, draw the page, clear around it, then add its entry with the pattern that it lies on. `reel creative check` copies that pattern
  into the edit from `library/patterns/stars.png`:

  ```bash
  uv run python -c "from pathlib import Path; from engine.creative.news_article import Article, draw; Path('output/edit/overlays/article-notes.png').write_bytes(draw(Article(outlet='The Daily Acme', date='1 May 2026', headline='Robots go unread', excerpt='Nobody checks what they write.', highlight='Nobody checks'), clear=True))"
  ```

  ```json
  {"type": "meme", "asset": "overlays/article-notes.png", "pattern": "overlays/pattern-stars.png", "layout": "top-half", "words": "nobody checks", "until": "scene", "side": "top", "exit_dur": 0}
  ```

`engine/creative/news_article.py` draws it, once: a PNG that moves, in Georgia, which macOS and Windows have, or else in the captions' Geist. It plays once
and stays as it ends.

## How they are drawn

`engine/video/overlays.py` does all of it, on each frame, after the colour correction and before the caption:
- **Pictures**: [resvg](https://github.com/linebender/resvg), through
  [resvg-py](https://github.com/baseplate-admin/resvg-py), draws the SVGs, and the texts as SVGs, at the size they show.
- **Places**: `output/edit/faces.json` has the presenter's face 5 times a second, as `reel analyze` found it (not for
  editing). The render takes it through the framing and zoom of the shot. Against a face detector run on every frame,
  the path was about 6 px off on a frame 720 px wide, in the two shots measured.
- **Memes**: ffmpeg reads the GIF, as it reads the footage. Each layout's part of the frame is a line of `AREA`.
- **Patterns**: the picture is scaled once to the width of the meme's part of the frame. On each frame OpenCV lays it side by side
  from where it has got to, between two pixels too (`warpAffine` with `BORDER_WRAP`), so it moves evenly however slow it is: 4 % of its
  width a second, to the right and down (`DRIFT`), back where it began after 25 seconds. The page's preview does the same with a CSS
  background, from the same numbers.
- **Confetti**: the colours and motion of [canvas-confetti](https://github.com/catdad/canvas-confetti) (ISC licence).
- **No animation framework**, as three kinds of overlay and two entrances do not need one.
  [HyperFrames](https://github.com/heygen-com/hyperframes) and [Remotion](https://www.remotion.dev) draw web pages in a
  headless Chrome: a second runtime and a second pass over the video. For more than this (charts, 3D), render the
  graphic there rather than grow this module.

Not supported: videos (B-roll: only GIFs play) and the presenter cut out. Nothing finds the hands: read their places off
the frames and give them as a `path`.
Sound effects have their own file, and can follow an overlay: [SFX.md](SFX.md).

## What the reference reels do

For taste: which overlays the three reference reels show, why, where, how big and how they move. The table says what
they do, not what this app can do: they mostly cut their graphics in and out hard, and here each one has an entrance.

### Sources and method

The three references, A (91.08 s), B (109.84 s) and C (84.40 s), are finished reels about AI by one presenter, all 720×1280 at 25 fps.
They are not in this repository. Every visual event in them was logged frame by frame, 56 in all. For the overlays, these were measured again:
- the words around each overlay, from the references' transcripts, and the voice level in the pauses that
  hold a meme;
- each meme's box against the face box found by the engine's face detector (YuNet), in face widths;
- the name title's and the logos' centres and sizes, as shares of the frame;
- the frames of each meme, sticker, logo and title, to compare the presenter's expression with the graphic.

Times below are reel seconds; `f` numbers are frames (time × 25). An overlay ends on the first frame without it.

### Every overlay in the references

Over the head: drawn over the talking head, which stays on screen. Hard: in or out on one frame, no animation.
None of them has a sound effect (see [The logic](#the-logic)).

| reel | time (frames) | what | trigger (what is said) | where, how big | in, out, motion |
|---|---|---|---|---|---|
| A | 7.04-11.52 (f176-287) | name title: the first name + emoji cycle | the cut on the presenter's own name | name x 155-553, y 118-201 px (caps 82 px); emoji ~124 px, centred x 360, top y 225 | hard in on the cut; the emoji cycles ⬇️ 10 frames, then an item about the presenter 5 frames; cut off by the next edit |
| A | 28.64-35.48 (f716-886) | data card (McKinsey chart) | "McKinsey found ..." (in within 2 frames of the name) | top: x 5.8-94.2 %, y 9.9-37.7 % | hard; out at the end of the claim |
| A | 35.48-37.84 (f887-945) | meme inset (Whiplash clip, its own subtitle) | the reaction to the claim | replaces the card in place: x 20.6-79.3 %, y 10.3-43.3 % | hard; a muted video |
| A | 54.20-57.84 (f1355-1445) | split layout + data card | "MIT found ..." | head re-framed into the lower half, card over the top | hard |
| B | 7.00-11.00 (f175-274) | name title | the cut on the name | as in A | as in A; cut off by a gag composite |
| B | 15.84-16.16 (f396-403) | '1' | the onset of "one," | at the raised index finger: centre 39.6 %, 56.7 %, 85 px tall | hard, 8 frames |
| B | 18.96-19.20 (f474-479) | 'Yeah?' sticker | "yeah," on an ECU beat | starts at chin level, centre (447, 748) px | 6 frames: starts turned -38°, then +55.5 px right and +25.4° clockwise a frame, out of the frame |
| B | 26.08-26.20 (f652-654) | giant '%' | "percent" | x 10-77 %, y 65-96 %, under the caption | hard, 3 frames |
| B | 33.64, 48.24, 60.48, 86.08 (3 frames each) | finger counts: one '1' per raised finger | the list numbers two to five, said with the fingers | ~55×95 px at each fingertip, tilted with the finger | hard, 3 frames |
| B | 57.96-58.16 (f1449-1453) | Troll Face (a cut-out) | the pause after a punchline (presenter grinning) | over the face: 1.49 face widths wide, centred on it | hard, 5 frames, static |
| B | 92.12-97.44 (f2303-2435) | data card (shadow AI chart) | "... more than 90% ..." (in 0.04 s before '90%') | full width, y 8-32 % | hard; out at the end of the claim |
| B | 103.48-103.68 (f2587-2591) | side-eye girl (a video) | the pause after a jab (a skeptical look) | over the head, full width (1.65 face widths), y 8-74 % | hard, 5 frames |
| C | 5.56-9.52 (f139-237) | name title | the cut on the name | as in A | as in A; cut off by an ECU |
| C | 20.68-20.92, 35.40-35.64, 77.92-78.16 | 'Yeah?' sticker (3) | a spoken "yeah?" on an ECU beat (the transcript misses it) | as in B | as in B, frame for frame |
| C | 25.44-26.44 (f636-660) | ouroboros picture, two states | one word, then another | x 8.5-55.4 %, y 16.5-34.9 % | hard; the picture changes on the second word |
| C | 31.40-31.64 (f785-790) | logo burst (Lovable) | 0.14 s after "Lovable" | over the presenter, centre ~50 %, 43 %, semi-transparent | 6 frames: twice as wide by frame 4, fading out |
| C | 58.04-59.88 (f1451-1496) | logo stack: Claude, Lovable, Cursor | the three names in a row: each within 1 frame of its name | Claude top left x 98-328, y 108-338 px; Cursor top right x 60-82 %, y 16-33 %; Lovable bottom left x 24-42 %, y 61-79 %, ~50 % opacity | hard; all cleared by the next cut |
| C | 63.40-67.44 (f1585-1685) | article screenshot + presenter cut-out | 0.10 s before "Anthropic announced ..." | the screenshot fills the frame; the cut-out bottom left | the cut-out slides in from the left over 6 frames |
| C | 70.64-70.96 (f1766-1773) | Fry, "Not sure if" | the pause after a question to the viewer, where a zoom-in ends | over the eyes: 1.60 face widths wide, centred 0.30 face widths above the face's centre | hard, 8 frames; ends with the cut at f1774 |

Replacing the picture rather than drawing over it, of which this app does GIFs only, in [three layouts](#memes):
full-frame B-roll (12 inserts, 0.48-2.24 s), gag composites (the presenter cut out onto a palace or a yacht),
full-width meme bands (y 24-76 %, 0.9-2.6 s: three) and the 11.16 s call-to-action module, identical in all three.

### The logic

What the overlays have in common, beyond the table:

- **Each one illustrates something said.** A word graphic or logo appears with its word, within 0.1 s of its
  onset (a logo within 1 frame), and stays until the next cut or the end of the claim. None appears at random
  or for decoration.
- **Memes are reactions, in silence.** All three sit in a true pause (the voice at about -54 dB) right after a
  punchline or a jab, and the presenter's own face before it already shows the reaction (a grin before the
  Troll Face, a skeptical look before the side-eye). They cover the face, last 5-8 frames, have no caption
  under them and go with the next word (at most 2 frames after it starts) or with a cut. The side-eye in B
  comes right after an ECU beat; the Fry in C ends a zoom-in, and the cut comes right after it.
- **A cited claim gets its evidence.** A named source or figure ("McKinsey found", "MIT found", "more than
  90%", "Anthropic announced") brings a card or screenshot for the whole claim, 3.6-6.8 s, in the top
  third, with the head below it.
- **Emoji appear only in the name title.** Never next to a word, never in the captions.
- **Fixed in the frame.** Nothing follows the face; the '1' and the finger counts are placed at the
  fingertips. Memes are placed on the face when they appear and stay there.
- **Captions on top.** The captions are over every graphic; no graphic covers the eyes, except the memes,
  which are about the face.
- **Hard in, hard out**, except six animations: the sticker's fly-off, the call to action's pop (15 % → 68 %
  → 103 % → 110 % → 100 % over 5 frames, and back), its countdown ring, the logo burst, the cut-out's slide-in
  and the title's emoji cycle.
- **No sound effects.** At all 56 visual events, the high band (6-16 kHz: clicks, pops, whooshes) and the low
  band (20-90 Hz: booms, thuds) stay within normal speech (z ≤ +2.7); the clips are muted (but one gag), and
  there is no music under the talking head.
