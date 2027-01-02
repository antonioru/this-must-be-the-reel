<p align="center">
  <img src="docs/readme/logo.svg" width="100%" alt="This must be the reel">
</p>

<!-- An h2 on purpose: at the size of an h1, the first line is wider than GitHub's column, and its last word wraps. -->
<h2 align="center">One talking-head video, with every take and every mistake.<br>One polished reel, with graphics, ready to post.</h2>

<p align="center">
  <b>This must be the reel</b> is a plugin for Claude Code that edits your video for you.<br>
  It picks your best takes, cuts pauses and stumbles, frames you, and writes the captions.<br>
  The graphics fit your words: drawings with sounds, memes, real logos and news articles.<br>
  You get a vertical video in 4K and a cover, for Instagram, TikTok or YouTube Shorts.
</p>

<p align="center">
  <a href="#get-it-in-three-steps-no-tech-skills-needed"><b>Get it in three steps</b></a> &nbsp;·&nbsp;
  <a href="#ten-jobs-you-no-longer-have"><b>What it does for you</b></a> &nbsp;·&nbsp;
  <a href="#then-just-tell-claude"><b>Change it by chat</b></a> &nbsp;·&nbsp;
  <a href="#when-something-does-not-work"><b>Help</b></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/readme/hero-still.webp">
    <img src="docs/readme/hero.webp" width="100%" alt="Left, what you film: someone at a desk, off to one side, talking. Right, what you post: the same words, closer and in the middle, with captions, and drawings that pop up at the right word. Between them, a small robot with thick glasses.">
  </picture>
</p>

## On this page

