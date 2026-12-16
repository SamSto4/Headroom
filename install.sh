#!/bin/sh
# Headroom installer for macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/SamSto4/Headroom/main/install.sh | sh
#
# What it does, in order:
#   1. Installs uv (Astral's Python tool) if this computer doesn't have it.
#   2. Installs Headroom with Python 3.13 (uv downloads that Python if needed).
#   3. Checks that the `headroom` command runs.
#   4. If Claude Code is on this computer, asks before adding Headroom's mod to it (if you added it
#      on an earlier run, it updates it without asking again).
#   5. Then shows Headroom's skills and asks before installing them (it never replaces one of yours).
#   6. If `headroom` isn't on your PATH yet, asks before adding it in your shell's start-up file.
# It never uses sudo and only writes inside your home folder.
#
# For testing, install from somewhere else:
#   HEADROOM_SOURCE=/path/to/Headroom sh install.sh
# HEADROOM_MOD=yes adds the mod without asking; HEADROOM_MOD=no skips it.
# HEADROOM_SKILLS=yes installs the skills without asking (with or without the mod); HEADROOM_SKILLS=no
# skips them. HEADROOM_PATH=yes edits the shell start-up file without asking; HEADROOM_PATH=no
# leaves it alone. All three are read in any case (yes, YES, No ...).

set -eu

SOURCE="${HEADROOM_SOURCE:-git+https://github.com/SamSto4/Headroom}"
PYTHON_VERSION="3.13"
# A fixed uv release, not whatever is newest on the day (privacy gap 4). Raise it on purpose.
UV_VERSION="0.13.12"
UV_INSTALLER="https://astral.sh/uv/$UV_VERSION/install.sh"

say() { printf '%s\n' "$*"; }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }
MOD_ANSWER="$(lower "${HEADROOM_MOD:-}")"
SKILLS_ANSWER="$(lower "${HEADROOM_SKILLS:-}")"
PATH_ANSWER="$(lower "${HEADROOM_PATH:-}")"
fail() { printf 'Headroom install stopped: %s\n' "$*" >&2; exit 1; }

# Makes `headroom` work in new terminals with `uv tool update-shell`, which edits your shell's
# start-up file (such as ~/.zshrc), so it asks first. With no terminal to ask on, it only says how.
offer_path() {
  case "$PATH_ANSWER" in
    yes) ;;
    no) return 1 ;;
    *)
      (: </dev/tty) 2>/dev/null || return 1
      say ""
      say "To make the headroom command work in new terminals, uv adds its folder to your PATH"
      say "in your shell's start-up file (such as ~/.zshrc)."
      printf 'Edit your shell start-up file now? [Y/n] ' >/dev/tty
      read -r answer </dev/tty || answer="no"
      case "$(lower "$answer")" in
        "" | y | yes | yeah | yep | sure | ok | okay) ;;
        *) return 1 ;;
      esac
      ;;
  esac
  uv tool update-shell >/dev/null 2>&1
}

# Adds Headroom's mod (the prompt coach) to Claude Code, after asking: it registers a
# plugin in your Claude Code settings, which are yours. With no terminal to ask on, it only says how.
# Succeeds only when the mod was added. Never stops the install.
offer_mod() {
  hr="$1"
  doing="Adding"

  case "$MOD_ANSWER" in
    no)
      say "Skipped the mod. To add it later: headroom mod install"
      return 1
      ;;
    yes) ;;
    *)
      # `curl | sh` reads this script from stdin, so ask on the terminal itself, when there is one.
      if "$hr" mod status 2>/dev/null | grep -q '^Installed\.'; then
        # Added on an earlier run (you said yes then): running the installer again upgrades it.
        doing="Updating"
      elif (: </dev/tty) 2>/dev/null; then
        say ""
        say "Headroom's mod is the part that runs inside Claude Code (the prompt coach)."
        say "Adding it registers a plugin in your Claude Code settings."
        printf 'Add the mod to Claude Code now? [Y/n] ' >/dev/tty
        # Ctrl-D (no answer at all) counts as no.
        read -r answer </dev/tty || answer="no"
        # Only Enter or a clear yes adds it: "No thanks" or "nah" must never register a plugin.
        case "$(lower "$answer")" in
          "" | y | yes | yeah | yep | sure | ok | okay) ;;
          *)
            say "Skipped. To add it later: headroom mod install"
            return 1
            ;;
        esac
      else
        say "To add Headroom's mod to Claude Code: headroom mod install"
        return 1
      fi
      ;;
  esac

  say "$doing Headroom's mod in Claude Code..."
  "$hr" mod install || {
    say "The mod was not added. Headroom itself is installed; try later with: headroom mod install"
    return 1
  }
}

