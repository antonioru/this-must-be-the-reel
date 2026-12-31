# Design: daylight through glass

For whoever works on the page. [ux.md](ux.md) owns the flow, the words and the errors; this file owns how it looks. The values are in
`apps/ui/web/src/styles.css`, and nowhere else; `src/look.test.ts` checks that they can be read.

## The direction

The brief: professional and modern, not playful; light and airy, white and transparent with subtle shades of light blue, and strong colours only on
important parts. The colours come from two pictures: a grainy pastel landscape of layered waves (cream, dusty blue, sage, blush, mustard) and a figure
of flowing silk in the colours of a sunset (crimson, coral, amber, plum, a deep navy).

So: **white, translucent sheets on a pale sky with soft waves, navy ink, and the sunset only on what matters**: the next step, where you
are, what is chosen, how far a job is. One thing is kept from every look before: **nothing coloured touches the video**. It has a neutral
dark edge, because a coloured surround changes how skin and shadows read, and people judge colours here.

## What the research says

Done before any colour was changed, on 24 December 2026. Measured on the live pages: Linear, Vercel's Geist, Stripe, Apple and Descript.
Read: the sources at the end. What it changed:

| Finding | What the page does |
| --- | --- |
| Tools for work use corners of 4 to 12 px, buttons of 32 to 40 px and text of 13 to 15 px. Bigger, rounder and more colourful is rated "playful" and "friendly" (Google's research with 18,000 people). | Corners of 8 px on controls, 10 to 12 on buttons and cards, 20 on sheets. Buttons of 30, 36 and 40 px; a page's own action 44, the Analyze of the Creative step 48. Text of 15 px, 14 in controls, 13 for what is secondary. |
| Edges are a hairline at 5 to 8 % drawn as a shadow, and depth is two or three stacked shadows of 2 to 6 % (Geist). | `--edge` at 8 %, `--lift` and `--float` of three shadows each. A little stronger than Geist's, since the sheets are translucent on a tinted ground. |
| Glass belongs to navigation and controls, not to content; more opaque reads better; no glass on glass (Apple). Text on glass is often too faint (Nielsen Norman Group). | The sheets are 70 % white and blurred; the cards and bubbles on them are 80 % white or more and not blurred. Dialogs are 92 %. No blurred sheet lies in another. |
| Colour on one primary action; design in monochrome and keep colour for state, action and data (Apple, Vercel). | One button a page has the sunset. Titles are ink and blue, not coloured. |
| Marks of a generic or toy look: gradient text, tracked capitals, pills for plain facts, icons on coloured tiles, cards in cards, bounce (Vercel's guide; Linear's refresh of 2026 took its coloured icon backgrounds out). | Titles are one flat colour a line. The tags on ideas are plain words. Icons stand on white tiles with a hairline. The upload page's two cards lie on the sky, not in a third. Nothing bounces or grows. |
| A text field marked only by its fill needs 3 to 1 against what surrounds it; placeholders count as text (WCAG 2.2, 1.4.11 and 1.4.3). | `--field`, the edge of every field, is 3.4 to 1 on white. Placeholders are `--soft`. |
| A blur sees only what is directly behind it, and an ancestor with opacity, a filter or a mask hides the page from it. Safari needs `-webkit-` before 18 (MDN, Josh Comeau, WebKit's notes). | No blurred part has a faded, filtered or masked ancestor: where the page steps back for a dialog, the parts of the header fade, not the header. The build adds the prefix. The play button on the video is a dark veil, not a blur. |
| `prefers-reduced-transparency` is in Chrome and not in Safari, so glass is the default and plain white the exception (Chrome's notes, MDN's compatibility data). | With "reduce transparency" or "increase contrast" on, the sheets are plain white with a firmer edge. |

Two things the page keeps although the research speaks against them, because the brief asks for them: the tinted, drawn background
(Vercel's guide wants no decoration; here it is one still picture of low contrast), and the blue tint of the neutrals (Linear moved to a
warmer grey in 2026; here the blue stays very pale).

## The pieces

- **The name** (`art/logo.svg`): a wordmark alone, with no icon beside it, after the Talking Heads' lettering on *True Stories*: two equal halves, black
  on white over white on red (`#ec1224`), and heavy, narrow letters at a slant of 6 degrees that fill nine tenths of their half's height. The gaps in and
  between the letters are wide, so that they stay open at 40 px, and the red line, with fewer letters, is set 18 % wider. In the header it is 120 px wide
  with a thin dark edge. These colours are the logo's own and are used for
  nothing else. The favicon (`art/favicon.svg`) is its R, white on the red. Both are drawn by hand, so no font is loaded for them.
- **The sky** (`art/sky.svg` under `.wizard::before`): four soft waves on `--ground`, the lowest in blush and butter as in the first
  picture, and a glow at the top right whose colour moves on with the steps, in `[data-stage]`: morning blue, sage, blush, amber. It does not
  move and never scrolls.
- **Sheets** (`.sheet`, `.viewer`, `.zone`, the steps in the header): `--glass` with `--frost`, a hairline, a light upper rim, `--lift`. What
  floats (a dialog, a list of choices) has `--float`.
- **Colours.** Ink `#14273a` is the navy of the second picture, `--blue` the dusty blue of the first, `--sage` its green. Crimson, coral and
  amber are the second picture's, the first two darkened until white words stand on them. `--hot` (crimson to coral) is for the main button,
  the step you are on and the scene that is playing; `--sunset` (with amber) only where nothing is written: progress.
  Coral rings what is chosen.
- **Type.** The system's own sans-serif, in three weights: 400, 500, 600. A page's one title (`Title`) is 30 to 44 px in 500, drawn closer
  by 3 %, in two tones: ink, and the last line in `--blue`. Geist ExtraBold is loaded for the captions in the preview and nothing else.
- **Icons** (`src/art/*.svg`): written by hand on a 48 px grid, lines of 2 px in navy, one accent in the sunset, on small white tiles. The
  small signs on buttons are `ui/Icon.tsx`. Only the wand of the Creative step is of another kind: it is a sample of how a reel's icons will
  look, one for each style, drawn by `art/draw.py` with the pens of the creative-analysis skill.
- **Buttons.** `.big` is the page's one next step or its one action (Export has two, one a card). `.pill` for what else matters, `.small`
  inside cards, `.dark` (navy) where something must stand out without the sunset: Choose a video, a dialog's main choice. `.quiet`
  (underlined words) for Stop and Leave out.
- **The video** has an edge of 4 px in `#0e1116` and nothing coloured within it.
- **A dialog** opens beside the video, not over it, and the rest of the page steps back. On a phone it is a sheet under the video.

## In one hand: phone first

Most people will use the page on their phone, so it is laid out for one first. The colours, the four steps and the wide window stay as they are above.

So the stylesheet is written for a phone, and a wider window adds to it: what stands outside a width rule is the page in one hand, from
720 px the video stands beside the list, and from 1101 px it is the wide window. No rule says "narrower than". Sizes are a finger's, and a
mouse (`pointer: fine`) gets the compact ones of the table above.

**The page in one hand**, top to bottom:

- **The steps**, small: the wordmark leads home, the step you are on has its name, the others their number or their tick. They scroll away.
- **The video**, a band across the screen, 40 % of its height (`--view`). It is held at the top edge while the list moves under it, so that
  what is tapped below shows above. Color and Smoothness stand beside it.
- **The list**: scenes, or ideas as rows with a small picture, since the video above shows the idea large.
- **The bottom bar**, held at the bottom edge: Undo, and Next with the step it leads to. There is no chat
  here: the user writes in the conversation beside the page, and a line over the list says so.
- **A dialog** is a sheet that comes up from the bottom. Color and Smoothness end under the video, which is what they change, and bring it
  to the top first; their last row, Play and Done, stays while the sliders move. A tap beside a sheet closes it where the browser
  can (`closedby`: the Chromium it was tried in, Safari from 27.3; elsewhere its buttons do), except those two, where it would be a tap
  on the video.
- **Export** offers *Save the video* and *Save the picture* where there is no Finder.

What the research of 24 December 2026 says, and what the page does. Read: the sources at the end, under "Phone first".

| Finding | What the page does |
| --- | --- |
| Under half of people hold a phone in one hand, three in four touch it with one thumb, and the grip changes all the time and with the task: in a lab study of 2026, people held it in one hand to scroll and hardly ever to type or to watch a video. The map of what a thumb reaches is, in its author's words, "well-known, but incorrect": people tap best in the middle and are least sure at the edges and corners, where a target needs 12 mm against 7 mm in the middle (Hoober 2013, 2017, 2022; Stellmacher and others for CHI 2026). | What is tapped most, a scene or an idea, is in the middle of the screen. What stands at an edge is pressed all the way to it: Undo and Next answer down to the screen's rim, over 60 px and more. Nothing is put somewhere "because the thumb is there". |
| A target of 24 px passes WCAG 2.2 (2.5.8), 44 px its stricter rule (2.5.5) and Apple, 48 px Material and web.dev, with 8 px between; Nielsen Norman Group asks for 1 cm. | On a touch screen: the main button 48 px, others 44. What is drawn smaller (36 px: Earlier, Later, Keep, Remove, a step, a suggestion) answers over 44 px: measured on the phone layouts by asking the page what each point hits. `look.test.ts` checks the three sizes. |
| Phone video editors put the preview on top and what is worked on under it, with the tools at the bottom (Premiere on phones, CapCut, InShot). A held block that is too large left a third to a quarter of the screen to work in (Smashing Magazine). | The video is held on top, the list under it, the bar at the bottom. The video has 40 % of the height, which leaves the list about half. |
| A bar should stress one action (Material 3); what is used most belongs at the bottom (Wroblewski), the key actions in the middle and the others along the edges (Hoober). | One button in the bar has the sunset, Next. Undo is as far from it as the bar is wide. |
| A wizard's button should say where it leads, not "Next" (Nielsen Norman Group); GOV.UK says "Continue" for all. On a phone: "Step 2 of 4", earlier steps that can be tapped, never colour alone (Baymard). | Next names its step on every size: beside it where there is room ("Next: creative"), under it in the bottom bar. The steps keep their numbers, the ones behind you a tick, and every one that was reached can be tapped. |
| A sheet from the bottom suits a short task that needs what is behind it, not long content, and never one on another; give it a visible way out, since people close such sheets by accident and by the Back key, and lose work (Nielsen Norman Group, Material 3, Apple). | Color and Smoothness, where the video is needed, are sheets of about half the screen, each with a cross and Done. Every change in them is saved as it is made, so closing one by accident loses nothing. |
| A slider's words belong above it or beside it: under it the finger covers them (Nielsen Norman Group). | On a touch screen a slider's two ends are named above it. |
| Examples of what can be asked belong in sight; a request can act on what is marked (Nielsen Norman Group 2025 and 2026, Friedman 2025). | One line over the list has two examples, which change with what is open. The scene or idea that is open is what Claude is told of. |
| A wait of 10 seconds or more needs how far it is, an estimate and a way to stop, and long work should go on in the background (Nielsen Norman Group). | The waiting pages did this already, and are the same in one hand. An upload, the one thing that stops with the page, says "Keep this page open". |
| Safari zooms in on a field with letters under 16 px (from memory, not read). `field-sizing` is in Safari from 26.2 only (web.dev). | What is typed is 16 px on a touch screen. Where a field cannot grow with its words it has two lines. |
| When the keyboard opens, neither Safari nor Chrome resizes the page: they move it (Chrome's notes). `interactive-widget=resizes-content` would resize it, and Safari has it since 27.3, with an open bug that makes the page slide and jump at every focus (WebKit 332686). | The key is not set. The fields of the page, for the news links and in dialogs, stand in its own flow, so the browser brings them over the keyboard. |
| Since Safari 26 the browser's bars take their tint from what is held at the screen's edges, and no longer from `theme-color`; the bar at the bottom needs `viewport-fit=cover` (tests by others on iOS 26 and 27). | Both are set, `theme-color` for older iPhones and Android. The band and the bar, which touch the edges, are nearly white. The bar keeps clear of the home indicator (`env(safe-area-inset-bottom)`). |
| `overscroll-behavior: contain` keeps the page still under a dialog in Chrome 144 and Firefox 150, not yet in Safari (WebKit 243452). Chrome advises against locking the page itself. | Both: the sheet contains its scrolling, and under 720 px, where no scrollbar can jump, the page is locked while a sheet is open. |
| Hover styles stick after a tap, and `:active` shows on an iPhone only where something listens for touches (both from memory, not read). | Every hover style is inside `@media (hover: hover)`, which `look.test.ts` checks. What a finger presses answers while it is down. |
| A dragging or swiping gesture needs a plain tap that does the same (WCAG 2.5.1, 2.5.7). | Nothing has to be swiped, and nothing dragged but a slider, which is the browser's own. A file is chosen as well as dropped. Rows that are longer than the screen scroll sideways; the takes are sized so that the next one is cut off, which shows that there are more. |

Decided against a source, or where the sources disagree:

- **The bottom bar.** Hoober and Nielsen Norman Group call the argument of the thumb's reach largely wrong, Material 3 no longer recommends
  its bottom app bar, and no measured comparison of a bar at the bottom with one at the top was found. The bar is there because the
  phone editors that were read about (Premiere, CapCut, InShot) have their tools there and because it is always in sight; it is made
  large instead of being argued for.
- **A tap beside a sheet closes it** (Material allows it, Nielsen Norman Group warns of work lost by it): only on the two sheets that
  hold nothing to lose, More ideas and Your video.
- **No swipe to close.** Apple expects one, Nielsen Norman Group says not to count on people knowing it; WCAG asks for a button either
  way, and the button is there.
- **The steps scroll away** with the page instead of staying: with the video and the bar held, a third held block would leave the list
  too little. Next, which is held, says what comes.
- **Glass.** The band and the bar are blurred like the other sheets, and 84 % white where those are 70 %: the list moves under them, and
  they must read where a phone leaves the blur out.

**Not tested on a phone.** All of this was looked at in Chromium made to behave like a phone (375 × 812, 320 × 568, 740 × 360, 812 × 375, 768 × 1024):
touch sizes, no hover, the layouts, the sheets. No iPhone and no Android phone saw it, not even
a simulator, and the app answers only on the computer it runs on (below). What a real phone alone can show is open: the keyboard over
a field, the browser's own bars, the video and its sound in Safari, and choosing a video from the phone's library.

**Where most people have it now is the pane beside the conversation** in the Claude app, about 816 px wide (30 December 2026): the layout from
720 px, with the video beside the list and the bar at the bottom. That is the size to look at first.

**A phone cannot open the app yet.** `reel-ui` listens on 127.0.0.1 and refuses every other address, by design
([README](../apps/ui/README.md), "Security"). The page is ready for a phone; whether the server should answer one, on the same Wi-Fi
or otherwise, is a decision about who may reach the recordings, and it is not taken here.

## Movement

Next to none. Colours and shadows change in 0.15 s under the pointer, progress bars run, a small ring turns while something loads. Nothing
slides, grows, rocks or bounces. With "reduce motion" on, nothing moves at all.

## Readable by everybody

- Contrast by WCAG's formula, the least over everything a colour stands on, which `look.test.ts` works out from the stylesheet and the
  sky's drawing: ink 9.8, second text 4.6 and errors 4.6 on the sky at its darkest (6.1 or more on a sheet), green 5.5 on a sheet, the only
  place it is used. White on the main button 4.6 to 6.5, and it darkens under the pointer. Titles' blue 3.7 (large text needs 3), the ring
  around what is chosen 4.2, the edge of a field 3.2.
- With a mouse, text is 15 px, never under 12, and what can be pressed is at least 24 px high, nearly all of it 28 or more, the main things
  40 or more. On a touch screen text is 16 px and what can be pressed answers over 44 px or more.
- Everything works from the keyboard, with a 2 px blue outline on what has the focus, a white one on the video. State is never told by
  colour alone.
- In a forced-colours mode the shadows are gone, so sheets and buttons get a drawn edge. This and the plain white sheets for "reduce
  transparency" are written, not seen: neither could be switched on where the page was looked at.
- From 1101 px of width a step fits the window and only its lists scroll: looked at at 1440 × 900 and 1280 × 720, where every part stands
  where it stood before the page was written for a phone first. Under that the page scrolls: looked at at 768 × 1024, 812 × 375, 375 × 812
  and 320 × 568, where nothing reaches over the side. Seen in Chromium only: Safari and Firefox were not looked at.

## Do and don't

- Do keep the sunset for one thing a page. A second strong button makes both weaker.
- Do put words that must be read on a card or a sheet, and check a new colour with `look.test.ts` before using it.
- Do let the picture speak: a frame of the video before an icon, an icon before a word.
- Don't blur anything that lies on something blurred, or over the playing video.
- Don't add a second big button, a menu, a settings page or a table.
- Don't put a colour within the dark edge around the video.
- Don't write on amber: white has 2.0 on it.

## Sources

Read on 24 December 2026.

- Vercel: [the design guide](https://vercel.com/design.md), Geist's [materials](https://vercel.com/geist/materials) and
  [typography](https://vercel.com/geist/typography)
- Linear: [the refresh of 2026](https://linear.app/now/behind-the-latest-design-refresh),
  [the redesign of 2024](https://linear.app/now/how-we-redesigned-the-linear-ui)
- Apple: [materials](https://developer.apple.com/design/human-interface-guidelines/materials),
  [color](https://developer.apple.com/design/human-interface-guidelines/color),
  [adopting Liquid Glass](https://developer.apple.com/documentation/technologyoverviews/adopting-liquid-glass)
- Google: [the research behind Material 3 Expressive](https://design.google/library/expressive-material-design-google-research)
- Figma: [the approach to UI3](https://www.figma.com/blog/our-approach-to-designing-ui3/), where floating panels went back to docked ones
- Nielsen Norman Group: [Liquid Glass](https://www.nngroup.com/articles/liquid-glass/)
- W3C, WCAG 2.2: [contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html),
  [non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)
- `backdrop-filter`: [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/backdrop-filter),
  [Josh Comeau](https://www.joshwcomeau.com/css/backdrop-filter/), [web.dev](https://web.dev/articles/backdrop-filter),
  [Safari 18.0](https://webkit.org/blog/15865/webkit-features-in-safari-18-0/)
- Chrome: [prefers-reduced-transparency](https://developer.chrome.com/blog/css-prefers-reduced-transparency); MDN's
  [compatibility data](https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/at-rules/media.json) for the media queries

Not found, so not relied on: measured sizes of a stepper or of a chat panel in any of these products, the cost of a blur over a playing
video, and what makes a background's soft gradients band.

### Phone first

Read on 24 December 2026, most of it through a tool that sums a page up, so check the wording before quoting.

- How phones are held and tapped: Steven Hoober, [2013](https://www.uxmatters.com/mt/archives/2013/02/how-do-users-really-hold-mobile-devices.php),
  [2017, part 1](https://www.uxmatters.com/mt/archives/2017/03/design-for-fingers-touch-and-people-part-1.php) and
  [part 3](https://www.uxmatters.com/mt/archives/2017/07/design-for-fingers-touch-and-people-part-3.php),
  [2022](https://smashingmagazine.com/2022/02/fitts-law-touch-era/); a
  [study for CHI 2026](https://umtl.cs.uni-saarland.de/paper_preprints/stellmacher-et-al-phone-touch-pre-print-chi-2026.pdf);
  Luke Wroblewski on [the bottom of the screen](https://www.lukew.com/ff/entry.asp?1927=)
- Sizes: WCAG 2.2, [target size, minimum](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) and
  [enhanced](https://www.w3.org/WAI/WCAG22/Understanding/target-size-enhanced.html); Material 3,
  [structure](https://m3.material.io/foundations/designing/structure); web.dev,
  [tap targets](https://web.dev/articles/accessible-tap-targets); Nielsen Norman Group,
  [touch targets](https://www.nngroup.com/articles/touch-target-size/)
- Gestures: WCAG 2.2, [pointer gestures](https://www.w3.org/WAI/WCAG22/Understanding/pointer-gestures.html) and
  [dragging](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html)
- Steps and bars: Nielsen Norman Group, [wizards](https://www.nngroup.com/articles/wizards/); Baymard,
  [progress indicators](https://baymard.com/blog/progress-indicator-ui-ux); GOV.UK,
  [question pages](https://design-system.service.gov.uk/patterns/question-pages/); Material 3,
  [toolbars](https://m3.material.io/components/toolbars/guidelines) and
  [the navigation bar](https://m3.material.io/components/navigation-bar/guidelines)
- Sheets: Nielsen Norman Group, [bottom sheets](https://www.nngroup.com/articles/bottom-sheet/) and
  [overlays closed by accident](https://www.nngroup.com/articles/accidental-overlay-dismissal/); Material 3,
  [bottom sheets](https://m3.material.io/components/bottom-sheets/guidelines)
- Editors on phones: [Premiere](https://helpx.adobe.com/premiere/mobile/get-started/workspace-overview.html), a
  [review of CapCut](https://www.techradar.com/pro/software-services/capcut-review) and a
  [gallery of InShot's screens](https://screensdesign.com/apps/inshot-video-editor/?vs=306469); Smashing Magazine on
  [bars that stay](https://smashingmagazine.com/2020/01/mobile-pwa-sticky-bars-elements); Nielsen Norman Group,
  [sliders](https://www.nngroup.com/articles/gui-slider-controls/)
- A chat in a tool: Nielsen Norman Group, [suggestions](https://www.nngroup.com/articles/designing-use-case-prompt-suggestions/) and
  [chatbots](https://www.nngroup.com/articles/ai-chatbots-design-guidelines/); Vitaly Friedman,
  [patterns for AI](https://www.smashingmagazine.com/2025/07/design-patterns-ai-interfaces/)
- Waiting: Nielsen Norman Group, [progress](https://www.nngroup.com/articles/progress-indicators/) and
  [waits and interruptions](https://www.nngroup.com/articles/designing-for-waits-and-interruptions/)
- Browsers on phones: web.dev, [viewport units](https://web.dev/blog/viewport-units); Chrome,
  [the keyboard and the viewport](https://developer.chrome.com/blog/viewport-resize-behavior) and
  [the page under a dialog](https://developer.chrome.com/docs/modern-web-guidance/guides/ui-behaviors/prevent-page-scroll-under-modal-dialog);
  WebKit, [Safari 26.2](https://webkit.org/blog/17640/webkit-features-for-safari-26-2/),
  [27.0](https://webkit.org/blog/18325/webkit-features-for-safari-27-0/) and
  [27.3](https://webkit.org/blog/18661/webkit-features-for-safari-27-3/), bugs
  [332686](https://bugs.webkit.org/show_bug.cgi?id=332686), [243452](https://bugs.webkit.org/show_bug.cgi?id=243452) and
  [300523](https://bugs.webkit.org/show_bug.cgi?id=300523); [caniuse on theme-color](https://caniuse.com/meta-theme-color);
  [tests of Safari 26's bars](https://1ar.io/updates/safari-26-liquid-glass-web/)

Not found, so not relied on: a measured comparison of a bar at the bottom against one at the top; figures since 2020 on how large phones
are held; how many suggestions a chat should offer; what CapCut, TikTok and Descript themselves say about their layouts. Known only from
memory, with no page read: that an iPhone still zooms in on small fields in iOS 26 and 27, that it shows `:active` only where something
listens for touches, what its picker does to a chosen video, that a locked phone stops an upload, and what a page served over plain http
may not use (keeping the screen awake, the clipboard, sharing).