- [This is not just a reel editor](#this-is-not-just-a-reel-editor): what makes it different
- [Get it in three steps, no tech skills needed](#get-it-in-three-steps-no-tech-skills-needed)
- [Ten jobs you no longer have](#ten-jobs-you-no-longer-have): what it does to your video
- [Four steps, and no timeline](#four-steps-and-no-timeline): how you work with it
- [Then just tell Claude](#then-just-tell-claude): how you change things by chat
- [What you need](#what-you-need), and how long it takes
- [Your videos stay with you](#your-videos-stay-with-you): where they are, and what leaves your computer
- [Update it, or remove it](#update-it-or-remove-it)
- [When something does not work](#when-something-does-not-work)

## This is not just a reel editor

An editor gives you a timeline and a hundred buttons. The rest is up to you: you have to know that a head belongs in the middle, that pauses make
people scroll on, that your voice is too quiet for a phone, and which button fixes each of these.

This one knows. Think of it as a video nerd who sits down with your recording, does all the technical work, and asks you only about taste.
You never see a timeline.

<p align="center">
  <img src="docs/readme/poster.webp" width="100%" alt="One moment of a finished reel, with notes on what was done to it: picked from 7 tries, head in the middle, colour and skin cleaned up, voice like on the radio, an icon and a sound for this word, the camera moves, captions word by word, no pauses, no stumbles.">
</p>

## Get it in three steps, no tech skills needed

It is a plugin for Claude Code, and it runs on your own computer. You download one small file, and give it to Claude.

<p align="center">
  <img src="docs/readme/install.webp" width="100%" alt="One: download it, the file this-must-be-the-reel.zip, and leave it zipped. Two: give it to Claude: Plugins, Add, Upload plugin. Three: ask for it in the Code tab, 'Open the reel editor', and the editor opens.">
</p>

**Before you start**, get the [Claude app](https://claude.com/download) and sign in. You need a paid Claude plan: the tab **Code**, where the editor
opens, does not work with the free one. ([What else you need](#what-you-need))

### 1. Download it

**[Download this-must-be-the-reel.zip](https://github.com/antonioru/this-must-be-the-reel/releases/latest/download/this-must-be-the-reel.zip)**
(1 MB), and leave it zipped: Claude takes the file as it is.

On a Mac, Safari may unpack it by itself, and you find a folder in its place. Then click that folder with the right button, and choose **Compress**.

### 2. Give it to Claude

In the Claude app, click **Plugins** at the side. (If it says **Customize** there, click that, then **Plugins**.) Click **Add** (or **New**), then
**Upload plugin**. Choose the file, and press **Upload**.

Claude may ask whether you trust it, as a plugin can run programs on your computer. This one does: it is a video editor. All of its code is on this page,
for anybody to read.

### 3. Ask for the editor

> [!IMPORTANT]
> This happens in the tab **Code** of the Claude app. The app's normal chat cannot open the editor.

Choose the tab **Code**, and press **+ New** (in some versions, **New session**). Under the box that you write in, choose two things: your own
computer (**Local**, not **Cloud**), and a folder. Any new, empty folder will do, as the editor does not use it. Then write this, and send it:

```
Open the reel editor
```

Claude asks whether it may use "this-must-be-the-reel:open". Say yes, and that it need not ask again. The editor opens right beside the chat. Only
the first time, that takes a few minutes, because it fetches its tools.

Now drop your video in. From here on, this is all you do: a new chat in **Code**, and "Open the reel editor".

<details>
<summary>You are on Linux, or like a terminal better? These are the lines to type there.</summary>

To install it. Then start `claude`, and write: Open the reel editor

```bash
claude plugin install this-must-be-the-reel --marketplace https://raw.githubusercontent.com/antonioru/this-must-be-the-reel/main/.claude-plugin/marketplace.json
```

To update it:

```bash
claude plugin update this-must-be-the-reel@effortless
```

To remove it, with all that it fetched:

```bash
claude plugin uninstall this-must-be-the-reel@effortless
```

</details>

## Ten jobs you no longer have

The pictures here are from two real reels that were made with it. Only the newspaper is made up.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/head.webp" width="100%" alt="Before: the head is off to one side. After: the same moment, with the head in the middle.">
<h3>Your head goes in the middle</h3>
It looks for your face five times a second, and crops every shot so that your eyes sit where people look: in the middle, a little above half way.
You sat off to one side? Nobody will know.<br><br>
<sub>Video nerds call it <b>reframing</b>.</sub>
</td>
<td width="50%" valign="top">
<img src="docs/readme/takes.webp" width="100%" alt="Five tries of the same sentence. Four are crossed out, the second one has a star.">
<h3>It finds your best try</h3>
Say it as often as you need, and leave the camera running. It finds every try of every sentence, leaves out the false starts, and puts the best one
in. Not your favourite? The others are one click away.<br><br>
<sub>Video nerds call it <b>take selection</b>.</sub>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/pauses.webp" width="100%" alt="The sound of a recording of 7 minutes 18 seconds, with the few parts that were kept. Below, what is left: 52 seconds.">
<h3>The dead air goes</h3>
Silences, stumbles and "okay, one more time" are cut out. Each cut sits in a quiet moment, so that no word loses its start or its end. This
recording went from 7 minutes 18 to 52 seconds.<br><br>
<sub>Video nerds call it <b>silence trimming</b> and <b>jump cuts</b>.</sub>
</td>
<td width="50%" valign="top">
<img src="docs/readme/camera.webp" width="100%" alt="The same moment three times: wide, close, and closer.">
<h3>One camera looks like three</h3>
Wide, close and closer, while you talk, with a push towards you at the end of a thought. Add your text and write a word in CAPITALS, and the picture
jumps in on it.<br><br>
<sub>Video nerds call it <b>punch-ins</b> and <b>push-ins</b>.</sub>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/colour.webp" width="100%" alt="The same face in six looks: Automatic, As filmed, Warm, Fresh, Vivid, and Black and white.">
<h3>You look well rested</h3>
The colours are set right. Pores and fine lines fade a little, while eyes, brows and beard stay sharp. Six looks are one click away.<br><br>
<sub>Video nerds call it <b>colour grading</b> and <b>skin retouching</b>.</sub>
</td>
<td width="50%" valign="top">
<img src="docs/readme/voice.webp" width="100%" alt="The sound of the same sentence twice. As filmed, it is almost a flat line. Finished, it fills the picture.">
<h3>Your voice fills the phone</h3>
The room goes quiet between your words, loud and soft come closer together, and the reel gets as loud as a reel has to be. The picture is one
sentence, before and after.<br><br>
<sub>Video nerds call it <b>EQ</b>, <b>noise gate</b>, <b>compressor</b> and <b>−15.5 LUFS</b>.</sub>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/captions.webp" width="100%" alt="Three captions in a row, each with only the words that are being said.">
<h3>Captions that keep up with you</h3>
One to three words at a time, right when you say them. Add the text that you read from, and names are spelled your way. After the export, it listens
to the finished video once more and checks every caption.<br><br>
<sub>Video nerds call it <b>burned-in captions</b>. You get an <b>.srt file</b> too.</sub>
</td>
<td width="50%" valign="top">
<img src="docs/readme/icons.webp" width="100%" alt="Hand-drawn icons, such as a robot doctor with big ears and a price tag for 324 dollars, and 8-bit ones, such as a dog, a cat and a beer. Around them: Ka-ching! Woof! Pop!">
<h3>Pictures drawn for your words</h3>
Claude draws little pictures for what you say, in your choice of two styles, hand-drawn or 8-bit, and makes a sound for each. It finds memes and real
company logos, too.<br><br>
<sub>Video nerds call it <b>motion graphics</b> and <b>sound design</b>.</sub>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/news.webp" width="100%" alt="A link is pasted. In the reel, the headline of that page shows in the upper half, with a part of it marked, and the speaker below.">
<h3>Paste a link, show the news</h3>
You talk about an article? Paste its link. It shows on a split screen while you speak about it, quoted word for word, with the line that matters
marked. Up to 12 links per video.<br><br>
<sub>Video nerds call it <b>split screen</b>.</sub>
</td>
<td width="50%" valign="top">
<img src="docs/readme/cover.webp" width="100%" alt="Two covers: the speaker is cut out, the title goes behind the head, and icons of the reel stand around.">
<h3>A cover that gets the tap</h3>
You are cut out of your own video, and the title goes behind your head. You get three ideas for it, and you can change the words.<br><br>
<sub>Video nerds call it <b>thumbnail</b> and <b>masking</b>.</sub>
</td>
</tr>
</table>

And the small things that nobody sees: a slow sentence plays a little faster, without a chipmunk voice. Your eyes stay in the same place from one cut
to the next. A normal 1080p recording comes out in 4K, with captions and drawings that are sharp at that size. And your own file stays as it was.

## Four steps, and no timeline

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/upload.webp" width="100%" alt="The first step of the editor: a place to drop your video, and one for your text.">
<b>Upload.</b> Drop your video in, as it comes from your phone. You read from a text? Add it.
</td>
<td width="50%" valign="top">
<img src="docs/readme/scenes.webp" width="100%" alt="The second step: the reel on the left, and on the right a scene with all its takes to choose from.">
<b>Scenes.</b> Your reel is already cut. Take another try, move a start or an end, make a scene a little faster. Too long? Leave a scene out.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/readme/creative.webp" width="100%" alt="The third step: a wall of ideas, each with a picture of how it looks in the reel, and the buttons Keep and Remove.">
<b>Creative.</b> Claude proposes pictures, sounds and memes, and shows your news. Keep what you like, remove the rest.
</td>
<td width="50%" valign="top">
<img src="docs/readme/export.webp" width="100%" alt="The fourth step: a button for the finished video in 4K, and the cover.">
<b>Export.</b> The finished video in 4K, and its cover. Post them.
</td>
</tr>
</table>

## Then just tell Claude

The editor sits beside your chat, and Claude sees what you have open there. So don't look for a button. Write what bothers you, the way you would
say it to a person.

<p align="center">
  <img src="docs/readme/talk.webp" width="100%" alt="You say it: make the price tag bigger, this cut comes too early, use my third try here. It happens: in the editor beside the chat, the price tag shows big above the speaker's head.">
</p>

| You write | What you get |
|---|---|
| "This cut comes too early" | The scene goes on for a moment longer |
| "Use my third try here" | Another take goes in, cut, framed and captioned like the rest |
| "Make it bigger" | The picture that you are looking at grows |
| "It jumps around too much" | Fewer close-ups and zooms |
| "Put their logo there" | Claude looks for the real one, and shows it on the right word |
| "The caption says *eyes lop*, it should say *AI slop*" | It reads right, wherever you say it |
| "Export it" | Your video |

You changed your mind? **Undo** takes it back. All of it runs on your own Claude plan, in that same chat: there is nothing else to connect.

## What you need

- **A computer**: a Mac with macOS 15 or later, a PC with Windows 10 or later, or Linux. 5 GB free on its disk, and room for your videos.
- **Claude Code**, with a paid Claude plan. On a Mac or a PC, the easiest way is the [Claude app](https://claude.com/download), with its **Code** tab.
  This page takes you there step by step: https://code.claude.com/docs/en/desktop-quickstart. On Linux, or if you like a terminal better:
  https://code.claude.com/docs/en/setup, and then the lines at the end of [step 3](#3-ask-for-the-editor). There, a Console account does too, and you
  pay for each use; the editor then opens in your browser.
- **A video of you, talking to the camera.** In English, or in one of 24 other languages, which are a beta for now: Bulgarian, Croatian, Czech, Danish,
  Dutch, Estonian, Finnish, French, German, Greek, Hungarian, Italian, Latvian, Lithuanian, Maltese, Polish, Portuguese, Romanian, Russian, Slovak,
  Slovenian, Spanish, Swedish and Ukrainian. You choose yours in the first step. If you forget, it notices, and asks.

**How long it takes**

| What | How long |
|---|---|
| Opening it for the first time | A few minutes: it fetches up to 250 MB |
| Your first video | It fetches 0.7 GB more, once |
| Another language than English, the first time | Its own 0.7 GB, once for all 24. It asks before |
| Finding your best takes | About a quarter of the video's length. A video from a phone is prepared first, which takes longer |
| The ideas of the step Creative | 10 to 15 minutes: a coffee |
| The video in 4K | About 6 minutes for each finished minute |

Keep the chat open while you work: when you close it, the editor closes too. Nothing that you did gets lost.

## Your videos stay with you

Everything you make is in the folder `Movies/Reels` on a Mac, `Videos\Reels` on Windows and `Videos/Reels` on Linux. Finished videos are in
`projects`, in the folder of each reel, under `exports`. The editor puts a copy of each video you upload into `input`. An update leaves
`Reels` alone, and so does a removal: when you no longer need a reel, delete its folder and that copy yourself.

**What leaves your computer:** when Claude makes the ideas, the cover or a change for you, it gets the words of the video, your text if you uploaded
one, and some still pictures, under your own Claude plan. To find logos and memes, a few search words go to Iconify, Wikimedia Commons, Giphy,
Tenor and Imgflip. The news links that you paste are opened, as your browser would. The video itself stays with you.

Memes, logos and sounds belong to the people who made them: make sure that you may use them before you post. For the sounds, the last step
tells you what it knows.

## Update it, or remove it

First quit Claude, and open it again: that closes the editor. To close the window of the Claude app is not enough. On a Mac press Cmd+Q, on
Windows quit it with a right click on its icon beside the clock. A restart of the computer does it too.

**To update it**, [download the file again](https://github.com/antonioru/this-must-be-the-reel/releases/latest/download/this-must-be-the-reel.zip),
and [give it to Claude](#2-give-it-to-claude) as you did the first time. If the app asks, choose **Replace**. The new version is there in the next
chat.

**To remove it**, click **Plugins** at the side, open it there, and choose **Remove** in its menu. Your folder `Reels` stays as it is. The tools that it
fetched stay too, about 2 GB, in a folder that your computer hides. To delete them:

- On a Mac, click on the desktop, press Cmd+Shift+G, paste `~/.claude/plugins/data`, and press Enter.
- On Windows, open any folder, paste `%USERPROFILE%\.claude\plugins\data` into the line at its top, and press Enter.
- There, delete the folder `this-must-be-the-reel-inline`.

## When something does not work

| What you see | What to do |
|---|---|
| There is no **Upload plugin** | Update the Claude app. In a Team or Enterprise plan, its owner decides who may add plugins: ask them. |
| Claude does not take the file | Download it again, with another browser than Safari, and choose `this-must-be-the-reel.zip` itself, not a folder and not a file from inside it. |
| Claude does not know the editor, or asks which one you mean | You are in the app's normal chat, or in one that is older than step 2. Start a new one in the tab **Code**, and write it there. Still not? Quit Claude, open it again, and start one more. |
| Nothing opens | Ask Claude, in the same chat: "why did the editor not open?" Most often the computer is not online, or its disk is full. |
| Claude says that it may not open the editor | Write: `/this-must-be-the-reel:open You may start the editor.` If Claude asks, say yes. |
| "Write this to Claude in the chat" | Claude did not notice that you pressed a button. Copy the words that the page shows there into the chat that opened the editor, and send them. |
| "The app is not answering" | The editor closed, mostly because its chat did. Write "Open the reel editor" again. All that you did is there. |
| "Choose a video" does nothing beside the chat | Drag the file onto the page, or tell Claude where it is: "take the video on my desktop". |
| "This computer did not let the app open …" on a Mac | Click that folder in the Finder and press Cmd+I. If "Locked" is ticked there, take the tick away and try again. If not, tell Claude what you see there. |
| "This computer did not let the app open …" on Windows | Windows guards the folder. Tell Claude what you see: it shows you how to allow the editor's two programs, and the protection stays on. |
| Windows 11 says that Smart App Control blocked something | This protection stops programs that Microsoft does not know yet, and makes no exception for one of them. The editor does not run on this PC for now. |
| It takes long | See [how long it takes](#what-you-need). A phone's video in 4K is prepared first, for several times its length. |
| Anything else | Tell Claude what you see. It can read what the editor says. |

<br>

<p align="center">
  <img src="docs/readme/nerd.svg" width="130" alt=""><br>
  <b>You talk. The nerd does the rest.</b><br>
  <sub>Free to use, change and share, under the <a href="LICENSE">MIT licence</a>. <a href="NOTICE.md">NOTICE.md</a> lists the parts that other people made.<br>
  Do you write code? <a href="AGENTS.md">This is how to work on it</a>.</sub>
</p>
