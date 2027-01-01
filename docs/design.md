# Design: flat, with one blue

For whoever works on the page. [ux.md](ux.md) owns the flow, the words and the errors; this file owns how it looks. The look itself (colours, type,
corners) is in `ui/src/theme.ts`. What stands where, and the preview, are in `ui/src/styles.css`. `src/look.test.ts` checks that it can be read and
pressed.

## The direction

The brief: a flat page, after the picture of a wizard with a bar of steps on top. Every step has the preview on the left and, beside it, what there
is to do and the controls for it, all aligned. The components come from a library that exists, and are not made here.

So: **white cards on a pale grey ground, dark grey words, and one blue for what matters**: where you are, what is chosen, what to press next. There
is no shadow, no gradient, no blur and no picture behind the page. One thing is kept from every look before: **nothing coloured touches the video**.
It has a neutral dark edge, because a coloured surround changes how skin and shadows read, and people judge colours here.

## The library

[Mantine](https://mantine.dev) has the components and [Tabler](https://tabler.io/icons) the icons, both under the MIT licence. Mantine has all that the
page needs (steps, cards to choose from, dialogs that hold the focus, fields, switches, progress), is flat by itself, takes its look from one file, and
needs no other tool, since its stylesheet is plain CSS.

- **Look there first.** Before you write a component or draw an icon, see whether the library has it.
- **`theme.ts`** has the colours, the type, the corners, and what each component does unless it is told otherwise. Take a colour from it by its name
  (`blue-6`, `gray-7`, `dimmed`); do not write a new number.
- **`styles.css`** has what the library does not know: what stands where, the preview, and the sizes for a finger. The library's own stylesheet lies in a
  cascade layer, so a rule here wins without `!important`. It calls the library's parts by their public names (`.mantine-Button-root`), never by the
  short ones beside them, which change with each version.
- **`components/`** puts the parts together: `Wizard` is the frame of a step, `Frame` the preview's place while nothing plays, `OneOf` a choice of cards,
  `Fold` what only few need, `Choose` a button that chooses a file. Only the player (`Viewer`) is made here, because the library has none.
- **The sliders are the browser's own** (`<input type="range">`, in `Slider`). A finger that moves up or down over one moves the page or the sheet that it
  lies on, and changes nothing; the library's takes that for a change.
- There is a light look only.

## What the research says

Read on 1 January 2027 for the flat look (the first three), and on 24 December 2026 for the others. The sources are at the end.

| Finding | What the page does |
| --- | --- |
| Flat pages fail where it is not clear what can be pressed: 71 people looked 22 % longer at nine pages when their buttons and links were drawn weakly. The harm was small where a page had little on it, a layout that people know, and one thing that stood out (Nielsen Norman Group, 2017). | Each step has little on it, and the same layout. What to press next is the one full blue. |
| People know a button by its box with round corners, its edge or its ground, drawn the same everywhere. What cannot be pressed must not look like one (Nielsen Norman Group, 2015). | Five kinds of buttons, the same on every step (below). What can be chosen is a card with an edge. What folds open has an arrow. |
| A wizard shows its steps, marks the one you are on and says how many there are. Its buttons say where they lead, there is a way back, and each step explains itself (Nielsen Norman Group, 2017). | All four steps in one bar, "Step 3 of 4" over the name, a tick on what is done. *Next: export*, and a way back. A title and a sentence or two on every step. |
| Tools for work use corners of 4 to 12 px, buttons of 32 to 40 px and text of 13 to 15 px. Bigger, rounder and more colourful is rated "playful" and "friendly" (Google's research with 18,000 people). | Corners of 8 px on controls and 12 on cards. Buttons of 30 and 36 px, the one that leads on 42. Text of 15 px, 14 in controls, 13 for what is secondary. |
| Colour on one primary action; design in monochrome and keep colour for state, action and data (Apple, Vercel). | One blue. Titles are dark grey. Green and red only say that something is good or wrong. |
| Marks of a generic or toy look: gradient text, tracked capitals, pills for plain facts, icons on coloured tiles, bounce (Vercel's guide; Linear's refresh of 2026 took its coloured icon backgrounds out). | Titles are one flat colour, and plain facts are plain words. Nothing bounces or grows. |
| A text field marked only by its fill needs 3 to 1 against what surrounds it; placeholders count as text (WCAG 2.2, 1.4.11 and 1.4.3). | The edge of a field, of a place to drop a file and of a switch that is off is `gray-6`, which is darker than the library's own. Placeholders have the colour of the second text. |

One thing the page does although the research speaks against it, because the picture has it: signs stand on pale round grounds, in the steps and on a few
cards.

## The pieces

- **The name** (`art/logo.svg`): a wordmark alone, with no icon beside it, after the Talking Heads' lettering on *True Stories*: two equal halves, black
  on white over white on red (`#ec1224`), and heavy, narrow letters at a slant of 6 degrees that fill nine tenths of their half's height. The gaps in and
  between the letters are wide, so that they stay open at 40 px, and the red line, with fewer letters, is set 18 % wider. In the bar it is 44 px high, on
  a phone 61 px wide, with a thin dark edge, because its upper half is white as the bar is. These colours are the logo's own and are used for
  nothing else. The favicon (`art/favicon.svg`) is its R, white on the red. Both are drawn by hand, so no font is loaded for them.
- **The bar of steps**: one white card over the whole width. A step is a round sign and its name, with a line to the next one. The one you are on is full
  blue, with "Step 3 of 4" over its name. What is done is pale blue with a tick, what is ahead paler still with its own sign, and where a job runs a ring
  turns. Every step that was reached can be pressed.
- **The frame of a step** (`Wizard`): the preview on the left, as large in every step. Right under the video is one line (`Under`): *Your videos* on the
  left, the time at the right. What stands below that, such as Color and Smoothness, has the video's width and no more. Beside the preview the title, a
  sentence or two on what there is to do, and the controls. At the bottom a bar, with the way back on the left and the way on at the right. All of this
  ends on the same two lines, left and right (`.wide`), which are 1240 px apart at the most.
- **Cards** are white, without an edge. What can be chosen has a hairline, and a blue edge once it is chosen; a scene or an idea that is open has the blue edge too.
- **Notes**: pale blue with a sign for what helps, pale red for what went wrong.
- **Colours.** `gray-1` (`#eff1f5`) is the ground, `gray-3` a hairline, `gray-6` the edge of a field, `gray-7` (`#545b69`) the second text and `gray-9`
  (`#252a34`) the text. `blue-6` (`#3461fd`) is the blue, `blue-7` the same for words and under the mouse, `blue-0` to `blue-2` are its pale grounds.
  `teal-9` says that something is good and `red-9` that it is wrong, never without words.
- **Type.** The system's own sans-serif. A step's title is 26 px in bold, a card's 17, and nothing is under 12. Geist ExtraBold is loaded for the
  captions in the preview and nothing else.
- **Icons** are Tabler's, drawn as lines. Besides the name, the page has only the wand of *Icon style* of its own: it is a sample of how a reel's icons
  will look, one for each style, drawn by `art/draw.py` with the pens of the creative-analysis skill.
- **Buttons.** *Full blue*: what to do next, one at a time. Export has one on each of its two cards, and what is opened (a dialog, a fold) can have its
  own. *Pale blue*: what else can be done here. *Pale grey*: small changes, and what stops or takes something away. *White with an edge*: the way back,
  Undo, Cancel, Play in a dialog. *Words alone*: Watch this cut, No thanks, Your videos.
- **The video** has an edge of 4 px in `#0e1116` and nothing coloured within it.
- **A dialog** stands in the middle, over a grey veil. Color and Smoothness stand beside the video instead, which stays in sight over the veil and can be
  played. On a phone they are a sheet under it.

## In one hand: phone first

Most people will use the page on their phone, so it is laid out for one first.

So the stylesheet is written for a phone, and a wider window adds to it: what stands outside a width rule is the page in one hand, from
720 px the video stands on the left, beside what there is to do, with *Your videos* under it if the window is 600 px high or more, and from 1100 px the
gaps are wider. No rule says "narrower than". The library's sizes are for a mouse; on a touch screen of any width (`pointer: coarse`) they are a finger's.

**The page in one hand**, top to bottom:

- **The steps**, small: the wordmark leads home, the step you are on has its name, the others their sign or their tick. They scroll away.
- **The video**, a band across the screen, 40 % of its height (`--view`). It is held at the top edge while the list moves under it, so that
  what is tapped below shows above. Color and Smoothness stand beside it. Where nothing plays yet, a picture of the video stands under the title instead.
- **The title**, what there is to do, and **the list**: scenes, or ideas as rows with a small picture, since the video above shows the idea large.
- **The bottom bar**, held at the bottom edge: Undo or the way back, and Next with the step it leads to. There is no chat
  here: the user writes in the conversation beside the page, and a note over the list says so.
- **Color and Smoothness** are sheets that end under the video, which is what they change, and bring it to the top first; their last row, Play and Done,
  stays while the sliders move. The other dialogs stand in the middle, as in a wide window.
- **Export** offers *Save the video* and *Save the picture* where there is no Finder.

What the research of 24 December 2026 says, and what the page does. Read: the sources at the end, under "Phone first".

| Finding | What the page does |
| --- | --- |
| Under half of people hold a phone in one hand, three in four touch it with one thumb, and the grip changes all the time and with the task: in a lab study of 2026, people held it in one hand to scroll and hardly ever to type or to watch a video. The map of what a thumb reaches is, in its author's words, "well-known, but incorrect": people tap best in the middle and are least sure at the edges and corners, where a target needs 12 mm against 7 mm in the middle (Hoober 2013, 2017, 2022; Stellmacher and others for CHI 2026). | What is tapped most, a scene or an idea, is in the middle of the screen. What stands at an edge is pressed all the way to it: the buttons of the bottom bar answer over its whole height, down to the screen's rim. Nothing is put somewhere "because the thumb is there". |
| A target of 24 px passes WCAG 2.2 (2.5.8), 44 px its stricter rule (2.5.5) and Apple, 48 px Material and web.dev, with 8 px between; Nielsen Norman Group asks for 1 cm. | On a touch screen: the main button 48 px, others 44. What is drawn smaller (the steps and the wordmark, 32 and 35 px, a switch) answers over 44 px: measured on the phone layouts by asking the page what each point hits. `look.test.ts` checks the sizes in the stylesheet. |
| Phone video editors put the preview on top and what is worked on under it, with the tools at the bottom (Premiere on phones, CapCut, InShot). A held block that is too large left a third to a quarter of the screen to work in (Smashing Magazine). | The video is held on top, the list under it, the bar at the bottom. The video has 40 % of the height, which leaves the list about half. |
| A bar should stress one action (Material 3); what is used most belongs at the bottom (Wroblewski), the key actions in the middle and the others along the edges (Hoober). | One button in the bar is full blue, the way on. Undo is as far from it as the bar is wide. |
| A wizard's button should say where it leads, not "Next" (Nielsen Norman Group); GOV.UK says "Continue" for all. On a phone: "Step 2 of 4", earlier steps that can be tapped, never colour alone (Baymard). | Next names its step on every size: "Next: creative". The bar says "Step 2 of 4", the steps behind you have a tick, and every one that was reached can be tapped. |
| A sheet from the bottom suits a short task that needs what is behind it, not long content, and never one on another; give it a visible way out, since people close such sheets by accident and by the Back key, and lose work (Nielsen Norman Group, Material 3, Apple). | Only Color and Smoothness, where the video is needed, are sheets, of about half the screen, each with a cross and Done. Every change in them is saved as it is made, so closing one by accident loses nothing. |
| A slider's words belong above it or beside it: under it the finger covers them (Nielsen Norman Group). | On a touch screen a slider's two ends are named above it. |
| Examples of what can be asked belong in sight; a request can act on what is marked (Nielsen Norman Group 2025 and 2026, Friedman 2025). | A note over the list has two examples, which change with what is open. The scene or idea that is open is what Claude is told of. |
| A wait of 10 seconds or more needs how far it is, an estimate and a way to stop, and long work should go on in the background (Nielsen Norman Group). | The waiting pages have all of this, and are the same in one hand. An upload, the one thing that stops with the page, says "Keep this page open". |
| Safari zooms in on a field with letters under 16 px (from memory, not read). | What is typed is 16 px on a touch screen, and so is the text. |
| When the keyboard opens, neither Safari nor Chrome resizes the page: they move it (Chrome's notes). `interactive-widget=resizes-content` would resize it, and Safari has it since 27.3, with an open bug that makes the page slide and jump at every focus (WebKit 332686). | The key is not set. The fields of the page stand in its own flow, so the browser brings them over the keyboard. |
| Since Safari 26 the browser's bars take their tint from what is held at the screen's edges, and no longer from `theme-color`; the bar at the bottom needs `viewport-fit=cover` (tests by others on iOS 26 and 27). | Both are set, `theme-color` for older iPhones and Android. The band of the video is white and the bar at the bottom has the colour of the ground. The bar keeps clear of the home indicator (`env(safe-area-inset-bottom)`). |
| `overscroll-behavior: contain` keeps the page still under a dialog in Chrome 144 and Firefox 150, not yet in Safari (WebKit 243452). Chrome advises against locking the page itself. | The library locks the page under a dialog, in every browser. Color and Smoothness are the exception: the page has to bring the video to the top for them, so they only contain their own scrolling. |
| Hover styles stick after a tap, and `:active` shows on an iPhone only where something listens for touches (both from memory, not read). | Every hover style is inside `@media (hover: hover)`, which `look.test.ts` checks, and the library does the same. |
| A dragging or swiping gesture needs a plain tap that does the same (WCAG 2.5.1, 2.5.7). | Nothing has to be swiped, and nothing dragged but a slider, which is the browser's own. A file is chosen as well as dropped. Rows that are longer than the screen scroll sideways; the takes are sized so that the next one is cut off, which shows that there are more. |

Decided against a source, or where the sources disagree:

- **The bottom bar.** Hoober and Nielsen Norman Group call the argument of the thumb's reach largely wrong, Material 3 no longer recommends
  its bottom app bar, and no measured comparison of a bar at the bottom with one at the top was found. The bar is there because the
  phone editors that were read about (Premiere, CapCut, InShot) have their tools there and because it is always in sight; it is made
  large instead of being argued for.
- **A tap beside a dialog closes it** (Material allows it, Nielsen Norman Group warns of work lost by it): nothing is lost here, since no dialog holds
  something that is not saved yet. A tap on the video beside Color or Smoothness plays it, and closes nothing.
- **No swipe to close.** Apple expects one, Nielsen Norman Group says not to count on people knowing it; WCAG asks for a button either
  way, and the button is there.
- **The steps scroll away** with the page instead of staying: with the video and the bar held, a third held block would leave the list
  too little. Next, which is held, says what comes. In a wide window they stay.

**Not tested on a phone.** All of this was looked at in Chromium made to behave like a phone (375 × 812, 360 × 740, 320 × 640) and a small tablet (744 × 1133):
touch sizes, no hover, the layouts, the sheets. No iPhone and no Android phone saw it, not even
a simulator, and the app answers only on the computer it runs on (below). What a real phone alone can show is open: the keyboard over
a field, the browser's own bars, the video and its sound in Safari, and choosing a video from the phone's library.

**Where most people have it now is the pane beside the conversation** in the Claude app, about 816 px wide (30 December 2026): the layout from
720 px, with the video on the left and the bar at the bottom. That is the size to look at first.

**A phone cannot open the app yet.** `reel-ui` listens on 127.0.0.1 and refuses every other address, by design
([README](../server/README.md), "Security"). The page is ready for a phone; whether the server should answer one, on the same Wi-Fi
or otherwise, is a decision about who may reach the recordings, and it is not taken here.

## Movement

Next to none. Progress bars run, a small ring turns while something loads, a dialog fades in within 0.1 s, and a button goes down by 1 px while it is
pressed. Nothing slides, grows, rocks or bounces. With "reduce motion" on, rings and fades stop too.

## Readable by everybody

- Contrast by WCAG's formula, which `look.test.ts` works out from the theme: the text 12.7 on the ground and 14.4 on a card, the second text 6.0 and 6.8, blue
  words 5.6 and 6.3, errors 4.8 and 5.5, green 5.0 on a card, the only place it is used. White on the main button 4.9, and 6.3 under the mouse. The edge of a field
  3.3 and 3.7, the one around what is chosen 4.3 and 4.9 (both need 3).
- With a mouse, text is 15 px, never under 12, and what can be pressed is at least 24 px high, the buttons 30 or more. On a touch screen text is 16 px and
  what can be pressed answers over 44 px or more.
- Everything works from the keyboard, with a 2 px blue outline on what has the focus, a white one on the video. What has the focus never lies under
  something that is held. A sign without words has a name for a screen reader. State is never told by colour alone.
- With forced colours or "increase contrast" on, cards and buttons get a drawn edge. This is written, and was not seen with the setting on, which could not be
  switched on where the page was looked at.
- The page scrolls, and the steps, the video and the bar at the bottom stay. Only the field for the video goes along where "Your videos" are under it:
  held, it would lie over them. Looked at with a mouse at 816 × 900, 1024 × 768, 1440 × 900, 768 × 1024 and 900 × 480: nothing reaches over the side,
  there or on a touch screen. Seen in Chromium only: Safari and Firefox were not looked at.

## Do and don't

- Do look in the library before you make something.
- Do keep the full blue for what comes next. A second one in sight makes both weaker.
- Do check a new pair of colours in `look.test.ts` before you use it.
- Do let the picture speak: a frame of the video before an icon, an icon before a word.
- Don't add a shadow, a gradient or a blur. What has to stand out gets room, a card or the blue.
- Don't add a second big button, a menu, a settings page or a table.
- Don't put a colour within the dark edge around the video.

## Sources

Read on 1 January 2027: Nielsen Norman Group on [flat elements](https://www.nngroup.com/articles/flat-ui-less-attention-cause-uncertainty/) (2017), on
[what can be clicked](https://www.nngroup.com/articles/clickable-elements/) (2015) and on [wizards](https://www.nngroup.com/articles/wizards/) (2017).

Read on 24 December 2026:

- Vercel: [the design guide](https://vercel.com/design.md), Geist's [typography](https://vercel.com/geist/typography)
- Linear: [the refresh of 2026](https://linear.app/now/behind-the-latest-design-refresh)
- Apple: [color](https://developer.apple.com/design/human-interface-guidelines/color)
- Google: [the research behind Material 3 Expressive](https://design.google/library/expressive-material-design-google-research)
- W3C, WCAG 2.2: [contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html),
  [non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)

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
  WebKit, [Safari 27.0](https://webkit.org/blog/18325/webkit-features-for-safari-27-0/) and
  [27.3](https://webkit.org/blog/18661/webkit-features-for-safari-27-3/), bugs
  [332686](https://bugs.webkit.org/show_bug.cgi?id=332686), [243452](https://bugs.webkit.org/show_bug.cgi?id=243452) and
  [300523](https://bugs.webkit.org/show_bug.cgi?id=300523); [caniuse on theme-color](https://caniuse.com/meta-theme-color);
  [tests of Safari 26's bars](https://1ar.io/updates/safari-26-liquid-glass-web/)

Not found, so not relied on: a measured comparison of a bar at the bottom against one at the top; figures since 2020 on how large phones
are held; how many suggestions a chat should offer; what CapCut, TikTok and Descript themselves say about their layouts. Known only from
memory, with no page read: that an iPhone still zooms in on small fields in iOS 26 and 27, that it shows `:active` only where something
listens for touches, what its picker does to a chosen video, that a locked phone stops an upload, and what a page served over plain http
may not use (keeping the screen awake, the clipboard, sharing).
