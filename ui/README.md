# ui: the page

The page of the editor, in React, built with Vite. Its components are [Mantine](https://mantine.dev)'s and its icons [Tabler](https://tabler.io/icons)'s: look
there before you make one. It has no other library. The [server](../server/README.md) serves it. Its README says what you can do
in the page, how the page saves, and how it speaks with Claude. [ux.md](../docs/ux.md) says what is on it and why, [design.md](../docs/design.md) how it looks.

## Run

The built page is in `server/dist/`, which is not in git: build it once after you clone the repository, and again after each change of its source.
That needs Node (22.18 or later) and pnpm. The zip of a release has the page in it. In this folder:

```bash
pnpm install && pnpm build      # checks the types, and builds into server/dist/
REEL_UI_PORT=8766 pnpm dev      # the page at http://127.0.0.1:5173/, redrawn as you change it, on the reel-ui running at that port (else 8765)
pnpm mock                       # the page without a server, on the example answers of tests/server/fixtures/api/ (no video or sound);
                                # /?job=running, failed or done, with &kind=analyze, creative…, sets how its last job stands
pnpm test                       # checks: addresses, changes to the scenes and the ideas, what is sent and when, the example answers against types.ts,
                                # and of theme.ts and styles.css (look.test.ts) that the colours can be read on all they stand on, that
                                # the page is written for a phone first, and that a finger can press what it draws
pnpm lint                       # checks how the code is written (eslint.config.js). `pnpm lint:fix` corrects what it can by itself
```

There are two TypeScripts in `package.json`: `tsc`, which checks the types, is version 7 (`@typescript/native`). `typescript` is version 6, because ESLint
cannot read the code with 7 yet.

The page is written for a phone first ([design.md](../docs/design.md), "In one hand"); narrow the window to see how it is laid out on one.
A phone itself cannot open it yet: the server answers only on this computer ([Security](../server/README.md#security)).

## The preview

It plays each take as planned in `scenes.json`: its clips back to back (long pauses shortened), each
shot with its own crop, zooms easing in as `shared.zoom_at` says. Every clip starts on a frame of the recording and lasts whole frames of the video, as
in the export (`onFrames` in `player.ts`, a port of `timeline.timeline`). So the captions, the ideas, the sounds and the times in the lists are the
export's too. Changes of your own (`shots.json`) are in it as they are in the reel. The crop and the speed-up are done
by the browser (CSS transform, `playbackRate` with pitch kept), so a cut in time can show a brief
stall while the next clip seeks; `reel render` (engine) draws the same edit frame-accurately. Two players take turns, so that each
cut in time lands within a frame of the clip's end.

The pictures on top are the ones that the check draws (`reel creative check`, into `creative/check/`), moved as the render moves them:
`ui/src/preview/overlays.ts` is a port of `overlays.Drawer`, and a check compares the two. What changed is drawn again by itself, in some seconds.
The sounds are the check's too, at their volume. Only the confetti differs: the same burst, other pieces.
The pattern behind a meme, as around the page of a news article, is the picture's CSS background: as wide as the picture, side by side, and as far
to the lower right as the render has it at that moment (`driftAt`, a port of `overlays.drift`). The browser puts it on whole pixels, so it can
step where the render moves evenly.

The colour and the skin smoothing are an SVG filter on the video, with the tables the renderer
applies. The server computes them (`/api/color/tables`, from `shared.color_tables` and
`shared.skin_tables`), so the preview and the render can't drift apart. On test ramps in Chromium
the colour matched them within 2 levels of 255 (mean 0.3). The smoothing matched the renderer's on a
test image within 2 levels (mean under 1). On a frame of the recording it took away as much of the
skin's fine texture as the render does: 13% at 0.5 and 17% at 1, against 11% and 17%. The browser
decodes the video itself, so the picture underneath can still differ slightly: judge the final look
on an export.

The captions are SVG text over the video. The page makes their pages from each take's words in
`scenes.json`, over the clips it plays, with a port of the render's rules (`timeline.placed` and
`captions.pages`, in the engine). It draws them as `captions.Painter` does: the same font (Geist
ExtraBold, the engine's, at `/api/caption-font`), white with a black outline, sized, placed and faded
in the same way. The test runs the port in node against the engine's code on synthetic words and
compares the texts, the times and the numbers. The browser draws the text itself, so its edges and
width can differ by a pixel.

The sound goes through the renderer's own filters, rebuilt in the browser at 48 kHz. The EQ is Web
Audio's biquad filters, which use ffmpeg's formulas. The gate and the compressor are ports of ffmpeg's
`agate` and `acompressor`, AudioWorklets in `ui/src/preview/`. On test signals the ports matched ffmpeg's
output within 6e-9 (the gate) and 7e-7 (the compressor), which is float rounding, and the EQ's
response matched the engine's within 0.001 dB.
The gain that brings the preview to the reel's loudness comes from the server: `…/sound-level`
measures `voice.wav` through ffmpeg with the same settings, in about half a second after a slider
stops. The preview has no limiter. At the proposal the speech peaks at -2.9 dBFS, so only big boosts
would clip.

Measured in Chromium only. The whole way through the page was also tried in Edge, in Firefox and in
Safari's engine. Safari needs a click before a video may play with sound; the page
handles that on the first click, and starts the sound preview then too. If a browser can't run the
sound preview, the page says so and plays the recording's own sound.

## Layout

```
ui/
  mock.ts          `pnpm mock`
  src/
    App.tsx, route.ts, api.ts, jobs.ts    which step, the addresses, the server's routes, the running job
    types.ts       what the server answers
    claude.ts      what Claude has the page do: say what is open, make changes, open a step
    saving.ts      what the user changes in a step: as it is now, what can be taken back, and how it is saved by itself
    steps/         a folder for each step: upload/ (and the analysis), scenes/, creative/, export/. What it shows is in the .tsx files. Its
                   changes, and what is saved of them, are in the .ts files, without React
    components/    what they share: the frame of a step (Wizard), the player (Viewer), a job step by step (Working), a choice of cards,
                   a fold, keys, what to write to Claude
    preview/       what has to match the render or run on time, without React: captions, zooms, overlays, gate, compressor, colour, the players
    theme.ts       the look: colours, type, corners, and what each component of the library does unless it is told otherwise
    styles.css     what stands where, the preview, and the sizes for a finger
    art/           the app's sign, written by hand; the wand in each style a reel's icons can have, and draw.py, which draws those
```
