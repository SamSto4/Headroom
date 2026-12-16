#!/bin/sh
# Removes Headroom (the app and its mod) from this computer, on macOS or Linux.
#
#   sh uninstall.sh
#
# In order:
#   1. Stops Headroom's app if it is running.
#   2. Removes the mod from Claude Code and deletes its files (files/uninstall-mod.sh).
#   3. Removes the headroom command (uv tool uninstall headroom).
#   4. Asks whether to delete Headroom's data folder, ~/.headroom: the scores and history Headroom
#      kept, and the mod's log. Without an answer, it stays.
# It never touches Claude Code's own logs, uv, Python, your PATH, or the skills you installed.
#
# HEADROOM_DELETE_DATA=yes deletes the data folder without asking; HEADROOM_DELETE_DATA=no keeps it.

set -eu

say() { printf '%s\n' "$*"; }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

HERE="$(cd "$(dirname "$0")" && pwd)"
[ -f "$HERE/files/uninstall-mod.sh" ] || { say "Nothing changed: the 'files' folder is missing. Run this from inside the unzipped package." >&2; exit 1; }

# The same folder `headroom` uses (it has no setting to move it). uv puts the command in its tool folder.
data="$HOME/.headroom"
uv_bin=""
if command -v uv >/dev/null 2>&1; then
  uv_bin="$(uv tool dir --bin 2>/dev/null || true)"
fi
hr=""
if command -v headroom >/dev/null 2>&1; then
  hr="$(command -v headroom)"
elif [ -n "$uv_bin" ] && [ -x "$uv_bin/headroom" ]; then
  hr="$uv_bin/headroom"
fi

# Ask first and answer ahead of time, so nothing is half-removed if someone walks away.
answer="$(lower "${HEADROOM_DELETE_DATA:-}")"
if [ -z "$answer" ] && [ -d "$data" ] && (: </dev/tty) 2>/dev/null; then
  say "Headroom's data folder, $data, holds the scores and history it kept from your Claude Code logs"
  say "(including the text of your prompts) and the mod's log. Nothing else uses it."
  printf 'Delete it too, after removing Headroom? [y/N] ' >/dev/tty
  read -r answer </dev/tty || answer="no"
  answer="$(lower "$answer")"
fi

if [ -n "$hr" ]; then
  "$hr" stop >/dev/null 2>&1 || true
fi

# The mod goes first: deleting its files while Claude Code still lists it would leave it "failed to load".
if [ -d "$data/claude-mod" ] || { [ -n "$hr" ] && "$hr" mod status 2>/dev/null | grep -q '^Installed\.'; }; then
  case "$answer" in y | yes) log=yes ;; *) log=no ;; esac
  HEADROOM_DELETE_LOG="$log" sh "$HERE/files/uninstall-mod.sh" || {
    say "Stopped: the mod could not be removed from Claude Code, so nothing else was changed." >&2
    exit 1
  }
else
  say "The mod was not added to Claude Code, so there is none to remove."
fi

if [ -n "$uv_bin" ] && uv tool list 2>/dev/null | grep -q '^headroom '; then
  uv tool uninstall headroom
  say "Removed the headroom command."
else
  say "The headroom command was not installed."
fi

case "$answer" in
  y | yes)
    # Only the exact folder, and only when it is where Headroom keeps its data.
    if [ -d "$data" ]; then
      rm -rf "$data"
      say "Deleted $data."
    fi
    ;;
  *)
    if [ -d "$data" ]; then
      say "Kept $data. Delete that folder by hand whenever you like."
    fi
    ;;
esac

say ""
say "Done. Left alone on purpose: the skills Headroom may have added to ~/.claude/skills (they are yours; delete"
say "any you don't want), and the line uv may have added to your shell start-up file, which is harmless."
