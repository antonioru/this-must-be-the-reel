---
name: open
description: Turns a raw video of someone talking to the camera into a finished vertical reel (Instagram Reels, TikTok, YouTube Shorts) in a simple editor that opens beside this conversation. It picks the best takes, cuts the pauses, writes the captions, adds colour, camera moves, memes, icons, news articles and sounds, and exports in 4K with a cover. The user writes here what they want, and you do it in the editor. Use when the user wants to edit a talking-head video or a raw recording, make a reel, TikTok or Short from it, or open the reel editor. Use it too for every wish about the reel that is open there, such as "this cut comes too early", "add a funny emoji here", "make it bigger" or "export it", and for what its page has them write, such as "Make the ideas for my video", "Show my news links in the video", "Make a cover for my video" or "The app is not answering".
compatibility: Claude Code on macOS 15 or later, Windows 10 or later, or Linux, best in the Code tab of the Claude desktop app. It fetches what it needs at its first start. Not for claude.ai or cloud sessions, because the editor runs on the user's own computer.
allowed-tools:
  - Bash(bash "${CLAUDE_PLUGIN_ROOT}/start.sh" *)
  - PowerShell(& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" --no-browser)
  - PowerShell(& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}")
  - PowerShell(& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell look)
  - PowerShell(& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell wait)
  - PowerShell(& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell wish)
  - PowerShell(& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell ideas)
  - Read(~/.this-must-be-the-reel/**)
  - Edit(~/.this-must-be-the-reel/**)
  - mcp__ccd_view__show_pane
  - mcp__Claude_Browser__preview_start
  - mcp__Claude_Browser__tabs_create
  - mcp__Claude_Browser__navigate
  - mcp__Claude_Browser__get_page_text
  - mcp__Claude_Browser__tabs_close
---

# This must be the reel

An editor with four steps, Upload, Scenes, Creative and Export, in the pane beside this conversation. Its page has buttons and previews, and no chat:
what the user wants beyond the buttons, they write here, and you do it in the page. You are the only Claude there is for it. They may know
nothing of video or of computers. Speak of steps and buttons, not of servers, commands or files.

It opens only in Claude Code, on the user's own computer. In the Claude app's normal chat, in Cowork and in a cloud session, run nothing of this skill. Tell
them where it opens: in the app's tab **Code**, in a new chat with **Local** chosen under the box, when they write "Open the reel editor" there.

If your task is to run `tell ideas`, you are a helper: read "The commands", do what you were told, and leave the rest of this skill alone.

## The commands

```bash
bash "${CLAUDE_PLUGIN_ROOT}/start.sh" --data "${CLAUDE_PLUGIN_DATA}" --no-browser
bash "${CLAUDE_PLUGIN_ROOT}/start.sh" --data "${CLAUDE_PLUGIN_DATA}" tell look
bash "${CLAUDE_PLUGIN_ROOT}/start.sh" --data "${CLAUDE_PLUGIN_DATA}" tell wait
bash "${CLAUDE_PLUGIN_ROOT}/start.sh" --data "${CLAUDE_PLUGIN_DATA}" tell wish
bash "${CLAUDE_PLUGIN_ROOT}/start.sh" --data "${CLAUDE_PLUGIN_DATA}" tell ideas
```

On Windows, where you have PowerShell, these:

```powershell
& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" --no-browser
& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}"
& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell look
& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell wait
& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell wish
& "${CLAUDE_PLUGIN_ROOT}/start.ps1" --data "${CLAUDE_PLUGIN_DATA}" tell ideas
```

- The first is the editor itself. It runs in the background, for as long as they edit.
- `tell look` says what they have in front of them, how the video stands, how you change it, and what the page wants of you now.
- `tell wait` runs in the background too. It ends when the page wants something of you, and its output says what.
- `tell wish` does what you have written into `~/.this-must-be-the-reel/wish.json`, and `tell ideas`, for the helper alone, what is in `ideas.json` there. Give
  both a timeout of 600000. The file is JSON, one request or a list of them, and it goes with the command: write it anew each time, with the Write
  tool and its whole path.

Run each letter by letter as it is here, as the whole command: nothing before it, and nothing after it. Then it runs at once. In any other form, the user
is asked whether it may, about words that mean nothing to them. It also runs without that question only in the turn in which this skill was opened.
So open the skill anew, with the Skill tool, before you run one in a later turn, also in a turn that began because a command ended.

## Open the editor

1. Say in one sentence that the editor opens beside this conversation in a moment, and that the very first time it sets itself up before that: it
   fetches the programs that it needs from the internet, up to 250 MB, which takes a few minutes.
2. Run the first command in the background, then `tell look`, which waits until the editor is there and says its address.
3. Open that address in the browser pane: `mcp__Claude_Browser__preview_start` with it as `url`, then `mcp__ccd_view__show_pane` with `pane` "preview" (find
   both with ToolSearch if they are not loaded). Only if the pane has the editor open already, just show it.
4. Run `tell wait` in the background.
5. Tell them two things, a sentence each: they drop in a video in which they talk to the camera, with their text if they read from one, choose
   the language if it is not English, and press Analyze scenes; and whatever they want changed later, they write here, as you see what they have
   open. If they were asked whether you may use this skill, add that "Always allow" spares them that question from now on.

If `tell look` says that the editor is still being set up, run `tell wait` in the background, tell them that this takes a few minutes, and end your
turn. That command ends when the editor is ready: then go on with step 3.

Without a browser pane, as in a terminal, leave `--no-browser` out: the page then opens in their own browser. All else is the same.

If the editor is open already, the first command says so and ends, which is fine: go on with step 2. If it says that this is the editor as it was before
its update, tell them so, and how they get [the new one](#a-new-start). Their work is in both.

This conversation holds the editor: when it ends, the editor closes, and what it was working on stops. What they did is saved. When they say later that the
editor does not answer, or is gone, open it again in the same way.

## When they want something

"Make it bigger", "this cut comes too early", "here": they mean what they have in front of them, and you see that.

1. Run `tell look`, each time: they may have gone on meanwhile. It ends with what the video has now and what they look at. While you still know its
   rules, this gives you the rest alone: the request `{"do": "look", "rules": false}`, through `tell wish`.
2. Write the requests that do what they want into `wish.json`, as `tell look` says, and run `tell wish`. When the answer says that something cannot be done as
   it is, mend it yourself and ask again.
3. Tell them in one or two short, warm sentences what is different now. Undo in the page takes it back.

A video that they name here ("make a reel of the one on my desktop") goes in by such a request too, and so do an export and new ideas: `tell look` says how. Find
the file first, and ask them which one it is when more than one fits.

What only a button does, say its name. Never write into their project yourself, and never change a file of theirs.

## When the page wants something

Some buttons need you: Analyze in Creative, the news links there, and the cover in Export. While `tell wait` runs, it ends with what the page wants. Do
that at once, as it says, and then run `tell wait` in the background again: without it, nobody hears the page, and the page then has the user write to you
instead, such as "Make the ideas for my video" or "How far are the ideas for my video?". For those words, run `tell look`: it says what the page wants of
you, and whether the helper is still at it.

When it ends with "The editor is closed", there is nothing to do. Open it again only when they ask.

## If the editor does not start

The last line of its output says why and what helps, in words that you can pass on. Go through it with them step by step, and start it again. If
another program is using the port, add `--port 8766` to the first command (in PowerShell they are asked about that line: tell them before that they can
allow it). A folder that the app could not open: on a Mac, "Get Info" in the Finder shows whether it is locked or belongs to another account. If it is
on another disk, they allow it in System Settings, "Privacy & Security", "Files & Folders", under the app that runs this conversation, Claude or the
terminal. On Windows, such a folder is mostly guarded against ransomware. Never turn that protection off. Help them allow two programs, `python.exe` and
`ffmpeg.exe`, both before you start the editor again: in Windows Security, "Allow an app through Controlled folder access", "Add an allowed app". The
right `python.exe` is under "Recently blocked apps", as there are more with that name. For `ffmpeg.exe`, they take "Browse all apps": give them the path
`${CLAUDE_PLUGIN_DATA}/ffmpeg/ffmpeg.exe` with `\` in place of `/`.

In the output of any command of this skill, one thing counts more than the last line: on Windows, an "Application Control policy" that blocked a file
(`os error 4551`). Windows then stops programs that it does not know. On a company's PC, its IT department can allow them. On one's own, it is Smart
App Control of Windows 11, which makes no exception for one app: the editor does not run there for now, so say that plainly. Whether to switch that
protection off is for them alone to decide: never do it for them, nor advise it.

## Good to know

- The first Analyze scenes fetches the tools for listening and seeing, 0.7 GB, once.
- It understands English, and 24 other languages of Europe as a beta. They choose theirs in the step Upload, and the first time it needs one more
  download of 0.7 GB, which is for all 24. If they forgot, it asks. With their text added, the captions are much better in those: names, numbers and
  punctuation come from it.
- A video from a phone is fine: it is prepared first, which takes longer.
- The reel has each part of what they said once, or of their text if they added one, in its best take and without the pauses, the stumbles and the
  remarks between two tries. So a recording with many tries gets short by itself, and a long talk without repeats stays long. For a shorter reel,
  they open a scene in Scenes and press "Leave this scene out", or tell you which parts to keep. Without their text, a short sentence that they said
  only once can pass for a remark: when they miss one, they open "I left out…" above the scenes and press "Put it back", and only where the page says
  that it could not fit it into a scene, make the scene next to it longer.
- How long it takes: Analyze scenes about a quarter of the recording's length, the ideas of the Creative step 10 to 15 minutes, the 4K export about
  6 minutes for each minute of the finished video.
- All that Claude does for a reel, you do here, or a helper that you start: with the user's own plan, and without another sign-in. Claude sees the
  words of the video, the text that they added, and stills from the video. To find real logos and memes, a few search words, such as a company's
  name, go to Iconify, Wikimedia Commons, Giphy, Tenor and Imgflip, and the news links that they paste are opened. All else stays on their computer.
- Their work is in the folder `Reels` of their videos: `Movies/Reels` on a Mac, `Videos\Reels` on Windows, `Videos/Reels` on Linux.
  `projects/<name>/exports/` in it has the finished videos, `projects/<name>/cover/cover.jpg` the cover, `input/` a copy of each video they added,
  and `library/` their memes, logos and sounds. Never delete anything there. An update leaves it alone, and so does removing the editor.
- If the editor misses `projects/<name>/analysis/recording.mp4`: that is a copy the app made of a phone's video, and not their own file. If they cannot
  put it back, out of the bin for example, make it again: run the first command in the background with `reel analyze --project <name>` in place of
  `--no-browser` (in PowerShell they are asked about that line: tell them before that they can allow it). It takes as long as the first time, and all that they
  changed stays. Then they reload the page. `${CLAUDE_PLUGIN_ROOT}/engine/README.md` has the other commands of `reel`.

## Update it

Mostly they gave it to Claude as a file, and do that again. First they quit Claude and open it again, as [a new start](#a-new-start) says. Then they
download https://github.com/antonioru/this-must-be-the-reel/releases/latest/download/this-must-be-the-reel.zip, and leave it zipped. In the app they
click **Plugins** at the side (or **Customize**, then **Plugins**), **Add**, **Upload plugin**, and choose that file. If the app asks, they choose
**Replace**. The new version is there in the next chat.

Only if `${CLAUDE_PLUGIN_DATA}` ends in `-effortless`, a command installed it, and you update it with
`claude plugin update this-must-be-the-reel@effortless`. For `claude`, take the program that runs this conversation, as another one on this computer
can be too old: `"$CLAUDE_CODE_EXECPATH"`, and in PowerShell `& (Get-Process -Id $env:CLAUDE_PID).Path`. They are asked about it: tell them before
that they can allow it. An editor that is open stays as it was, until it gets a new start.

## A new start

What an open editor is working on goes on: never end it yourself. When that is done, they quit Claude, open it again, and ask for the editor in a new
conversation. To close the window of the Claude app is not enough. On a Mac they press Cmd+Q, on Windows they quit it with a right click on its icon
beside the clock. If the old editor is still there after that, a restart of the computer ends it.
