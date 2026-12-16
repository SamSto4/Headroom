#!/bin/sh
# Sandbox test: drives a REAL Claude Code session with this mod loaded, types
# prompts into it and checks what the mod does on screen, in Claude Code's own
# transcript and in the hold log. It covers what the unit tests cannot: how
# Claude Code itself treats a held prompt, whether typing raises the live score,
# what text really reaches Claude, real chat ids after /clear, real files, and a
# real restart and a real resumed chat. Each step is one function from
# mod/README.md.
#
#   sh mod/sandbox-test.sh        (from the repo root)
#
# Needs: tmux, `claude` signed in, and uv (for step 14b). Each prompt that is
# sent reaches Claude and is interrupted at once, except the few that need a
# finished reply, so a run uses a small amount of usage (about 28 short turns).
#
# A step that checks a prompt is sent "unscored" or "not held again" runs in a
# new chat, so a reply Claude started cannot make the prompt read as an answer to
# Claude's question (which is never held either) and pass for the wrong reason.
#
# What it touches, and how it is put back (also on Ctrl-C):
# - Claude runs with no tools and no MCP servers, so a test prompt can only get
#   a text reply. It works in a new empty temp folder and answers Claude Code's
#   "trust this folder?" question for that folder.
# - Other Claude Code plugins are switched off for its session only (--settings),
#   so their panes and status lines cannot change what is on screen. Nothing in
#   your Claude Code settings changes.
# - ~/.headroom/snapshot.json and ~/.headroom/nudges.json, if you have them, are
#   moved aside and put back at the end, so every chat before phase C runs with no
#   nudges. Phase C puts this checkout's skills/nudges.json there and a stand-in
#   /grill-me skill in the temp folder (never in your own skills), then removes both. Your hold logs in ~/.headroom/mod-log are never touched: the run only
#   reads the files its own chats create (a new file whose chat id is one of its
#   own Claude Code transcripts, so a chat you run meanwhile is left alone), then
#   moves them (and its own transcripts) to a results folder, so `headroom
#   holds`, `ingest` and `profile` never count the test. The results folder is
#   printed at the end.
#   SANDBOX_KEEP_TRANSCRIPTS=1 leaves the transcripts in ~/.claude/projects.
#
# SANDBOX_SESSION names the tmux session (default headroom-sandbox).
#
# SANDBOX_MOD_ONLY=1 runs the mod on its own, as someone who installs only the mod has it:
# no Headroom app on the PATH and an empty data folder of the run's own
# (HEADROOM_DATA), so no snapshot and no nudge catalog. Your ~/.headroom is not used at
# all. It skips 14b (`headroom holds`, the Python side) and phase C (nudges need the
# catalog Python writes), and checks instead that no nudge was logged and that the run
# left your own ~/.headroom alone.

set -eu

SESSION="${SANDBOX_SESSION:-headroom-sandbox}"
PASS=0
FAIL=0
FAILED=""

MOD_ONLY="${SANDBOX_MOD_ONLY:-0}"
command -v tmux >/dev/null 2>&1 || { echo "tmux is needed (brew install tmux)."; exit 1; }
command -v claude >/dev/null 2>&1 || { echo "claude was not found."; exit 1; }
[ -d mod/hooks ] || { echo "Run this from the repo root."; exit 1; }
# Another run (or anything else) already using this exact name is left alone.
if tmux has-session -t "=$SESSION" 2>/dev/null; then
  echo "A tmux session named $SESSION is already running (another sandbox run?). Wait for it to end: two runs share ~/.headroom."
  exit 1
fi

REPO="$(pwd -P)"
HR="$HOME/.headroom"
LOGS="$HR/mod-log"
SNAP="$HR/snapshot.json"
CATALOG="$HR/nudges.json"
# Another run's backup means your own snapshot or catalog may be in it: never start
# over it (two runs at once would swap each other's stand-ins for your files).
for b in "$HR"/.sandbox-backup-*; do
  [ -e "$b" ] && { echo "Another sandbox run is going, or one stopped before putting your files back: $b"; exit 1; }
done
# Each on its own line, so set -e stops the run if a temp folder cannot be made.
# Headroom's ingest leaves out chats run in a folder named headroom-sandbox-XXXXXX
# (store.is_sandbox_cwd), so keep this name if you change it.
WORK="$(mktemp -d "${TMPDIR:-/tmp}/headroom-sandbox-XXXXXX")"
WORK="$(cd "$WORK" && pwd -P)"
RESULTS="$(mktemp -d "${TMPDIR:-/tmp}/headroom-sandbox-results-XXXXXX")"
case "$WORK" in */headroom-sandbox-??????) ;; *) echo "Unexpected temp folder: $WORK"; exit 1 ;; esac
# Mod only: the run's own empty data folder, and a PATH with claude but no headroom.
REAL_HR="$HR"
if [ "$MOD_ONLY" = 1 ]; then
  HR="$RESULTS/data"
  LOGS="$HR/mod-log"
  SNAP="$HR/snapshot.json"
  CATALOG="$HR/nudges.json"
  # Your own snapshot and catalog as they are now (another chat of yours may still log holds
  # meanwhile, so the check at the end looks only for this run's own chats there).
  ls -l "$REAL_HR/snapshot.json" "$REAL_HR/nudges.json" 2>/dev/null >"$RESULTS/.real-files-before" || true
  mkdir "$RESULTS/bin"
  ln -s "$(command -v claude)" "$RESULTS/bin/claude"
  MODPATH="$RESULTS/bin"
  old_ifs="$IFS"; IFS=:
  for d in $PATH; do [ -n "$d" ] && [ ! -e "$d/headroom" ] && MODPATH="$MODPATH:$d"; done
  IFS="$old_ifs"
fi
BACKUP="$HR/.sandbox-backup-$$"
MARK="$RESULTS/.start"
: >"$MARK"

HAD_HR=0; [ -d "$HR" ] && HAD_HR=1
HAD_LOGS=0; [ -d "$LOGS" ] && HAD_LOGS=1
HAD_LOCK=0; [ -f uv.lock ] && HAD_LOCK=1
# The hold logs that exist before the run: never read, moved or changed.
ls "$LOGS" 2>/dev/null | sort >"$RESULTS/.logs-before" || true

