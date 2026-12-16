#!/bin/sh
# Installs Headroom's mod (the prompt coach) into Claude Code, on macOS or Linux.
#
#   sh install.sh
#
# What it does, after asking you first:
#   1. Copies the mod's files from this folder to ~/.headroom/claude-mod.
#   2. Asks Claude Code to register that folder and install the mod for your user.
# It never uses sudo, only writes inside your home folder, and sends nothing anywhere.
# To remove it again: sh uninstall.sh
#
# HEADROOM_MOD=yes installs without asking; HEADROOM_MOD=no stops without changing anything.
# HEADROOM_DATA moves Headroom's folder somewhere other than ~/.headroom.

set -eu

say() { printf '%s\n' "$*"; }
fail() { printf 'Headroom mod not installed: %s\n' "$*" >&2; exit 1; }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

HERE="$(cd "$(dirname "$0")" && pwd)"
[ -f "$HERE/marketplace/.claude-plugin/marketplace.json" ] || fail "the 'marketplace' folder is missing. Unzip the whole package and run this from inside it."

data="${HEADROOM_DATA:-}"
case "$data" in
  "") data="$HOME/.headroom" ;;
  "~") data="$HOME" ;;
  "~/"*) data="$HOME/${data#\~/}" ;;
esac
TARGET="${data%/}/claude-mod"

command -v claude >/dev/null 2>&1 || fail "the 'claude' command was not found. Install Claude Code's command-line tool (https://claude.com/claude-code; the desktop app alone does not add it), open a new terminal, then run this again."

answer="$(lower "${HEADROOM_MOD:-}")"
case "$answer" in
  yes) ;;
  no)
    say "Nothing changed."
    exit 0
    ;;
  *)
    if (: </dev/tty) 2>/dev/null; then
      say "Headroom's mod scores your prompts as you type and holds a weak one once, showing what to add."
      say "Installing copies its files to $TARGET and registers it in your Claude Code settings."
      printf 'Install it now? [Y/n] ' >/dev/tty
      # Ctrl-D (no answer at all) counts as no.
      read -r reply </dev/tty || reply="no"
      case "$(lower "$reply")" in
        "" | y | yes) ;;
        *)
          say "Nothing changed."
          exit 0
          ;;
      esac
    else
      say "No terminal to ask on, so nothing changed. To install without a question: HEADROOM_MOD=yes sh install.sh"
      exit 0
    fi
    ;;
esac

say "Copying the mod to $TARGET ..."
rm -rf "$TARGET"
mkdir -p "$TARGET"
cp -R "$HERE/marketplace/." "$TARGET/"

say "Registering it with Claude Code ..."
# Registering again is safe; an earlier registration may point somewhere else.
claude plugin marketplace remove headroom >/dev/null 2>&1 || true
if ! claude plugin marketplace add "$TARGET" >/dev/null || ! claude plugin install headroom@headroom --scope user >/dev/null; then
  # Leave nothing half-done behind.
  claude plugin marketplace remove headroom >/dev/null 2>&1 || true
  rm -rf "$TARGET"
  rmdir "${data%/}" 2>/dev/null || true
  fail "Claude Code refused it (see the message above). Nothing was left behind, including any earlier install of the mod (with the Headroom app, headroom mod install brings its copy back)."
fi

say ""
say "Done. Headroom's mod loads in every Claude Code session you start from now on."
say "It keeps a small log of its holds in ${data%/}/mod-log (no prompt text) and sends nothing anywhere."
say "To remove it: sh uninstall.sh"
