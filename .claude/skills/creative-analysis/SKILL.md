---
name: creative-analysis
description: Proposes the overlays (icons, texts, animated scenes, memes) and the sound effects of a reel whose scenes are already picked, makes the pictures and sounds they need, and writes them into the edit's overlays.json and sfx.json. Use when asked for the creative analysis, or the creative pass, of a reel.
argument-hint: "[edit folder, default output/edit]"
---

# The creative analysis of a reel

A reel here is a talking head: one presenter telling a story to the camera, already cut into its scenes, framed,
coloured and captioned. You add the layer on top: the icons, texts, scenes, memes and sounds that make what is said
land harder. Someone then goes through what you propose and keeps or removes each one, so each needs a reason they
can read.

The edit is the folder `$ARGUMENTS`, or `output/edit` when that names none. Paths here are from the root of the
repository.

## What you are given

- **The brief**, in the folder `creative/` beside the edit (`output/creative/brief.md` for `output/edit`): what the reel
  says and when, line by line, with its pauses and its cuts; the script it was recorded from; the logos and
  sounds of the library, and the names of its memes, which are not used again; what the owner kept, and what they turned down, which you do not propose again. Its
  `storyboard/` has the reel's frames, scene by scene, and its `memes/` has a picture of each logo. Look at
  all of them: what the presenter does with their face and hands is half of what you are working with.
  If there is no brief, make it: `.venv/bin/python -m reel_pipeline creative brief --edit <edit>`. If you cannot run
  commands, say that the brief is missing and stop.
- **`apps/pipeline/OVERLAYS.md`**: every field of an overlay, the three layouts of a meme, and what the reference
  reels do with overlays and why. Read all of it before you choose anything.