cleanup() {
  set +e
  tmux kill-session -t "=$SESSION" 2>/dev/null
  # This run's own hold logs: the files that were not there before it.
  if [ -d "$LOGS" ]; then
    mkdir -p "$RESULTS/mod-log"
    for f in $(run_logs); do mv "$LOGS/$f" "$RESULTS/mod-log/"; done
  fi
  # The synthetic snapshot goes; yours comes back.
  [ -f "$RESULTS/.wrote-snapshot" ] && [ -f "$SNAP" ] && mv "$SNAP" "$RESULTS/snapshot.synthetic.json"
  if [ -f "$BACKUP/snapshot.json" ]; then mv "$BACKUP/snapshot.json" "$SNAP"; fi
  # The same for the nudge catalog: phase C's copy goes, yours comes back.
  [ -f "$RESULTS/.wrote-catalog" ] && [ -f "$CATALOG" ] && mv "$CATALOG" "$RESULTS/nudges.phase-c.json"
  if [ -f "$BACKUP/nudges.json" ]; then mv "$BACKUP/nudges.json" "$CATALOG"; fi
  # The tour's "seen" file, if this run made it.
  [ -f "$RESULTS/.wrote-tour-seen" ] && rm -f "$HR/tour-seen"
  # Your level (profile.json, the tour's question) comes back.
  if [ -f "$BACKUP/profile.json" ]; then mv "$BACKUP/profile.json" "$HR/profile.json"; fi
  rmdir "$BACKUP" 2>/dev/null
  if [ "$HAD_LOGS" -eq 0 ]; then rmdir "$LOGS" 2>/dev/null; fi
  if [ "$HAD_HR" -eq 0 ]; then rmdir "$HR" 2>/dev/null; fi
  # This run's Claude Code transcripts (its own temp folder's project).
  t="$(transcripts)"
  if [ -n "$t" ] && [ "${SANDBOX_KEEP_TRANSCRIPTS:-0}" != "1" ]; then mv "$t" "$RESULTS/transcripts"; fi
  [ "$HAD_LOCK" -eq 0 ] && rm -f "$REPO/uv.lock"
  case "$WORK" in */headroom-sandbox-??????) rm -rf "$WORK" ;; esac
  echo "Results (this run's hold logs and transcripts): $RESULTS"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# ---------- helpers ----------

