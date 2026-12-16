# Headroom for Claude Code: the app and the prompt coach

Thanks for trying this. Headroom has two parts, and this package installs both. Build {commit}, rules version {version}.

- **The prompt coach**, a mod that runs inside Claude Code. It scores the build requests you type, out of 10, and holds a weak one once, showing what to add.
- **The app**, a dashboard that opens in your web browser. It shows your prompt scores, your token use, the points you usually miss, and ranked tips. It runs on your computer only.

## What you need

- A Mac or a Windows PC, and an internet connection while you install. The installer downloads uv (a Python tool manager), Python 3.13 and Flask, from uv's and Python's own download sites. After that, Headroom needs no internet.
- Claude Code's command-line tool, the `claude` command, if you want the prompt coach. Type `claude --version` in a terminal to check. Without it the app still installs; the installer says so and skips the coach.

## What it does

The coach looks only at **build requests**: prompts that ask Claude to make or change something. Replies, questions, short requests and slash commands go through untouched.

- A score out of 10 for 7 points, such as the goal, where to work and what "finished" looks like.
- A weak build request is held once. In the terminal your text stays in the box: edit it, or press Enter again to send it as it is. In the desktop app and VS Code the box is emptied: click **Send anyway**, or type a better version.
- End a prompt with `!!` to skip the coach, for example `make a web page !!`.

To open the app, type `headroom` in a terminal. Your browser opens on a page that only your computer can reach. Close the browser tab whenever you like; Headroom stops its app after a while with nobody using it.

## Your privacy

Everything stays on your computer. There is no account and nothing is sent anywhere. The one exception is a feature you must switch on yourself: the app's tips and "Plan and write" can ask your own Claude Code for help, sending a summary and not your prompts, with a daily limit.

Headroom keeps these on your computer:
- **A copy of what it reads from Claude Code's own logs** (`~/.claude/projects`, which it only reads and never changes), in `~/.headroom`: your prompts' text, the scores, and token counts. The app's **Profile** page shows what is kept and lets you pause collecting or delete it.
- **The coach's log of its holds**, in `~/.headroom/mod-log`: scores and which points were missing, never your prompt text.
- **Its programs**: the app, managed by uv, and the coach in `~/.headroom/claude-mod` plus its entry in Claude Code's plugin settings.

On Windows, `~` means `%USERPROFILE%`.

## Install

1. Unzip the file. On Windows, use "Extract All"; it makes a folder with another `headroom-app` folder inside. Use the inner one, the one with `install.ps1` in it.
2. Open a terminal in that folder:
   - **Mac:** open Terminal, type `cd ` (with a space), drag the folder onto the window, and press Enter.
   - **Windows:** open the folder, click the address bar, type `powershell`, and press Enter.
3. Run the line for your computer. It asks before it changes Claude Code, adds skills, or edits your PATH, and you can say no to each.
   - **Mac or Linux:** `sh install.sh`
   - **Windows:** `powershell -ExecutionPolicy Bypass -File install.ps1`
4. Open a new terminal, then type `headroom` to open the app. Start a new Claude Code session to get the prompt coach.

Installing again later, from a newer package, upgrades it. If you tried the earlier prompt-coach-only package, this replaces it: the coach is updated in place and your log is kept.

## Your first five minutes

1. **Start a new Claude Code chat.** The first time, a short tour shows how the coach's panel works. Type `/headroom-tour` to see it again.
2. **Look above the prompt box.** After the tour, a small Headroom line sits there at the start of every chat. That is the coach, ready. Click "Headroom" on it to open the app.
3. **Type a weak build request**, such as `Let's make a web page.` The coach holds it once and shows its score out of 10 and what to add. Edit it, or send it as it is (see "What it does").
4. **Type `headroom` in a terminal.** The app's cards say "No data yet" until you have typed a few tasks in Claude Code. Open Home again after that and it fills in: your latest score, the point you miss most and your token use.
5. **Then try Plan and write.** It is at the top of every page in the app. Answer one step per point, or paste a draft, and the score updates as you type. Copy the result into Claude Code.

## Remove it

From the same folder:

- **Mac or Linux:** `sh uninstall.sh`
- **Windows:** `powershell -ExecutionPolicy Bypass -File uninstall.ps1`

It removes the coach from Claude Code, the app, and the `headroom` command, then asks whether to delete `~/.headroom` as well. It leaves alone the skills Headroom may have added to `~/.claude/skills`, because they are yours.

## Feedback

After a few days of normal use, fill in `FEEDBACK.md` from this folder and send it back to whoever gave you this package. Please describe your prompts instead of pasting them.