- **`apps/pipeline/SFX.md`**: the same for the sound effects.
- **A shell, or not.** With one, you draw the icons with the pen ([below](#drawing-an-icon)), make animated scenes
  and sounds ([below](#making-a-scene-or-a-sound)) and run the check yourself. Without one, as when the editor's button
  started you, you ask for what you need in requests ([below](#making-things-without-a-shell)), and the check is run for you.

## What you write

- `overlays.json` and `sfx.json` in the edit; the pictures you draw or make, in its `overlays/`; the sounds you make, in
  its `sfx/`; and the scripts that made them, in `creative/make/` beside the edit. Pictures you make only to look at
  go in `creative/make/` too, not in a temporary folder.
- **`creative/asks.json`** beside the edit, in every run: what you would have used and did not have. A list, `[]` when
  nothing was missing:
  `[{"kind": "logo", "name": "Acme's logo", "why": "It is named, and library/logos/ does not have it.", "words": "I asked Acme"}]`.
  `kind` is `logo`, `meme`, `clip`, `sound`, `screenshot` or `other`; `words` are those of the reel it is for, or left
  out. The owner puts what you name into the library, and the next run has it. A logo or a meme is asked for only after
  [you looked for it](#finding-a-logo-or-a-meme): `why` says what you searched for.
- Nothing else. The cut, the framing, the colour and the voice (`cut.json`, `shots.json`, `color.json`, `sound.json`,
  `faces.json`) are settled, and not yours to change. Run none of `reel`'s commands but `creative brief` and
  `creative check`: `analyze` and `sfx` write over the edit (`reel sfx` replaces every sound marked `auto`, yours too),
  and `render` comes after the review.
- What the two files already hold is someone's work: keep each entry as it is, and add yours around them. Give every
  entry of yours `"by": "auto"`, overlays and sounds alike: it is a proposal, and the next run may replace it.

## Choosing

Start from the story, not from the library. Read the lines, look at the storyboard, and find the moments that carry
the story: the thing being named, the number, the turn, the punchline, the question to the viewer. An overlay earns
its place when the viewer gets the line faster, or feels it more, with it than without. One that only repeats a word
the caption already shows does not.

- **Illustrate what is said, as it is said.** A thing, a name or a number comes in with its words and goes on a cut,
  or when its line is over.
- **The script's own directions come first.** Words in [brackets] in the script are the author asking for something
  on screen at that point: give each one its overlay.
- **Show it happening, where you can.** A line that describes something you could watch (a loading bar that stalls,
  a counter running up, a calendar losing its pages) is carried better by a short animated scene made for that line
  than by an icon: make it.
- **A meme is a reaction, and always a fresh one.** It goes where the presenter's own face already shows it, and only
  where it fits what was just said: no meme is better than a forced one, and a scene made for the line beats a borrowed
  one. Never take one from the library: those are not used again, and an unattended run's check refuses them.
  [Search the web](#finding-a-logo-or-a-meme) for the ones that this reel wants, in every run: two or three in a minute.
- **A news article that the owner linked shows on a split screen**, where the reel speaks of it, before anything else gets
  a place. Whoever started you gives the links, if there are any, and says how an article is made.
- **A company or a product that is named shows its real logo**, at that word. One that the library does not have is
  [on the web](#finding-a-logo-or-a-meme) too.
- **Nothing made up that looks like a fact.** A bill, a chart, a post or a score shows only figures and words that the
  reel or its script gives. Without them, draw it so that nobody reads one: bars, scribbles, a blank.
- **Plenty to look at, little that moves.** How much is [below](#how-much-and-how-big). How it moves: each picture
  comes in simply, sits still and goes on a cut. The person these reels are for had an animation taken out for adding
  "too much movement to the screen", and wants of a sound "a small celebratory accent, not an exaggerated or
  distracting effect", never "sounds just for the sake of having more audio".
- **A sound marks something seen, and every icon has one.** Each icon, a logo too, comes in with a sound of
  its own: short, quiet, and of a kind with the look of the reel's icons. The owner called a reel with a sound on some
  icons and none on the others "partial". A text, a scene or a meme has one where it marks the moment, and none just
  to have one. A library sound plays at the volume the brief gives for it.

## How much, and how big

Go by the owner's own finished reel, measured here. The reference reels in `OVERLAYS.md` show less, smaller, and flash
their memes for a fifth of a second: where the two differ, the owner's reel is the one to follow. It is one reel, so
these are what to aim for and not a quota: a line that is fine alone stays alone.

| | the owner's reel, 64 seconds |
|---|---|
| overlays | 23: one comes in about every 3 seconds |
| on screen | something for two thirds of the time. The presenter is alone for 4 seconds once, never longer. Never more than two things at once |
| an icon or a text | half the frame wide at the median: `width` mostly 0.3 to 0.66, and 0.87 for the two that carry their moment. On screen 1 to 3 seconds, mostly until a cut |
| a scene or a meme | 6, `top-half` or `full-screen`, on screen 1 to 4 seconds. Five were animations made for that reel; none came from the library |
| sounds | 10, each on an overlay, 0.3 to 2.5 seconds long. Eight were made for that reel. The owner has since asked for more: [one with every icon](#choosing) |

- **Take the whole frame where a moment carries it**: the turn, the punchline, the thing the story is about. Scenes that
  all sit in the top half waste the picture.
- **What must be read is large**: each line of it at least 5 % of the frame's height (64 pixels of 1280), on a phone.
- **A scene or a meme is held for at least 1 second.**

The check prints the same measures of your edit in its `HOW MUCH` line.

## Drawing an icon

An icon is an SVG in the edit's `overlays/`. It is seen for a second or two, on a phone, over moving footage: one idea
a picture, bold and simple, a few large shapes and no fine detail.

**Its look is settled.** The owner chose it, and every icon of a reel is drawn in it, as if one hand had made them
all: in this one, unless you are told that the reel is [in 8-bit](#in-8-bit). `hand_examples.png`, beside
this file, shows fifteen of them as large as the 720 wide frame showed them: look at it before you draw.

- A brush-pen line of uneven width, a little wobbly, with corners that overshoot. Nothing is geometric.
- Flat fills in a few colours under that dark line. Amber, orange, purple, cream and brown carry most pictures. Pink
  and red are for the small things (cheeks, a bow, a heart, a cross), and for a whole picture only where the colour is
  its point: the pink notes of a love song, a red target.
- A little texture: short ticks and dots. A face has dot eyes and pink cheeks.
- A cream paper edge around the whole icon, so that it reads over any footage.

**With a shell, the pen draws it**: `hand.py`, beside this file. Its first lines list all it has and what each takes.
One script draws all the icons of a reel, a function each: `creative/make/icons.py` beside the edit
(`output/creative/make/icons.py` for `output/edit`), run from the root. A point is x, y in the icon's own units, y
downwards, anywhere on the page: the file's box fits what was drawn.

    import sys
    sys.path.insert(0, ".claude/skills/creative-analysis")
    from hand import AMBER, CREAM, Hand, rounded

    def mug(h):
        h.line([(194, 96), (238, 104), (236, 150), (194, 160)], 9)  # its handle, behind it: a stroke 9 wide
        h.blob(rounded(50, 60, 150, 140, 24), AMBER)                # round and lumpy: filled, then gone round
        h.dash(78, 94, 80, 16, 3.5, CREAM)                          # shine: a tick about 78, 94 at 80 degrees, 16 long
        h.line([(104, 44), (94, 28), (106, 10)], 5)                 # steam

    h = Hand("mug")                                                 # the name is the seed: the same picture every run
    mug(h)
    print(h.size())                                                 # 217 wide and 209 high, its paper edge included
    open("output/edit/overlays/mug.svg", "w").write(h.svg())

- `hand_examples.py` is how the fifteen of the picture are made, with the `width` each was shown at: take from it
  what fits.
- **How wide.** `h.size()` measures what was drawn, paper edge included, and the frame shows that width as the
  overlay's `width` × 720 pixels. Draw an icon about as wide in its own units as it shows in pixels, so that the pen
  and the edge are about as wide in every icon of the reel: the fifteen are shown at 0.85 to 1.35 pixels a unit. The
  mug above suits a `width` of 0.3.
- **How high.** `width` sets the width alone, and an icon sits above the presenter's head, where a close shot leaves
  little room. The tallest of the fifteen is 310 pixels as shown, a quarter of the frame's height, and most are wider
  than high. Tip a tall subject (a rocket flies at an angle), or draw the part that tells it (a head, not a figure).
  The check's frames show whether it clears the head.
- **The pen** is 7 wide unless you say so: 5 for a small shape inside a larger one, 3 to 4 for a tick of texture, 8 or
  more for a mark that has to carry on its own (a cross, a cable).
- **The paper edge** is 6 wide all round. A gap under 12 between two parts, or inside a loop, fills with paper, and a
  small mark that stands apart (a motion line) becomes a scrap of its own: let it touch the rest, make it bold, or
  leave it out.
- **Lettering.** A number or a short label that is part of a picture is lettered by the pen's `write`: capitals,
  digits and a few signs, about as high as the captions' type to be read (40 units, as on the to-do card). Words on
  their own go in a `text` overlay, which is drawn like the captions.
- **No letters in cream.** Letters that stand alone, on a scene's page or over the footage, get the edge that goes
  round all that is drawn. That edge is as light as cream, and cream letters run into it: they come out as white lumps,
  and on a light page they are gone. Letter in ink on a light page and in amber
  or red on a dark one, and give the words that are read together one colour. Cream letters are for a dark shape of
  the picture: a card, a screen.
- **Look at it** before you place it, about as large as it will show. With `import resvg_py`:
  `open("mug.png", "wb").write(bytes(resvg_py.svg_to_bytes(svg_string=h.svg(), width=round(0.3 * 720))))`

**Without a shell** the pen cannot run. Write each SVG by hand, as near to the look as plain shapes come: its colours
(ink `#2a211d`, cream `#f7f3ee`, amber `#fdb50c`, orange `#f8690e`, purple `#917cbb`, brown `#7d6d62`, pink `#eb3e87`,
red `#f82140`), a dark outline 7 wide with round joins, a cream edge around the whole, a `viewBox` and no size in
pixels, and nothing from outside the file: no linked image, no linked font. Say in your summary that the icons were
not drawn with the pen and are to be drawn again with it.

**A company's or a product's logo is not drawn at all**, as it comes out wrong from memory. It is a file of its own, from
the library or [from the web](#finding-a-logo-or-a-meme).

## In 8-bit

An owner can choose that a reel's icons are in `8-bit`, and whoever starts you says so. When nobody does, draw by hand, as
above. What the section above says holds here too, but for the look itself, the pen and the file:

- **The pen is `Pixel`, in `styles.py`** beside this file, whose first lines say how to use it. It takes the calls of `Hand`,
  so that a thing is drawn in the same way. The file is a PNG: `overlays/mug.png`. `style_8-bit.jpg` shows the fifteen
  examples in it: look at it before you draw.
- **The whole reel is in it**: its icons, and the scenes you make, too. The same pen draws a scene's frames, each a page of
  the scene's size: `cv2.imwrite("frames/000.png", h.frame(720, 640, "#f1e6d2"))`. A logo stays as it came.
- **It is made of squares**, 7 units wide: nothing smaller shows. Straight lines and right angles come out best, and
  what is tilted breaks up, so draw things upright. Letters are 35 units high, or 70. Show each icon as wide as it is
  (`width` = `h.size()[0] / 720`), so that the squares are the same size in all of them.

## Finding a logo or a meme

Two [requests](#making-things-without-a-shell) search the web: `find` shows what there is for a few words, numbered on one
sheet, and `take` puts the picture of a number into the library, whole and as it came. (In a session where nobody told you
how to send them, search the web yourself and put the file as it came into `library/logos/` or `library/memes/`.)

**Before you draw anything**, go through the lines and note each company and product that is named, and the two or three
moments that want a reaction. Then look for all of them. Look at each sheet before you choose: a site's own words for a
picture are often wrong.

- **A logo**: search for the name alone. Take the one that everybody knows today, in its own colours: the mark by itself
  where people know it, and with the name where they would not. Not one that sits on a card or a background of its own.
- **How a logo shows**: as it came, not redrawn, not recoloured, with no card and no edge. It is an `icon` that floats by the
  head, `position: "tracking"`, on its word and until a cut. Those that are named together show side by side, each fading in
  on its own word, and all of them stay until the cut after the line. Look at the check's frame: when one is lost in the
  footage, take the same logo made for a dark or for a light background.
- **A meme**: search for its name ("confused math lady") or for what is seen in it ("homer backs into bushes"). The viewer
  has a second or two: take one that most people know, whose face or gesture says at once what the line means, and whose
  words, if it has any, are few and fit. In the top half a wide picture loses its sides, and the words that reach them. One
  that moves, unless it is known as a still: the list says which are stills. None that carries a site's or a channel's name,
  unless you crop it off, none that mocks how somebody looks, and nothing crude.
- **A meme's best second.** `take` shows eight of its frames, each with its second. Where the point comes late, or the
  picture is wider than its part of the frame, trim and crop it as `apps/pipeline/OVERLAYS.md` says, into the edit's
  `overlays/` under the name that it has in the library.
- **When nothing on a sheet fits, search again**, with other words: another meme that says the same, another face, another
  gesture. One search is not enough to give a picture up: do three, each with other words. Only then name a company in a
  `text` overlay for now, or let another idea carry the moment, and ask for the picture in `asks.json`.

## Making a scene or a sound

With a shell ([without one](#making-things-without-a-shell)). It has no network and nothing can be installed: what you
use is what is here.

- **The tools.** `.venv/bin/python` has numpy, OpenCV (`cv2`) and `resvg_py`, which draws an SVG, its text too, into a
  PNG: `resvg_py.svg_to_bytes(svg_string=...)`. `ffmpeg` turns frames into a GIF and reads any sound.
- **A scene is an animated GIF**, shown as a `meme`: 720×640 for `top-half`, 720×1280 for `full-screen`, 25 frames a
  second. It shows a kind of thing, drawn your own way: a weather app, a boarding pass, a scoreboard. Not a real
  product's screen, logo or characters. Paint its whole background, as what is transparent shows white, and keep what
  matters away from its lower edge, where the caption sits. Its words are lettered by the pen, and
  [never in cream](#drawing-an-icon).
- **Draw the frames, then let ffmpeg write the file**:
  `ffmpeg -v error -y -framerate 25 -i frames/%03d.png -vf "split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=none" scene.gif`
- **As long as it shows.** A GIF plays from its first frame and starts over when it is shorter than its time on screen.
  Write the entry first, let the check say how long it shows, and make the animation that long, its last picture
  held for the final third: it then reads whenever the cut comes.
- **A sound is a short WAV**, 0.2 to 1.5 seconds at 48 kHz, built with numpy from a few tones or a burst of noise
  under an envelope that fades to nothing: a blip, a chime, a thud, a tick. Its entry goes on the overlay it belongs
  to, with a `volume` between -16 and -12. You cannot hear it, so keep it simple and say in your summary that nobody
  has listened to it yet.
- **An icon's sound is the smallest of them**: 0.2 to 0.3 seconds, as the icon lands (`"event": "landed"`), at
  `volume` -17, a little under the others, as there are many of them. Each icon has another one, and it says what the
  icon shows where it can: a thud for a bin, a clink for tools. It sounds as the icons look. For 8-bit icons that is
  an old console's chip: square waves, a note or two, made for the reel and not taken from the library, whose sounds
  are recordings.
- **Keep the script** that makes each one in `creative/make/` beside the edit, one for each picture or sound, run from
  the root, writing into the edit's `overlays/` or `sfx/`. Its reviewer changes a colour there and runs it again.
- **Look at what you made** before you place it. A strip of a GIF's frames:
  `ffmpeg -v error -y -i scene.gif -vf "fps=4,scale=180:-1,tile=8x1" -frames:v 1 strip.jpg`

## Making things without a shell

Requests take its place: `draw`, `scene` and `sound`, beside `find` and `take`. The pens draw for them, in the reel's style.
Whoever started you says how they are sent, and what each takes. This section replaces the paragraph "Without a shell" of
[Drawing an icon](#drawing-an-icon): write no SVG by hand, and nothing has to be drawn again.

- **The same rules hold**: what the sections above say of an icon's look, its width and height, the pen, the paper edge
  and the letters, in the same units, and what they say of a scene and of a sound, but for the commands.
- **An icon is a list of shapes**, from the back to the front, each a call of the pen. The mug from above:

      {"name": "mug", "shapes": [
        {"line": [[194, 96], [238, 104], [236, 150], [194, 160]], "wide": 9},
        {"box": [50, 60, 150, 140, 24], "color": "amber"},
        {"dash": [78, 94, 80, 16], "wide": 3.5, "color": "cream"},
        {"line": [[104, 44], [94, 28], [106, 10]], "wide": 5}]}

  The answer has the picture, the name for the entry's `asset` and the `width` that suits it. In `hand_examples.py` are
  fifteen more to take from: read each call of the pen as a shape.
- **A scene is a page of one colour, and parts that come, move and go**, each a few shapes about a point of its own. Let
  them come one after the other, as the line is said. It is as long as it shows: from its words to the cut where it ends,
  both with their second in the brief. It holds its last picture for the final third.
- **A sound is a few tones.** `[{"wave": "sine", "hz": [880, 1320], "dur": 0.22}]` is a blip that goes up. Noise from 100
  to 900 with a sine from 140 to 60 is a thud, two squares one after the other are an old console's chime.
- **Look at each answer** before you place what it shows: a scene comes back as eight of its frames, each with its second.
  Where something is wrong, ask again with the same name: the new one takes the place of the old one.
- **The files are in the edit already**, and in `creative/make/` the lists that they were made from. You write the entries.
- **A meme stays as it came**: nothing here can trim or crop it. Take one whose point comes in its first second or two,
  and whose layout cuts nothing off that matters.

## Getting the moment right

- Say when with `words`, spelled as the brief's lines have them: two or three that the reel says only once. `at` is
  for what belongs to one take, like a picture that follows a hand.
- End on a cut where you can (`until: "cut"`, `until: "scene"`, with `exit_dur: 0`): it looks meant. The brief marks
  every cut with ✂ and gives every pause.
- For a meme in the pause after a line, `event: "end"` on the line's last words.
- Give every entry a `note`: the words it is on, and why it is there, in a sentence its reviewer can judge. For a
  picture or a sound you made, the note says so and names its script.
- Name a logo of the library `overlays/<name>` and a sound `sfx/<file>`, as the brief lists them. The check
  copies them into the edit.

## Checking

`.venv/bin/python -m reel_pipeline creative check --edit <edit>` says what the render would refuse or leave out, when
each entry shows and how much they show in all, without rendering: about 15 seconds the first time. It also draws a
frame of the reel with each overlay in place, into `creative/check/` beside the edit, and a second one near the end of
a meme that stays over a second; its lines say which frame is whose. The next time it draws only those that changed.
Run it, look at every frame, and fix what you see: a picture that is hard to read, one
that covers the face when it should not, two that sit on each other, a moment that comes a line late, a caption over
the point of a scene. Hold its `HOW MUCH` line against [the owner's reel](#how-much-and-how-big). Then run it again.

Without a shell, finish without it. It is run when you say that you are done, and the answer gives you what it refuses: act
on that in the same way.

## When you are done

Say in a few lines what you added, with the idea of each in a few words; which pictures and sounds you made, and
that nobody has heard the sounds; which logos and memes you found on the web; and which moments you chose to leave
alone. What you would have added with something that was not there (a logo, a clip, a sound) is in `asks.json`: name it
here in half a line.