# Offers Headroom's skills (caveman, handoff, grill-me): what its nudges suggest. They go in
# ~/.claude/skills, which is yours, so this shows what would change and asks first. `headroom skills`
# never replaces a skill of yours with the same name. Never stops the install.
offer_skills() {
  hr="$1"

  if [ "$SKILLS_ANSWER" = "no" ]; then
    return 0
  fi

  say ""
  say "Headroom's skills are what its nudges suggest:"
  preview="$("$hr" skills)" || { say "Could not check the skills. Try later with: headroom skills"; return 0; }
  say "$preview"

  # Nothing new to install (for example when the installer runs again to upgrade): nothing to ask.
  case "$preview" in
    *"will be installed"*) ;;
    *) return 0 ;;
  esac

  if [ "$SKILLS_ANSWER" = "yes" ]; then
    "$hr" skills install --yes || say "The skills were not installed. Try later with: headroom skills install"
    return 0
  fi

  # `curl | sh` reads this script from stdin, so ask on the terminal itself, when there is one.
  if (: </dev/tty) 2>/dev/null; then
    printf 'Install the new skills now? [y/N] ' >/dev/tty
    read -r answer </dev/tty || answer=""
    case "$(lower "$answer")" in
      y | yes) "$hr" skills install --yes || say "The skills were not installed. Try later with: headroom skills install" ;;
      *) say "Skipped. To install them later: headroom skills install" ;;
    esac
  else
    say "To install them: headroom skills install"
  fi
}

# Everything runs from main(), called on the last line, so a download that is
# cut off part-way runs nothing.
main() {
  os="$(uname -s)"

  case "$os" in
    Darwin) ;;
    Linux) say "Note: Headroom is tested on macOS and Windows. Linux should work but isn't supported." ;;
    *) fail "this installer is for macOS. On Windows, use install.ps1 (see the README)." ;;
  esac

  command -v curl >/dev/null 2>&1 || fail "curl is needed and was not found."

  if ! command -v uv >/dev/null 2>&1; then
    say "Installing uv (it manages Python for Headroom)..."
    # UV_NO_MODIFY_PATH: uv's installer would edit the shell start-up file itself; offer_path asks first.
    curl -LsSf "$UV_INSTALLER" | env UV_NO_MODIFY_PATH=1 sh || fail "uv could not be installed. See https://docs.astral.sh/uv/ and run this again."
    # uv's installer puts it here; add it for the rest of this run.
    PATH="${XDG_BIN_HOME:-$HOME/.local/bin}:$HOME/.cargo/bin:$PATH"
    export PATH
    command -v uv >/dev/null 2>&1 || fail "uv was installed but isn't on your PATH. Open a new terminal and run this again."
  fi

  say "Installing Headroom with Python $PYTHON_VERSION..."
  # --force makes running the installer again an upgrade.
  uv tool install --force --python "$PYTHON_VERSION" "$SOURCE" ||
    fail "Headroom could not be installed from $SOURCE."

  bin_dir="$(uv tool dir --bin)"

  [ -x "$bin_dir/headroom" ] || fail "the headroom command was not created in $bin_dir."

  version="$("$bin_dir/headroom" --version)" || fail "headroom was installed but did not run."

  say ""
  say "Installed: $version"

  # The mod is the part that runs inside Claude Code. Without Claude Code there is
  # nothing to add it to, so that is a note, not a failure. The skills are offered with the mod
  # (they only help with it), or installed anyway when HEADROOM_SKILLS=yes asks for them.
  if command -v claude >/dev/null 2>&1; then
    if offer_mod "$bin_dir/headroom" || [ "$SKILLS_ANSWER" = "yes" ]; then
      offer_skills "$bin_dir/headroom"
    elif [ "$SKILLS_ANSWER" != "no" ]; then
      say "Headroom's skills (what its nudges suggest) can be added later too: headroom skills install"
    fi
  else
    say "Claude Code was not found, so the mod was not added. After installing Claude Code, run: headroom mod install, then: headroom skills install"
  fi

  if command -v headroom >/dev/null 2>&1; then
    say "Run it with: headroom"
  else
    if offer_path; then
      say "Open a new terminal, then run: headroom"
    else
      # uv's full path: a uv installed just now isn't on PATH in a new terminal either.
      say "Your shell start-up file was left alone. To add headroom to your PATH later: $(command -v uv) tool update-shell"
    fi
    say "(Or run it now with: $bin_dir/headroom)"
  fi

  say "To remove it: headroom mod uninstall, then uv tool uninstall headroom"
}

main "$@"