NBSP="$(printf '\302\240')"
# The visible screen, wrapped lines joined, trailing spaces and no-break spaces gone.
screen() { tmux capture-pane -t "=$SESSION:" -p -J | sed -e "s/$NBSP/ /g" -e 's/ *$//'; }
# The screen as one line, so text Claude Code wrapped can be matched whole.
flat() { screen | tr '\n' ' ' | tr -s ' '; }
has() { screen | grep -qF -- "$1"; }
has_flat() { flat | grep -qF -- "$1"; }
# Drop notes Claude Code drew (at the line start: a dialog that closes can leave
# a stray copy of the text mid-line, which is not counted).
# Claude Code marks a message line with a symbol: ⏺ up to 2.1.335, ∷ for hook notes
# from 2.1.337. Any of these counts, so an update mid-run is not a failure.
MARKS='⏺|∷|●'
holds() { screen | grep -cE "^($MARKS) Prompt dropped by a hook" || true; }
# The prompt box: the lines between the last two full-width rules.
box() {
  screen | awk '/^────────────────────/ { n++; r[n] = NR } { l[NR] = $0 }
    END { for (i = r[n-1] + 1; i < r[n]; i++) print l[i] }'
}
# The box holds exactly this text, once. Spaces are left out of the compare, so a
# long prompt that Claude Code wraps over two lines still matches.
box_is() { [ "$(box | sed 's/^❯ //' | tr -d ' \n')" = "$(printf '%s' "$1" | tr -d ' \n')" ]; }
panel_open() { has 'Headroom prompt held' || has 'Headroom reply held'; }
held_status() { has 'headroom: held · Enter again to send'; }
# A status line ending exactly with the live score given.
# The live score is a strip above the prompt box: "Headroom <score>", then
# spaces, then the "more ▸" button at the end of the line. From Claude Code 2.1.337
# the strip ends with Claude Code's own "[-]" fold button after it.
live_is() { screen | awk -v s="Headroom $1" 'i = index($0, s) { rest = substr($0, i + length(s)); if (rest ~ /^ +more ▸( +\[-\])? *$/) f = 1 } END { exit !f }'; }
nolive() { ! screen | grep -qE 'Headroom [0-9]+(\.[0-9])?/10'; }
busy() { has 'esc to interrupt'; }
# Claude's reply (a marked line, see MARKS, that is not a drop note) below the user line "❯ <text>".
replied_after() {
  screen | awk -v u="❯ $1" -v m="^($MARKS) " '$0 == u { seen = 1; next } seen && $0 ~ m && !/Prompt dropped/ { f = 1 } END { exit !f }'
}
# Waits up to $2 seconds for the text $1 on screen (polled every half second).
wait_for() {
  i=0
  while [ "$i" -lt $(( ${2:-5} * 2 )) ]; do has_flat "$1" && return 0; sleep 0.5; i=$((i + 1)); done
  return 1
}
wait_idle() { # wait_idle <max seconds>
  i=0
  while [ "$i" -lt "$1" ]; do busy || return 0; sleep 1; i=$((i + 1)); done
  return 1
}
# The text inside boxes drawn on the right (the toast), joined into one line.
# Claude Code's toast is about 40 columns wide and shows at most 3 lines, ending
# in "…", so only the start of a long tip can be checked.
toast() { screen | sed -n 's/.*│ \(.*[^ ]\) *│$/\1/p' | tr '\n' ' ' | tr -s ' '; }
wait_toast() { # wait_toast <text>: polls for about 4 s, since a toast goes away in about 4
  i=0
  while [ "$i" -lt 8 ]; do toast | grep -qF -- "$1" && return 0; sleep 0.5; i=$((i + 1)); done
  return 1
}
# Targets are exact ("=name"): a bare -t name also matches any session whose name
# starts with it, so the run could type into, or kill, another tmux session.
key() { tmux send-keys -t "=$SESSION:" "$@" || { echo "The tmux session $SESSION is gone."; exit 1; }; }
type_enter() { key -l "$1"; sleep 1; key Enter; sleep "${2:-3}"; }
# Empties the prompt box. Claude Code puts an interrupted prompt back in the box,
# and C-u only clears one screen line of a long one, so the rest would be sent
# with the next text; Esc Esc clears the whole box. In bash mode the box starts
# with "!" instead of "❯", and only Backspace in an empty box leaves bash mode
# (else the next /clear would be typed into the shell).
clear_box() {
  i=0
  while [ "$i" -lt 4 ]; do
    b="$(box)"
    case "$b" in
      '!'*) key C-u; sleep 0.5; key BSpace ;;
      *)
        b="$(printf '%s' "$b" | sed 's/^❯ *//')"
        case "$b" in '' | 'Try "'*) return 0 ;; esac
        if [ "$i" -eq 0 ]; then key C-u; else key Escape Escape; fi
        ;;
    esac
    sleep 1; i=$((i + 1))
  done
  echo "      could not empty the prompt box: $(box)"
}
stop_claude() { key Escape; sleep 2; clear_box; }
# /clear typed while Claude is still stopping can be lost, leaving the last chat
# (and its hold notes) on screen; so wait for quiet, and check the chat is empty.
new_chat() {
  stop_claude; wait_idle 15 || true
  # Its own counter: sh has no locals, and the helpers called here reset i.
  tries=0
  while [ "$tries" -lt 3 ]; do
    type_enter "/clear" 3
    screen | grep -qE "^($MARKS) " || return 0
    stop_claude; wait_idle 15 || true; tries=$((tries + 1))
  done
  echo "      /clear did not empty the chat"
}
# This run's Claude Code project folder (named after the temp folder).
transcripts() { find "$HOME/.claude/projects" -maxdepth 1 -type d -name "*$(basename "$WORK")" 2>/dev/null | head -1; }
# How many of this run's transcripts hold a user message with exactly this text.
sent_count() {
  t="$(transcripts)"
  [ -n "$t" ] || { echo 0; return; }
  cat "$t"/*.jsonl 2>/dev/null | grep -cF -- "\"role\":\"user\",\"content\":\"$1\"" || true
}
# This run's hold logs: the files that were not there before it and are named
# after one of this run's own chats (a log file and a transcript share the chat
# id), so a chat you happen to run meanwhile is never read or moved.
run_logs() {
  t="$(transcripts)"
  [ -n "$t" ] || return 0
  ls "$LOGS" 2>/dev/null | sort | comm -13 "$RESULTS/.logs-before" - |
    while read -r f; do [ -f "$t/$f" ] && echo "$f"; done
  return 0
}

check() { # check <id> "<function: what>" <ok 0|1>
  if [ "$3" -eq 1 ]; then PASS=$((PASS + 1)); echo "PASS  $1  $2"
  else
    FAIL=$((FAIL + 1)); FAILED="$FAILED $1"; echo "FAIL  $1  $2"
    # The whole screen, for the report (a toast is gone by the time anyone looks).
    screen >"$RESULTS/fail-$FAIL-$1.txt" 2>/dev/null || true
  fi
  return 0
}

expect_held() { # expect_held <id> "<function>" "<prompt>"
  before="$(holds)"; type_enter "$3"
  o=0; [ "$(holds)" -gt "$before" ] && box_is "$3" && panel_open && held_status && o=1
  check "$1" "$2: held, panel and held status shown, text in the box once" "$o"
}

expect_sent() { # expect_sent <id> "<function>" "<prompt>" (empty: Enter on the held text)
  text="$3"; [ -z "$text" ] && text="$(box | sed 's/^❯ //')"
  before="$(holds)"; type_enter "$3"
  o=0; [ "$(holds)" -le "$before" ] && ! box_is "$text" && ! panel_open && ! held_status && o=1
  check "$1" "$2: sent (no new hold, no panel, box emptied)" "$o"
}

# Types a prompt and checks the live score the draft gets (proof of how the mod
# reads it), then presses Enter.
typed_live() { # typed_live <id> "<function>" "<prompt>" "<live score>"
  key -l "$3"
  o=0; wait_for "Headroom ${4%% ·*}" 5 && live_is "$4" && o=1
  check "$1" "$2: while typing, live score '$4'" "$o"
}
live_then_held() { # live_then_held <id> "<function>" "<prompt>" "<live score>"
  typed_live "$@"
  before="$(holds)"; key Enter; sleep 3
  o=0; [ "$(holds)" -gt "$before" ] && box_is "$3" && panel_open && held_status && o=1
  check "$1" "$2: held, panel and held status shown, text in the box once" "$o"
}
# The draft would be held on its own (its live score says so), so a send here
# can only come from the rule under test.
live_then_sent() { # live_then_sent <id> "<function>" "<prompt>" "<live score>"
  typed_live "$@"
  before="$(holds)"; key Enter; sleep 3
  o=0; [ "$(holds)" -le "$before" ] && ! box_is "$3" && ! panel_open && ! held_status && o=1
  check "$1" "$2: sent (no new hold, no panel, box emptied)" "$o"
}
nolive_then_sent() { # nolive_then_sent <id> "<function>" "<prompt>"
  key -l "$3"; sleep 2
  o=0; nolive && o=1
  check "$1" "$2: no live score while typing" "$o"
  before="$(holds)"; key Enter; sleep 3
  o=0; [ "$(holds)" -le "$before" ] && ! box_is "$3" && ! panel_open && ! held_status && o=1
  check "$1" "$2: sent (no new hold, no panel, box emptied)" "$o"
}
panel_score() { screen | grep -F "Headroom $1 held" | grep -qF -- "$2"; }
# The hold-log files a step added: this run's files now, less the list in file $1.
new_logs() { run_logs | comm -13 "$1" -; }

launch() { # launch [extra claude arguments, e.g. --resume <chat id>]
  tmux kill-session -t "=$SESSION" 2>/dev/null || true
  # Other plugins off for this session only; an installed Headroom too, so only
  # this checkout's mod is loaded. No tools, no MCP servers, no Chrome: Claude can only
  # write text, so a test prompt ("merge pr", "go ahead and fix it") can never
  # act on anything. Bash mode ("!") is Claude Code's own and still runs.
  off="$(claude plugin list 2>/dev/null | awk '/❯ /{ n = $2 } /Status: .*enabled/{ print n }' |
    awk 'BEGIN { ORS = "" } { printf "%s\"%s\":false", (NR > 1 ? "," : ""), $0 }')"
  settings="{\"enabledPlugins\":{$off}}"
  if [ "$MOD_ONLY" = 1 ]; then envs="env HEADROOM_DATA='$HR' PATH='$MODPATH'"; else envs="env -u HEADROOM_DATA"; fi
  tmux new-session -d -s "$SESSION" -x 160 -y 60 -c "$WORK" \
    "$envs claude --plugin-dir '$REPO/mod' --settings '$settings' --tools '' --strict-mcp-config --no-chrome ${1:-}"
  i=0
  while [ "$i" -lt 30 ]; do
    if has 'Yes, I trust'; then key Down; sleep 1; key Enter; sleep 3; fi
    screen | grep -q '^❯' && { sleep 2; return 0; }
    sleep 1; i=$((i + 1))
  done
  echo "Claude Code did not reach its prompt box:"; screen | tail -15; exit 1
}

# ---------- 0. setup ----------

if [ -f "$SNAP" ]; then mkdir -p "$BACKUP"; mv "$SNAP" "$BACKUP/snapshot.json"; fi
if [ -f "$CATALOG" ]; then mkdir -p "$BACKUP"; mv "$CATALOG" "$BACKUP/nudges.json"; fi
# The first-run tour would show over the live score in this run's first chat, so
# the run counts as having seen it. A "seen" file the run made is removed at the end: your
# own first tour still shows.
if [ ! -e "$HR/tour-seen" ]; then mkdir -p "$HR"; echo seen >"$HR/tour-seen"; : >"$RESULTS/.wrote-tour-seen"; fi
# Your level from the tour's question (profile.json) would weight every number below, so
# it is set aside for the run (no level: the numbers as written) and put back at the end.
if [ -f "$HR/profile.json" ]; then mkdir -p "$BACKUP"; mv "$HR/profile.json" "$BACKUP/profile.json"; fi
launch
check 0 "mod loads from the checkout: Claude Code reached its prompt box" 1
if [ "$MOD_ONLY" = 1 ]; then
  o=0; ! PATH="$MODPATH" command -v headroom >/dev/null 2>&1 && PATH="$MODPATH" command -v claude >/dev/null 2>&1 && [ ! -e "$HR" ] && o=1
  check 0m "mod only: no headroom command on Claude Code's PATH, and an empty data folder ($HR)" "$o"
fi

# ---------- Chat A: live score, hold, panel, Enter again ----------

key -l 'lets make a web page'
o=0; wait_for 'Headroom 0/10' 5 && live_is '0/10 · add: goal, where' && o=1
check 1a "live score while typing: '0/10 · add: goal, where'" "$o"

before="$(holds)"; key Enter; sleep 3
o=0; [ "$(holds)" -gt "$before" ] && box_is 'lets make a web page' && has_flat 'Headroom held this prompt. Press Enter again to send it as it is. (checked in' && o=1
check 1b "hold at Enter: one new drop, hold note, text back in the box once" "$o"

ms="$(flat | grep -o 'checked in [0-9]* ms' | tail -1 | grep -o '[0-9][0-9]*' || true)"
o=0; [ -n "$ms" ] && [ "$ms" -lt 300 ] && o=1
check 1c "Enter check under 300 ms (checked in ${ms:-?} ms)" "$o"

o=1
# The panel is folded until "more": two rows, the score and what to add. The
# opened view (7 rows, bars, the words found) is drawn in mod/components/closed.test.tsx.
for s in '0/10' 'Add: goal and where. How will you check it worked?' 'more ▸'; do
  has "$s" || { o=0; echo "      missing on screen: $s"; }
done
for s in 'what exactly should be made or changed?' 'Finished product' 'WHAT TO ADD'; do
  if has "$s"; then o=0; echo "      on screen before more: $s"; fi
done
screen | grep -F 'Headroom prompt held' | grep -qF '0/10' || o=0
held_status || o=0
nolive || o=0
check 1d "held panel folded (score, Add line, question, more; no rows yet) and held status line, live score gone" "$o"

before="$(holds)"; type_enter '' 3
o=0; [ "$(holds)" -le "$before" ] && ! panel_open && ! held_status && ! box_is 'lets make a web page' && o=1
check 1e "Enter again sends the held prompt; panel and status close" "$o"
sleep 1
o=0; [ "$(sent_count 'lets make a web page')" -ge 1 ] && o=1
check 1e "Enter again: the transcript holds 'lets make a web page' unchanged" "$o"

# ---------- Chat B: once ever, approvals, quick question ----------

new_chat
o=0; ! panel_open && ! held_status && o=1
check 2a "new chat starts with no panel or held status" "$o"
# The live score shows the draft is still a weak build request (it ignores the
# held list), so the send can only come from the one-hold-per-prompt list.
live_then_sent 2a "same prompt after /clear is not held again (one hold per prompt, all chats)" \
  'lets make a web page' '0/10 · add: goal, where'
new_chat
live_then_sent 2b "once ever ignores case and outer spaces (another new chat)" \
  'LETS MAKE A WEB PAGE  ' '0/10 · add: goal, where'
# Approvals: "yes", "approve" and "continue" are bypassed; "merge pr" is scored as
# a small task and never held (the rubric calls it a bypass; on screen they look the same).
# Each in a new chat: after a reply Claude started that ends in "?", any word would
# be an answer to Claude, sent for the wrong reason (a regression would be hidden).
for w in yes approve continue 'merge pr'; do
  new_chat
  key -l "$w"; sleep 2
  o=0; nolive && o=1
  check 2c "'$w': no live score while typing" "$o"
  before="$(holds)"; key Enter; sleep 3
  o=0; [ "$(holds)" -le "$before" ] && ! panel_open && ! box_is "$w" && o=1
  check 2c "'$w': sent, never held" "$o"
done
# A question with a build verb: without the quick-question rule it would be a
# complex task (held, with a live score), so this step fails if that rule breaks.
new_chat
nolive_then_sent 2d "quick question with a build verb ('how do I make a web page?') is not scored" 'how do I make a web page?'

# ---------- Chat C: 'fix it' held; panel cleared at chat end ----------

new_chat
run_logs >"$RESULTS/.logs-1"
expect_held 3a "'fix it' in a new chat" 'fix it'
# Chat C is resumed after the restart in phase B; its id names its log file.
CHAT_C="$(new_logs "$RESULTS/.logs-1" | head -1 | sed 's/\.jsonl$//')"
o=0; screen | grep -F 'Headroom prompt held' | grep -qF '0/10' &&
  has 'Add: goal and where.' && o=1
check 3a "'fix it' panel: 0/10, Add: goal and where" "$o"
new_chat
o=0; ! panel_open && ! held_status && o=1
# Typing /clear is itself a slash command, which closes the panel too, so tmux
# cannot show the chat-end path (session.end) apart from the slash-command path.
check 3a "/clear leaves no panel or held status in the next chat" "$o"

# ---------- Chat D: !!, bash mode, small task, 'make sure' ----------

before="$(holds)"; type_enter 'make a web page !!' 3
o=0; [ "$(holds)" -le "$before" ] && ! panel_open && o=1
check 4a "trailing !! skips the hold" "$o"
stop_claude; sleep 1
o=0; [ "$(sent_count 'make a web page')" -ge 1 ] && ! cat "$(transcripts)"/*.jsonl 2>/dev/null | grep -qF 'make a web page !!' && o=1
check 4a "Claude got 'make a web page' without the !! (transcript)" "$o"

# Each of 4b, 4c, 4d (and 4e) in a new chat: after a reply Claude started, a
# reply ending in "?" would make any prompt an answer, sent for the wrong reason.
new_chat
# Without the "!", 'echo make a web page' is a weak build request (live 1.4/10, held
# at Enter), so both checks fail if Claude Code passes bash mode to the mod.
key -l '!echo make a web page'; sleep 2
o=0; box | grep -q '^!' && nolive && o=1
check 4b "bash mode ('!'): no live score while typing" "$o"
before="$(holds)"; key Enter; sleep 3
o=0; [ "$(holds)" -le "$before" ] && ! panel_open && screen | grep -qE '⎿ +make a web page$' && o=1
check 4b "bash mode ('!') never reaches the Enter check: echo ran, no hold" "$o"
stop_claude

new_chat
nolive_then_sent 4c "small clear task (one file, no build verb)" 'rename getUser to fetchUser in src/api/user.ts'
stop_claude

# ---------- Chat N: the 2+ files trigger (4c's control) ----------

# The same rename naming two files is a complex task by the file count alone
# (25+ words, a build verb, or 2+ files): held at 2 of 7 points.
new_chat
live_then_held 4e "two files make a complex task (2+ files trigger, no build verb)" \
  'rename getUser to fetchUser in src/api/user.ts and src/api/admin.ts' '2.5/10 · add: finished product, context'
o=0; panel_score prompt '2.5/10' &&
  has 'Add: finished product and context.' && o=1
check 4e "two-file rename panel: 2.5/10, Add: finished product and context" "$o"

new_chat
nolive_then_sent 4d "'make sure' is not a build ('make' alone would be held)" 'make sure the tests pass'

# ---------- Chat E: vague verbs ----------

new_chat
live_then_held 5 "vague verbs with no clear object ('work on', 'improve'; 17 words)" \
  'I want to work on the project today and improve how things look and feel for users' '0/10 · add: goal, where'
o=0; panel_score prompt '0/10' && o=1
check 5 "vague-verb request panel: 0/10" "$o"
# Bash mode closes an open panel (as a slash command does, step 8). The held text is
# emptied first (an empty box keeps the panel), then a bash command is typed that,
# without its "!", would be a weak build request: the panel would stay and re-score.
key C-u; sleep 1
o=0; panel_open && held_status && o=1
check 5c "an emptied box keeps the panel (precondition for the bash-mode check)" "$o"
key -l '!echo make a web page'; sleep 2
o=0; box | grep -q '^!' && ! panel_open && ! held_status && nolive && o=1
check 5c "typing a bash command ('!') closes the panel and the held status, with no live score" "$o"
clear_box

# ---------- Chat O: the 25+ words trigger ----------

# 27 words, no build or vague verb and no file: complex by its length alone (its
# first 24 words are not a task at all). Held at 1 of 7 points (Constraints: "keep").
P25='please look into the checkout flow on our shop because it has felt slow for a while now and lots of customers keep telling us about it'
new_chat
# 1.3 since the labelled examples: the symptom ("slow") is a further Context detail.
live_then_held 5b "25+ words make a complex task (length trigger, no build verb, no file)" "$P25" '1.3/10 · add: goal, where'
o=0; panel_score prompt '1.3/10' &&
  has 'Add: goal and where.' && o=1
check 5b "long request panel: 1.3/10, Add: goal and where" "$o"

# ---------- Chat F: re-score while editing, close at 3 points, sent_edited + tip ----------

new_chat
expect_held 6a "weak landing-page request" 'Build a landing page for the cafe'
key C-e; key -l ' in site/index.html'; sleep 2
o=1
box_is 'Build a landing page for the cafe in site/index.html' || { o=0; echo "      box: $(box)"; }
panel_score prompt '2.4/10' || o=0
# The Where row names the path. site/index.html does not exist in the temp folder:
# docs/rubric.md wants the evidence to say "not found" (the score stays),
# but the mod has no file-exists check yet (only the Python engine has one), so its
# row says found "site/index.html". That is an open gap in the mod, not checked here.
# Folded, the panel has no Where row to read, and this script has no sure way to
# press "more" (a click, or the band's focus chord, whose ring starts on the title that
# opens the app): that the path was found shows in the Add line below, which no longer names
# "where". The opened rows are drawn in mod/components/closed.test.tsx.
has 'Add: finished product and context.' || o=0
held_status || o=0
check 6a "panel re-scores while editing: 2.4/10, Add no longer names where (site/index.html found), held status stays" "$o"

key -l ', one page with opening hours and a menu; done when it opens in Safari'; sleep 2
# 3.7 since the labelled examples: "one page" is a count of parts, a further Finished product bar.
o=0; ! panel_open && ! held_status && live_is '3.7/10 · add: context, constraints' && o=1
check 6b "panel closes at 3 points; live score '3.7/10 · add: context, constraints' takes over" "$o"

before="$(holds)"; key Enter
o=0; wait_toast '3.7/10. Tip: add context (what happens now, and who is it for) and constraints' && o=1
[ "$(holds)" -le "$before" ] || o=0
check 6c "edited prompt sent with the one-line tip toast" "$o"
sleep 1; stop_claude

# 6d: a chat that has already sent a task keeps its topic in memory; the held panel once
# froze there while editing. The new hold is left unanswered.
expect_held 6d "weak request after a sent task in the same chat" 'Build a gallery for the cafe'
o=1; panel_score prompt '1.2/10' || o=0
key C-e; key -l ' in site/gallery.html'; sleep 2
panel_score prompt '2.4/10' || { o=0; echo "      panel: $(screen | grep -F 'Headroom prompt held' | head -1)"; }
held_status || o=0
check 6d "edit a held prompt and the score moves: 1.2/10 to 2.4/10 in a chat that sent a task" "$o"
clear_box

# ---------- Chat G: tip at 3-4 points; silent at 5+ ----------

new_chat
P7A='Add a dark mode toggle to the settings page so users can switch themes, keep the current colours'
key -l "$P7A"; sleep 2
# 3.7 since the labelled examples: "the current colours" names what to keep, a further Constraints bar.
o=0; live_is '3.7/10 · add: finished product, context' && o=1
check 7a "3-4 points: live score '3.7/10 · add: finished product, context'" "$o"
before="$(holds)"; key Enter
o=0; wait_toast '3.7/10. Tip: add finished product (say what "done" looks like) and context' && o=1
[ "$(holds)" -le "$before" ] && ! panel_open || o=0
check 7a "3-4 points: sent with the one-line tip, no hold" "$o"
sleep 1

# A new chat, so a reply Claude started cannot make the next prompt read as an answer.
new_chat
P7B="Add a dark mode toggle to src/settings/page.tsx using the existing theme hook, for example like the toggle in src/header.tsx; first show me a short plan; done when the toggle switches themes and the setting survives a reload; don't add new packages"
key -l "$P7B"; sleep 2
# Rules version 3 counts 'first show me a short plan' as the Plan point: 6 of 7.
o=0; live_is '7.5/10 · add: context' && o=1
check 7b "5+ points: live score '7.5/10 · add: context' (the plan asked for counts)" "$o"
before="$(holds)"; key Enter; sleep 1
o=1; i=0
while [ "$i" -lt 6 ]; do has '7.5/10. Tip' && o=0; sleep 0.5; i=$((i + 1)); done
[ "$(holds)" -le "$before" ] && ! panel_open || o=0
check 7b "5+ points: sent silently (no hold, no tip)" "$o"

# ---------- Chat H: a slash command closes the held panel ----------

new_chat
expect_held 8 "'build me an app'" 'build me an app'
key C-u; sleep 1
o=0; panel_open && o=1
check 8 "an emptied box keeps the panel" "$o"
key -l '/help'; sleep 2
o=0; ! panel_open && ! held_status && nolive && o=1
check 8 "typing a slash command closes the panel and the held status, with no live score" "$o"
before="$(holds)"; key Enter; sleep 2
key Escape; sleep 1    # closes the help dialog
o=0; [ "$(holds)" -le "$before" ] && ! panel_open && ! held_status && ! box_is '/help' && o=1
check 8 "the slash command runs (help opened and closed), no hold" "$o"
clear_box

# ---------- Chat I: vague rejection, once per chat ----------

setup_reply() { # setup_reply <id> "<text Claude should reply with>"
  type_enter "Reply with exactly this text and use no tools: $2" 2
  wait_idle 40 || true
  o=0; screen | grep -E "$MARKS" | grep -qF -- "$2" && [ "$(holds)" -eq 0 ] && ! panel_open && o=1
  check "$1" "setup: Claude replied '$2' (the setup prompt was not held)" "$o"
}

new_chat
setup_reply 9 'Done. All 42 tests pass.'
expect_held 10a "vague rejection after Claude's reply" 'no, not like that'
o=1
has_flat 'Headroom held this reply: what should change? Say what is wrong or what you want instead.' || o=0
has 'Add: what is wrong, or what you want instead. What should change?' || o=0
screen | grep -F 'Headroom reply held' | grep -qE '[0-9]/10' && o=0
check 10a "rejection note and 'Headroom reply held' panel with no score" "$o"
before="$(holds)"; type_enter '' 2
o=0; wait_idle 60 && [ "$(holds)" -le "$before" ] && ! panel_open && [ "$(sent_count 'no, not like that')" -ge 1 ] &&
  replied_after 'no, not like that' && o=1
check 10b "Enter again sends the rejection and Claude finishes a new reply to it" "$o"
expect_sent 11 "second vague rejection in the same chat is sent (held once per chat)" 'try again'
stop_claude

# ---------- Chats J and K: held again in a new chat; 'try again' is itself held ----------

new_chat
setup_reply 12a 'Done. All 42 tests pass.'
expect_held 12a "same vague rejection is held again in a new chat" 'no, not like that'
o=0; has 'Headroom reply held' && o=1
check 12a "new chat: 'Headroom reply held' panel" "$o"
expect_sent 12a "Enter again" ''
stop_claude

new_chat
setup_reply 12b 'Done. All 42 tests pass.'
expect_held 12b "control: 'try again' after Claude's reply is a held rejection" 'try again'
expect_sent 12b "Enter again" ''
stop_claude

# ---------- Chat L: an answer to Claude's question goes through ----------

new_chat
setup_reply 13 'I found a typo. Shall I correct it?'
# On its own 'go ahead and fix it' is a build request (held, live 0/10); after
# Claude's question it is an answer: no live score while typing, and sent.
nolive_then_sent 13 "answer to Claude's question is not scored" 'go ahead and fix it'
stop_claude

# ---------- 14. the hold log this session wrote ----------

sleep 2
files="$(run_logs)"
n="$(printf '%s\n' "$files" | grep -c . || true)"
o=0; [ -d "$LOGS" ] && [ "$n" -eq 12 ] && o=1
[ "$HAD_LOGS" -eq 0 ] && echo "      (mod-log did not exist before the run: the mod created it)"
check 14a "hold log: one file per chat with an event (12: A C D N E O F G H I J K), folder made by the mod (found $n)" "$o"

count() { # count <pattern>: matching lines in this run's files
  [ -n "$files" ] || { echo 0; return; }
  (cd "$LOGS" && cat $files) | grep -cF -- "$1" || true
}
o=1; [ "$n" -gt 0 ] || o=0
for want in 'hold:11' 'sent_same:4' 'sent_edited:1' 'tip:2' 'skip:1' 'dismiss:0'; do
  e="${want%%:*}"; c="$(count "\"event\":\"$e\"")"
  [ "$c" -eq "${want#*:}" ] || { o=0; echo "      $e: $c, expected ${want#*:}"; }
done
[ "$(count '"kind":"rejection"')" -eq 3 ] || o=0
[ "$(count '"via":"enter"')" -eq 4 ] || o=0
check 14a "hold log events: hold 11 (3 rejections), sent_same 4 via enter, sent_edited 1, tip 2, skip 1, dismiss 0" "$o"
o=0
[ "$n" -gt 0 ] && (cd "$LOGS" && cat $files) | grep -F '"event":"sent_edited"' | grep -F '"verdict":"nudge"' | grep -F '"score10":3.7' | grep -qF '"met":3' &&
  (cd "$LOGS" && cat $files) | grep -F '"event":"hold"' | grep -F '"score10":1.2' | grep -qF '"missing":["where","done","context"]' && o=1
check 14a "hold log: sent_edited is nudge 3.7 (3 met); a 1.2 hold lists missing where, done, context" "$o"
# grep exits 1 only when it read every file and found none of the words.
r=0; (cd "$LOGS" && grep -qilE 'web page|cafe|landing|gallery|dark mode|not like that|try again|fix it|build me|tests pass|typo|getuser|admin\.ts|checkout|customers|improve' $files) 2>/dev/null || r=$?
o=0; [ "$n" -gt 0 ] && [ "$r" -eq 1 ] && o=1
check 14a "privacy: no prompt words in the hold log" "$o"

if [ "$MOD_ONLY" = 1 ]; then
  o=0; [ "$(count '"event":"nudge"')" -eq 0 ] && o=1
  check 14m "mod only: no nudge logged with no catalog, and the hold log is in HEADROOM_DATA ($LOGS)" "$o"
else
# 14b: `headroom holds` reads the files the real session wrote (only this run's,
# copied to a folder of their own, so your own holds are not counted).
mkdir -p "$RESULTS/home/.headroom/mod-log"
for f in $files; do cp "$LOGS/$f" "$RESULTS/home/.headroom/mod-log/"; done
out="$(uv run --quiet --python 3.13 env -u HEADROOM_DATA HOME="$RESULTS/home" headroom holds --json 2>/dev/null || true)"
o=1
for want in '"holds": 11' '"sent_unchanged": 4' '"edited": 1' '"improved": 1' '"no_longer_weak": 1' '"average_gain": 2.5' \
  '"skipped_with_marker": 1' '"tips": 2' '"dismissed": 0' '"unanswered": 6' '"chats": 12'; do
  printf '%s\n' "$out" | grep -qF -- "$want" || { o=0; echo "      headroom holds: missing $want"; }
done
check 14b "headroom holds reads the real log: 11 holds, 4 unchanged, 1 edited and improved (+2.5), 6 unanswered, 12 chats" "$o"
fi

# ---------- Phase B: restart with a snapshot ----------

type_enter '/exit' 3
tmux kill-session -t "=$SESSION" 2>/dev/null || true
mkdir -p "$HR"
: >"$RESULTS/.wrote-snapshot"
printf '%s\n' '{"snapshot_version":1,"generated_at":"2026-12-04T00:00:00+00:00","rules_version":2,"enough_data":true,"tasks":12,"weakest":["example","plan"],"miss_rate":{"goal":0.1,"where":0.3,"context":0.4,"done":0.4,"example":0.9,"constraints":0.5,"plan":0.8}}' >"$SNAP"
: >"$RESULTS/.phase-b"
run_logs >"$RESULTS/.logs-phase-a"

# A fresh Claude Code (a restart) that resumes chat C, where 'fix it' was held
# and never answered. The README says a resumed chat keeps its id, so the mod adds
# to that chat's log file instead of starting it over; the held list is in memory
# only, so after the restart 'fix it' is held again.
if [ -n "$CHAT_C" ]; then launch "--resume $CHAT_C"; else launch; fi
check 15 "a fresh Claude Code started (restart) with a synthetic snapshot" 1
o=0; [ -n "$CHAT_C" ] && ! panel_open && ! held_status && o=1
check 15r "chat C (held 'fix it' in phase A) resumed after the restart, no panel left over (id ${CHAT_C:-not found})" "$o"
expect_held 15r "restart resets the held list: 'fix it' is held again in the resumed chat" 'fix it'
sleep 1
o=0
if [ -n "$CHAT_C" ] && [ -f "$LOGS/$CHAT_C.jsonl" ]; then
  # Two holds in the one file: phase A's (written before the restart) first, then this one.
  [ "$(grep -c '"event":"hold"' "$LOGS/$CHAT_C.jsonl")" -eq 2 ] &&
    [ "$(wc -l <"$LOGS/$CHAT_C.jsonl" | tr -d ' ')" -eq 2 ] &&
    [ "$LOGS/$CHAT_C.jsonl" -nt "$RESULTS/.phase-b" ] &&
    [ -z "$(new_logs "$RESULTS/.logs-phase-a")" ] && o=1
fi
check 15r "the resumed chat adds to its own log file (phase A's hold kept, the new hold added, no new file)" "$o"
new_chat

key -l 'lets make a web page'
o=0; wait_for 'Headroom 0/10' 5 && live_is '0/10 · add: example, plan' && o=1
check 15a "usual missing points named first in the live score: 'add: example, plan'" "$o"

before="$(holds)"; key Enter; sleep 3
o=0; [ "$(holds)" -gt "$before" ] && box_is 'lets make a web page' && o=1
check 15b "restart resets the held list: the prompt held in phase A is held again" "$o"
o=0; panel_score prompt '0/10' &&
  has 'Add: example and plan. What should it look like?' && o=1
check 15b "panel names the usual points first; score still 0/10" "$o"

expect_sent 15c "Enter again" ''
stop_claude; sleep 2
# The one log file phase B added: this new chat's (chat C's file was there already).
newest="$(new_logs "$RESULTS/.logs-phase-a")"
o=0
if [ -n "$newest" ] && [ "$(printf '%s\n' "$newest" | wc -l | tr -d ' ')" -eq 1 ]; then
  [ "$(wc -l <"$LOGS/$newest" | tr -d ' ')" -eq 2 ] &&
    sed -n 1p "$LOGS/$newest" | grep -F '"event":"hold"' | grep -F '"score10":0,' | grep -qF '"missing":["goal","where","done"]' &&
    sed -n 2p "$LOGS/$newest" | grep -F '"event":"sent_same"' | grep -qF '"via":"enter"' && o=1
fi
check 15c "snapshot does not change the log: hold 0 with 'missing' in rubric order, then sent_same" "$o"

# ---------- Phase C: nudges (Token Optimizer) ----------

if [ "$MOD_ONLY" = 1 ]; then
  # Mod only: no catalog, so no phase C. The run must have left your own folder alone: no
  # hold log for any of this run's chats there, and your snapshot and catalog unchanged.
  o=1
  t="$(transcripts)"
  [ -n "$t" ] || o=0
  for f in "$t"/*.jsonl; do
    [ -f "$f" ] && [ -e "$REAL_HR/mod-log/$(basename "$f")" ] && { o=0; echo "      this run wrote to your own log: $(basename "$f")"; }
  done
  ls -l "$REAL_HR/snapshot.json" "$REAL_HR/nudges.json" 2>/dev/null | cmp -s - "$RESULTS/.real-files-before" || o=0
  check 16m "mod only: your own ~/.headroom was left alone (no log for this run's chats, snapshot and catalog unchanged)" "$o"
else

# A nudge needs the catalog in the data folder (ingest copies it there) and its
# skill installed. Both are put in place here, then a fresh Claude Code reads them.
# The catalog holds back 10% of nudges at random to measure them, so each check
# reads the log first: a nudge logged as shown must be on screen, one held back
# must not be.
type_enter '/exit' 3
tmux kill-session -t "=$SESSION" 2>/dev/null || true
mkdir -p "$HR" "$WORK/.claude/skills/grill-me"
: >"$RESULTS/.wrote-catalog"
cp "$REPO/skills/nudges.json" "$CATALOG"
printf -- '---\nname: grill-me\ndescription: Stand-in for the sandbox test. Do nothing.\n---\nReply with the single word OK.\n' \
  >"$WORK/.claude/skills/grill-me/SKILL.md"
# The /grill-me entry's message, read from the catalog (one "key": value per line).
GRILL="$(awk '/"skill": *"grill-me"/ { f = 1 } f && /"message":/ { sub(/^[^:]*: *"/, ""); sub(/",? *$/, ""); print; exit }' skills/nudges.json)"
run_logs >"$RESULTS/.logs-phase-b"
launch
check 16 "a fresh Claude Code started with the nudge catalog and a /grill-me skill (message: ${GRILL:-not read})" "$([ -n "$GRILL" ] && echo 1 || echo 0)"

# shown_in <log file>: the last nudge's shown flag ("true", "false" or nothing).
shown_in() { grep -F '"event":"nudge"' "$LOGS/$1" 2>/dev/null | tail -1 | grep -o '"shown":[a-z]*' | cut -d: -f2; }

# 16a: a held task carries the nudge in its hold note (ready by the first Enter).
key -l 'lets make a web page'; sleep 1
before="$(holds)"; key Enter; sleep 3
o=0; [ "$(holds)" -gt "$before" ] && o=1
note="$(flat)"
expect_sent 16a "Enter again" ''
# Read after the send, so this chat's transcript (which run_logs needs) exists.
f="$(new_logs "$RESULTS/.logs-phase-b" | head -1)"
shown="$(shown_in "$f")"
[ -n "$GRILL" ] || o=0
case "$shown" in
  true) printf '%s' "$note" | grep -qF -- "Headroom held this prompt. Press Enter again to send it as it is. $GRILL (checked in" || o=0 ;;
  false) printf '%s' "$note" | grep -qF -- 'Headroom held this prompt. Press Enter again to send it as it is. (checked in' || o=0 ;;
  *) o=0 ;;
esac
check 16a "hold note carries the /grill-me nudge at the first Enter (log says shown=${shown:-no nudge})" "$o"
new_chat
run_logs >"$RESULTS/.logs-16a"

# 16b: a tipped task gets two toasts, the tip and then the nudge, stacked.
key -l "$P7A"; sleep 2
before="$(holds)"; key Enter
# Over the whole toast time (about 4 s): were the tip and the nudge ever up at the
# same moment, and was the nudge's text ever seen? The log is read on each look,
# since the nudge is written just before its toast.
tip=0; both=0; grill=0; shown=""; n=0
while [ "$n" -lt 10 ]; do
  sleep 0.5
  now="$(toast)"
  [ -n "$shown" ] || { f="$(new_logs "$RESULTS/.logs-16a" | head -1)"; shown="$(shown_in "$f")"; }
  t1=0; printf '%s' "$now" | grep -qF 'Tip: add' && t1=1 && tip=1
  if [ -n "$GRILL" ] && printf '%s' "$now" | grep -qF -- "$GRILL"; then grill=1; [ "$t1" -eq 1 ] && both=1; fi
  n=$((n + 1))
done
# The tipped prompt was sent, so its transcript exists now even if it did not above.
[ -n "$shown" ] || { f="$(new_logs "$RESULTS/.logs-16a" | head -1)"; shown="$(shown_in "$f")"; }
o=0
case "$shown" in
  true) [ "$both" -eq 1 ] && o=1 ;;
  false) [ "$tip" -eq 1 ] && [ "$grill" -eq 0 ] && o=1 ;;
esac
[ -n "$GRILL" ] || o=0
[ "$(holds)" -le "$before" ] || o=0
check 16b "tipped task: tip toast and the /grill-me toast together (log says shown=${shown:-no nudge})" "$o"
stop_claude

fi

# ---------- 17. teardown ----------

type_enter '/exit' 3

echo ""
echo "$PASS passed, $FAIL failed${FAILED:+ (failed:$FAILED)}"
[ "$FAIL" -eq 0 ]
