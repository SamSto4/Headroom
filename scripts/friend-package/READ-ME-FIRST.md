# Headroom's prompt coach for Claude Code

{test_note}Thanks for trying this. It is a mod for Claude Code. Build {commit}, rules version {version}.

You need Claude Code's command-line tool, the `claude` command, to install it. Type `claude --version` in a terminal to check. If you only have the desktop app, install the command-line tool first (https://claude.com/claude-code). After that the mod works in the terminal, the desktop app and VS Code.

## What it does

It looks only at **build requests**: prompts that ask Claude to make or change something. Replies, questions, short requests and slash commands go through untouched.

- **A score out of 10.** It checks 7 points, such as the goal, where to work and what "finished" looks like. In the terminal a line above the prompt box shows the score as you type. In the desktop app and VS Code the score shows when you press Enter.
- **Holds a weak build request once.** When a prompt misses too much, it is not sent at first: a panel shows what to add. Then:
  - in the terminal, your text stays in the box: edit it, or press Enter again to send it as it is;
  - in the desktop app and VS Code, the box is emptied: click **Send anyway** on the panel to send it as it was, or type a better version and press Enter.
- **Skip it any time** by ending a prompt with `!!`, for example `make a web page !!`.
- **Tips.** A prompt that is close may get a one-line tip as it is sent.

The list of held prompts lasts until you restart Claude Code.

## Your privacy

Everything stays on your computer. The mod sends nothing anywhere and has no account.

It writes:
- a small log of its holds in `~/.headroom/mod-log` (on Windows, `%USERPROFILE%\.headroom\mod-log`), with scores and which points were missing, never your prompt text;
- its own files, in `~/.headroom/claude-mod`;
- its entry in Claude Code's plugin settings.

The uninstaller removes all of these. It asks before deleting the log.

## Install

1. Unzip the file. On Windows, use "Extract All"; it makes a folder with another `headroom-mod` folder inside. Use the inner one, the one with `install.ps1` in it.
2. Open a terminal in that folder:
   - **Mac:** open Terminal, type `cd ` (with a space), drag the folder onto the window, and press Enter.
   - **Windows:** open the folder, click the address bar, type `powershell`, and press Enter.
3. Run the line for your computer. It asks before changing anything.
   - **Mac or Linux:** `sh install.sh`
   - **Windows:** `powershell -ExecutionPolicy Bypass -File install.ps1`
4. Start a new Claude Code session.

## Remove it

From the same folder:

- **Mac or Linux:** `sh uninstall.sh`
- **Windows:** `powershell -ExecutionPolicy Bypass -File uninstall.ps1`

## Feedback

After a few days of normal use, fill in `FEEDBACK.md` from this folder and send it back to whoever gave you the mod. Please describe your prompts instead of pasting them.
