#!/bin/sh
# Installs Headroom (the app, with its dashboard, and the mod for Claude Code) from this folder,
# on macOS or Linux.
#
#   sh install.sh
#
# This is Headroom's own installer (files/install-core.sh), pointed at the copy of Headroom in
# this folder instead of the internet. It asks before it changes Claude Code or your shell
# start-up file. It never uses sudo and only writes inside your home folder.
# To remove it again: sh uninstall.sh
#
# The questions can be answered ahead of time: HEADROOM_MOD, HEADROOM_SKILLS and HEADROOM_PATH
# (yes or no), as described at the top of files/install-core.sh.

set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
fail() { printf 'Headroom not installed: %s\n' "$*" >&2; exit 1; }

wheel=""
for candidate in "$HERE"/files/headroom-*.whl; do
  [ -f "$candidate" ] && wheel="$candidate"
done
[ -n "$wheel" ] || fail "the 'files' folder is missing. Unzip the whole package and run this from inside it."
[ -f "$HERE/files/install-core.sh" ] || fail "files/install-core.sh is missing. Unzip the whole package and run this from inside it."

HEADROOM_SOURCE="$wheel" exec sh "$HERE/files/install-core.sh" "$@"
