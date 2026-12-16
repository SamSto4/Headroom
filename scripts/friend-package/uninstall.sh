#!/bin/sh
# Removes Headroom's mod from Claude Code, on macOS or Linux.
#
#   sh uninstall.sh
#
# It uninstalls the mod, unregisters its folder, and deletes the mod's files
# (~/.headroom/claude-mod). Then it asks whether to delete the mod's hold log
# (~/.headroom/mod-log) too; without an answer, the log stays.
# Files of the Headroom app, if you have it, are never touched.
#
# HEADROOM_DELETE_LOG=yes deletes the log without asking; HEADROOM_DELETE_LOG=no keeps it.
# HEADROOM_DATA: the same folder you installed with, if you moved it.

set -eu

say() { printf '%s\n' "$*"; }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

data="${HEADROOM_DATA:-}"
case "$data" in
  "") data="$HOME/.headroom" ;;
  "~") data="$HOME" ;;
  "~/"*) data="$HOME/${data#\~/}" ;;
esac
data="${data%/}"

if ! command -v claude >/dev/null 2>&1; then
  # Deleting the files while Claude Code still lists the mod would leave it "failed to load".
  printf '%s\n' "Nothing changed: the 'claude' command was not found, so the mod cannot be removed from Claude Code first." \
    "Either install Claude Code's command-line tool and run this again, or in Claude Code type /plugin, uninstall headroom, then run this again." >&2
  exit 1
fi

claude plugin uninstall headroom@headroom >/dev/null 2>&1 || true
claude plugin marketplace remove headroom >/dev/null 2>&1 || true
# Claude Code keeps an uninstalled mod's copy in its cache, marked .orphaned_at, to clear later.
# Clear it now so nothing is left behind, but only when every copy there carries that mark.
cache="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/cache/headroom"
if [ -d "$cache" ]; then
  in_use="$(find "$cache" -mindepth 2 -maxdepth 2 -type d ! -exec test -e '{}/.orphaned_at' \; -print)"
  [ -n "$in_use" ] || rm -rf "$cache"
fi
say "Removed the mod from Claude Code."

rm -rf "$data/claude-mod"
say "Deleted the mod's files ($data/claude-mod)."

if [ -d "$data/mod-log" ]; then
  answer="$(lower "${HEADROOM_DELETE_LOG:-}")"
  if [ -z "$answer" ] && (: </dev/tty) 2>/dev/null; then
    printf 'Also delete the hold log in %s/mod-log? [y/N] ' "$data" >/dev/tty
    read -r answer </dev/tty || answer="no"
    answer="$(lower "$answer")"
  fi
  case "$answer" in
    y | yes)
      rm -rf "$data/mod-log"
      say "Deleted the hold log."
      ;;
    *) say "Kept the hold log in $data/mod-log. Delete that folder by hand whenever you like." ;;
  esac
fi

# Remove Headroom's folder only when nothing else is in it.
rmdir "$data" 2>/dev/null || true
say "Done."
