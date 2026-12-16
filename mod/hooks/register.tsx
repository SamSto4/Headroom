import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { IdleIde, IdleTerminal } from '../components/idle'
import { HeldPanelIde } from '../components/held-panel-ide'
import { HeldPanelTerminal } from '../components/held-panel-terminal'
import { LiveStripIde } from '../components/live-strip-ide'
import { LiveStripTerminal } from '../components/live-strip-terminal'
import { toLiveView, toView } from '../components/view'
import type { LiveView } from '../components/view'
import { asksScore, withoutAsk } from './ask'
import { userText } from './clean'
import { decide, hash, HOLD_NOTE, REJECTION_NOTE, scoreAnyway, tipLine } from './gate'
import type { Decision } from './gate'
import { dataFolder } from './datadir'
import { facts, logPath, MAX_ENTRIES, MAX_LOG_BYTES, parse, serialize } from './log'
import type { LogEntry } from './log'
import { branchOf, findProject, gitDirOf, knownFrom, projectName, recall, remember, rememberBars, usualFor } from './memory'
import type { ChatBars, ChatMemory, Place, ProjectEntry } from './memory'
import { decide as decideNudge, newState } from './nudges'
import type { NudgeState } from './nudges'
import { follow, loadInputs, loaded, pendingFrom, readMetrics } from './optimizer'
import type { Pending } from './optimizer'
import { currentLevel, isLevelLoaded, loadLevel } from './profile'
import type { Point } from './rubric'
import { MAX_LOOK_MS, MAX_SNAPSHOT_BYTES, parseSnapshot, snapshotPath } from './snapshot'
import { isNewTopic, nextTopic } from './topic'
import { drawTour, registerTour, tourHidden, tourOnStart, tourOnSubmit } from './tour'

// Claude Code draws a plugin's status line after its name ("headroom: "), so the
// text itself does not say Headroom again.
const STATUS = 'held · Enter again to send'
// The words for the press that "Send anyway" sends a prompt for: the turn is the person's.
const SEND_ANYWAY_CONSENT = 'Pressed "Send anyway" on the Headroom panel'
// What "Send anyway" says when Claude Code turns the prompt away; the panel comes back.
const NOT_SENT_NOTE = 'Headroom could not send it. Try again, or send it yourself with Enter.'
// What "Send anyway" says for a prompt that came with a picture or file: a mod's prompt carries
// text only, so the button does not send it without them; the panel stays.
const MEDIA_NOTE = 'Headroom cannot send a picture or file for you: send the prompt again with it, with Enter.'

// What the panel above the prompt shows; null when nothing is held.
const heldView = atom({ plugin: 'headroom', key: 'held' } as const, null)
// The live score above the prompt while a complex task is typed (moved
// there from the status line so it can be clicked open); null when there is none.
const liveView = atom({ plugin: 'headroom', key: 'live' } as const, null)
// Whether the live score or the held panel is clicked open. Folded again whenever
// the draft leaves the box.
const openView = atom({ plugin: 'headroom', key: 'isOpen' } as const, false)

// Hashes of weak task prompts already held, in any chat of this Claude Code process:
// a second Enter sends one unchanged, in that chat or another (the rule:
// one hold per unique prompt, ever). A reload starts it over: "ever" across restarts
// would need $.store, not in this step. The oldest is forgotten past MAX_HELD.
const MAX_HELD = 10_000
const heldTasks = new Set<string>()

function rememberTask(key: string) {
  heldTasks.delete(key)
  heldTasks.add(key)

  if (heldTasks.size > MAX_HELD) {
    heldTasks.delete(heldTasks.values().next().value as string)
  }
}

// One chat's memory, kept per chat id ($.session.id()) so a new or resumed chat
// starts with its own: the vague-rejection hold and the log. A reload starts it
// over, except the log, which is read back from its file before it is added to.
type Chat = {
  id: string
  /** A reply that rejects Claude's work with no direction is held once per chat
   *  only, so its hash stays with the chat: the same words are held again
   *  in another chat, and a second Enter in this one sends them. */
  heldRejections: Set<string>
  hasHeldRejection: boolean
  /** True from a hold until this chat's next prompt is sent, so that prompt can be
   *  logged as "sent the same" or "sent edited". */
  isAfterHold: boolean
  /** Counts this chat's holds, so a late check can tell whether a newer hold replaced its own. */
  holdSeq: number
  /** This chat's log entries, and where they are written (worked out once). */
  entries: LogEntry[]
  logFile?: string
  /** Finds the log file and reads what it already holds, once per memory: a chat
   *  forgotten past MAX_CHATS, or resumed after a restart, adds to its file. A look that
   *  ran out of time is made again by the next record, once its read has answered. */
  opening?: Promise<Unfinished | undefined>
  /** The place, background and limits given in this chat's sent prompts (hooks/memory.ts).
   *  Memory only: never logged or written. Empty for the shared memory (no chat id). */
  memory: ChatMemory
  /** The bars those prompts gave each carried point (scoring v5): they fill the same points of
   *  later prompts on the same subject and count in the score shown. Memory only, like `memory`. */
  bars: ChatBars
  /** The words and file names this chat has been about (hooks/topic.ts). Memory only. When a
   *  prompt leaves them behind, what the chat gave earlier stops applying. */
  topic: Set<string>
  /** Token Optimizer: what was nudged in this chat, and the nudge now being followed. */
  nudges: NudgeState
  pending?: Pending
  /** Where the chat runs: the project's name, git branch and project entry, looked up
   *  once in the background (never waited for). */
  place?: Place
  isPlaceLooked?: boolean
  /** The folder the chat runs in, read once. */
  cwd?: string
  /** The snapshot was looked at for this chat (at its first Enter). */
  hasLookedSnapshot?: boolean
}

// The snapshot (hooks/snapshot.ts): the points this user usually misses, which
// Headroom's Python side rewrites after every ingest. With one, the panel's "add" line
// and question, the tip and the live score name those points first; scores, verdicts,
// holds and the log never change with it. It is looked at in the background, never
// waited for at Enter or on a key: when Claude Code starts a chat, when the mod first
// sees a chat id and when Claude ends a turn. Each look is a stat; the file is read
// only when its modified time, size or version changed. Missing, partial, unparsable,
// another version or too big: built-in defaults (today's order). A look not done
// within MAX_LOOK_MS is given up, and its answer, should it come, is dropped.
const snap = {
  /** The usual weak points from the last good read; undefined: built-in order. */
  usual: undefined as Point[] | undefined,
  /** Each project's own usual points, by folder hash (empty: none in the file). */
  projects: [] as ProjectEntry[],
  /** Where the file is (worked out once from HOME or USERPROFILE). */
  path: undefined as string | undefined,
  /** The file's modified time, size and version at the last read. */
  stamp: '',
  /** Counts the looks; an answer from any but the current one is dropped. */
  look: 0,
  isChecking: false,
  /** Asked again while a look was under way: look once more after it. */
  isAgain: false,
}

function forgetSnapshot() {
  snap.usual = undefined
  snap.projects = []
  snap.stamp = ''
}

async function loadSnapshot($: EngineInterface, look: number) {
  if (snap.path === undefined) {
    const data = await dataFolder($)

    if (look !== snap.look) {
      return
    }

    if (data === undefined) {
      forgetSnapshot()

      return
    }

    snap.path = snapshotPath(data)
  }

  const stat = await $.fs.stat(snap.path)

  if (look !== snap.look) {
    return
  }

  if (stat.kind !== 'file' || stat.size > MAX_SNAPSHOT_BYTES) {
    forgetSnapshot()

    return
  }

  const stamp = `${stat.mtimeMs}:${stat.size}:${stat.version ?? ''}`

  if (stamp === snap.stamp) {
    return
  }

  // No more than the limit, even if the file grew since its stat: a read cut short
  // is not JSON, so it means defaults until the file changes.
  const text = await $.fs.read(snap.path, { length: MAX_SNAPSHOT_BYTES + 1 })

  if (look !== snap.look) {
    return
  }

  const parsed = parseSnapshot(typeof text === 'string' ? text : '')
  snap.usual = parsed?.weakest
  snap.projects = parsed?.projects ?? []
  // Each chat's project entry is found again from the new file (its folder and branch
  // are kept), and what it shows is drawn again.
  for (const chat of chats.values()) {
    if (chat.isPlaceLooked === true) {
      chat.isPlaceLooked = false
      lookPlace($, chat)
    }
  }
  // Not read again until it changes, usable or not (too few tasks yet, another
  // version, not JSON): Python replaces the file whole, and any other writer that
  // finishes a file changes its stat.
  snap.stamp = stamp
}

function checkSnapshot($: EngineInterface) {
  if (snap.isChecking) {
    snap.isAgain = true

    return
  }

  snap.isChecking = true
  snap.look += 1
  const look = snap.look
  let timer: { cancel: () => void } | undefined

  // Ends this look once: when it lands, or when it has taken too long (its answer,
  // should it come, is then dropped), so one call that never settles cannot stop
  // every later look.
  const end = (isOverdue: boolean) => {
    if (look !== snap.look || !snap.isChecking) {
      return
    }

    timer?.cancel()

    if (isOverdue) {
      snap.look += 1
    }

    snap.isChecking = false

    if (snap.isAgain) {
      snap.isAgain = false
      checkSnapshot($)
    }
  }

  try {
    timer = $.clock.after(MAX_LOOK_MS, () => end(true))
  } catch {
    // Fail open: no bound on this look.
  }

  void (async () => {
    try {
      await loadSnapshot($, look)
    } catch {
      // Fail open: a file that is missing or cannot be read means built-in defaults.
      if (look === snap.look) {
        forgetSnapshot()
      }
    }

    end(false)
  })()
}

// When the chat id cannot be read, every chat shares this one memory and nothing is
// logged (fail open).
const SHARED = ''
// The least recently used chat is forgotten past this many, so memory stays small.
const MAX_CHATS = 50
const chats = new Map<string, Chat>()

/** This chat's id; undefined when it cannot be read. */
async function sessionId($: EngineInterface): Promise<string | undefined> {
  try {
    const found = await $.session.id()

    return typeof found === 'string' ? found : undefined
  } catch {
    return undefined
  }
}

async function chatOf($: EngineInterface): Promise<Chat> {
  // Fail open: no id, one shared memory.
  const chat = chatFor($, (await sessionId($)) ?? SHARED)

  if (chat.hasLookedSnapshot !== true) {
    // A chat seen at Enter for the first time: look at the snapshot, in the background.
    chat.hasLookedSnapshot = true
    checkSnapshot($)
    // The nudge catalog and the installed commands, in the background (hooks/optimizer.ts).
    loadInputs($)
  }

  if (!isLevelLoaded()) {
    // A mod loaded in the middle of a chat saw no chat start: read the level now, in the
    // background. This prompt is scored as before levels; the next uses what was read.
    void loadLevel($).catch(() => {})
  }

  return chat
}

/** The chat's memory (made if new) and where it runs, looked up in the background. Never
 *  looks at the snapshot, so a key or the start of a chat can call it. */
function chatFor($: EngineInterface, id: string): Chat {
  const known = chats.get(id)
  const chat: Chat = known ?? {
    id,
    heldRejections: new Set(),
    hasHeldRejection: false,
    isAfterHold: false,
    holdSeq: 0,
    entries: [],
    memory: {},
    bars: {},
    topic: new Set(),
    nudges: newState(),
  }

  if (known === undefined) {
    // A chat seen for the first time, usually at its first key: read the nudge catalog and the
    // installed commands now, so they are ready long before the first Enter.
    loadInputs($)
  }

  lookPlace($, chat)

  // Re-inserted so the map's first key is always the least recently used chat.
  chats.delete(id)
  chats.set(id, chat)

  if (chats.size > MAX_CHATS) {
    chats.delete(chats.keys().next().value as string)
  }

  return chat
}

/** Where this chat runs: once per chat (and again after the snapshot changes), in the
 *  background, failing open. Never awaited at Enter or on a key. */
function lookPlace($: EngineInterface, chat: Chat) {
  if (chat.isPlaceLooked === true) {
    return
  }

  chat.isPlaceLooked = true

  void (async () => {
    try {
      const cwd = chat.cwd ?? (await $.session.cwd())

      if (typeof cwd !== 'string' || cwd === '') {
        return
      }

      chat.cwd = cwd

      // Each part on its own, so one that fails leaves the others known.
      chat.place = { ...chat.place, name: projectName(cwd) }
      const project = await findProject(cwd, snap.projects).catch(() => undefined)
      chat.place = { ...chat.place, project }
      const branch = chat.place.branch ?? (await gitBranch($, cwd).catch(() => undefined))
      chat.place = { ...chat.place, branch }
      // The first draft or hold may have been drawn before this landed: draw it again.
      await redrawFor($, chat)
    } catch {
      // Fail open: nothing known about where the chat runs.
    }
  })()
}

/** Draws the live score or the open panel of this chat again, with what is now known. */
async function redrawFor($: EngineInterface, chat: Chat) {
  if (isPanelOpen && panelChat === chat && heldText !== '') {
    const decision = decide(heldText, heldClaudeLast, currentLevel())
    const view = toView(heldText, decision, usualOf(chat), memoryOf(chat, decision, heldText))

    if (view !== null) {
      await update($, heldView, () => view)
    }

    return
  }

  if (!isPanelOpen && live.isShown && (live.chatId ?? SHARED) === chat.id) {
    showLive($)
  }
}

/** The git branch of the folder (or the nearest folder above it with a ".git"), or
 *  undefined. A worktree's ".git" is a file naming its git folder: one more read. */
async function gitBranch($: EngineInterface, cwd: string): Promise<string | undefined> {
  const sep = cwd.includes('\\') ? '\\' : '/'
  let dir = cwd.replace(/[\\/]+$/, '')

  for (let i = 0; i < 8 && dir !== ''; i++) {
    const dotGit = `${dir}${sep}.git`
    // A folder with no ".git" may answer with an error: not found, look further up.
    const stat = await $.fs.stat(dotGit).catch(() => ({ kind: 'missing' as const }))

    if (stat.kind === 'dir') {
      return branchOf(await $.fs.read(`${dotGit}${sep}HEAD`, { length: 512 }))
    }

    if (stat.kind === 'file') {
      const target = gitDirOf(await $.fs.read(dotGit, { length: 1024 }))

      if (target === undefined) {
        return undefined
      }

      const absolute = /^([\\/]|[A-Za-z]:)/.test(target) ? target : `${dir}${sep}${target}`

      return branchOf(await $.fs.read(`${absolute}${sep}HEAD`, { length: 512 }))
    }

    const cut = dir.lastIndexOf(sep)

    if (cut <= 0) {
      break
    }

    dir = dir.slice(0, cut)
  }

  return undefined
}

/** The usual points to name first in this chat: its project's, else the user's. */
const usualOf = (chat: Chat | undefined): Point[] | undefined => usualFor(chat?.place, snap.usual)

/** A sent complex task's place, background and limits, kept for this chat's later
 *  prompts. A small task ("rename x in y.ts") is a one-off, so it is not carried. */
function rememberSent(chat: Chat, decision: Decision, text: string): boolean {
  if (chat.id !== SHARED && decision.role === 'task' && decision.verdict !== 'pass' && decision.score !== undefined) {
    // A new subject: what the chat gave before (Where, Context, Constraints) no longer applies.
    const changed = isNewTopic(chat.topic, text)

    if (changed) {
      chat.memory = {}
      chat.bars = {}
    }

    chat.topic = nextTopic(chat.topic, text)
    chat.memory = remember(chat.memory, decision.score)
    chat.bars = rememberBars(chat.bars, decision.score)

    return changed
  }

  return false
}

/** What the panel needs to know beyond the prompt, for this chat. */
const memoryOf = (chat: Chat | undefined, decision: Decision, text: string) => {
  // Only on the same subject: after a change of topic the old Where would be the wrong one.
  const isSame = decision.score !== undefined && chat !== undefined && !isNewTopic(chat.topic, text)

  return {
    recalled: isSame && decision.score !== undefined ? recall(chat?.memory, decision.score) : [],
    chat: chat?.memory,
    place: chat?.place,
    yours: snap.usual,
    // Bars memory gives (scoring v5): this chat's earlier prompts are the one source gathered today.
    known: isSame ? knownFrom(chat?.bars) : {},
  }
}

// The panel above the prompt box, one at a time: the prompt it is about, in full,
// what Claude said before it and the chat it belongs to, so the re-score while
// typing and the log can use them.
let heldText = ''
/** The held prompt as it came, blocks the app added included: what "Send anyway" sends when
 *  the box is empty, the same as Enter again (heldText is only the user's words). */
let heldSent = ''
/** The held prompt came with pictures or files, which a mod's prompt cannot carry. */
let heldHasMedia = false
let heldClaudeLast: string | undefined
/** Claude ended a turn since heldClaudeLast was read: read it again on the next edit. */
let isHeldStale = false
let panelChat: Chat | undefined
let isPanelOpen = false
/**
 * The hold that still waits for what is sent after it, and its prompt's key. Unlike the panel,
 * these stay when the panel closes (an edit that is good enough, or Edit): the chat's
 * isAfterHold says whether the hold is still unanswered.
 */
let holdChat: Chat | undefined
let holdKey = ''
/** Counts the panels the hold path has opened, so a late check can tell whether a newer one is up. */
let panelSeq = 0

// The live score while typing (shown while typing, held only at
// Enter). Claude's last message decides whether a draft is a reply, but reading the
// transcript on every keystroke costs a call each time. So it is read once per draft
// at most: marked stale when a prompt is sent and when Claude ends a turn, then read
// again in the background on the next edit, never holding up the keystroke. It is
// marked stale too when the chat id changes, so a draft is never scored against
// another chat's last message.
const live = {
  /** The chat the draft was last scored in; undefined until an id is read. */
  chatId: undefined as string | undefined,
  /** The draft last scored: an unchanged draft is not scored again. */
  text: '',
  claudeLast: undefined as string | undefined,
  isStale: true,
  /** Counts the moments Claude's last message may have changed, so an older read is dropped. */
  version: 0,
  isRefreshing: false,
  /** The transcript could not be read: no live score until the next read (fail open). */
  isUnknown: false,
  /** A live score is drawn above the prompt. */
  isShown: false,
  /** The person pressed Score for this draft: it is scored whatever it is, until it is sent,
   *  the box is emptied or the chat changes. */
  isAsked: false,
}

/** What Claude said last, from the newest few messages. */
async function lastClaude($: EngineInterface): Promise<string | undefined> {
  const recent = await $.session.messages({ last: 4 })

  return 'deny' in recent ? undefined : recent.findLast(m => m.role === 'assistant' && m.text !== '')?.text
}

// Whether a held prompt's panel can be seen in this chat. A chat that starts with no
// surface to draw on (a side chat; the desktop app before it attaches) counts as unseen until
// Headroom's band (AbovePrompt) is drawn, which the idle line does at once wherever the band
// exists. While unseen nothing is held: the prompt goes through with the tip as a toast, so it
// never vanishes with no panel to say why.
let isBandSeen = true

function setLive($: EngineInterface, view: LiveView | undefined) {
  if (view === undefined && !live.isShown) {
    return
  }

  live.isShown = view !== undefined
  // Fail open: a write that fails leaves the old view until the next one.
  void Promise.all([
    update($, liveView, () => view ?? null),
    view === undefined ? update($, openView, () => false) : undefined,
  ]).catch(() => {})
}

function markStale() {
  live.isStale = true
  live.version += 1
}

// A slash command and bash mode ("!") are never checked at Enter, so they get no
// live score; a trailing "!!" is left out, as at Enter.
const SKIPPED_AT_ENTER = /^(!|\/[\w:-]+(\s|$))/

// A draft longer than this is not scored while typing (no live score, and an open
// panel keeps its last score until Enter). Scoring time is small for ordinary text
// but grows fast with one long unbroken token (a pasted hash or base64 string:
// about 50 ms at 10,000 characters, 740 ms at 40,000), and each key would pay it.
const MAX_LIVE_CHARS = 10_000

/** The live view of a draft for a decision, with what this chat remembers. */
const viewOf = (chat: Chat | undefined, decision: Decision, draft: string) => {
  const memory = memoryOf(chat, decision, draft)

  return toLiveView(decision, usualOf(chat), memory.recalled, memory.chat, memory.place, memory.yours, memory.known)
}

function showLive($: EngineInterface) {
  if (isPanelOpen) {
    return
  }

  const typed = live.text.trimEnd().endsWith('!!') ? live.text.trimEnd().slice(0, -2) : live.text
  // Asked for a score: the Score button, or a trailing "??" (left out of what is scored).
  const isAsked = live.isAsked || asksScore(typed)
  const draft = withoutAsk(typed)
  const isSkipped = draft.length > MAX_LIVE_CHARS || SKIPPED_AT_ENTER.test(draft.trimStart())
  // Without Claude's last message a draft cannot be told from a reply, so it gets no score
  // of its own; one that was asked for needs no such reading.
  if (isSkipped || (live.isUnknown && !isAsked)) {
    setLive($, undefined)

    return
  }

  const chat = chats.get(live.chatId ?? SHARED)
  const view = live.isUnknown ? undefined : viewOf(chat, decide(draft, live.claudeLast, currentLevel()), draft)

  if (view !== undefined || !isAsked) {
    setLive($, view)

    return
  }

  // Not a draft the coach scores (a question, a reply, a small task), and the person asked.
  const asked = scoreAnyway(draft, currentLevel())
  setLive($, asked === undefined ? undefined : viewOf(chat, asked, draft))
}

/** Scores the prompt box as it stands, whatever is in it: the Score button on the idle line.
 *  Off the Enter path. Nothing is held, logged or remembered. Returns false when there is
 *  nothing to score (an empty box, or an app that shares no draft with mods). */
async function scoreBox($: EngineInterface): Promise<boolean> {
  // The box as the app gives it now; where it gives none (boxText is then ''), the newest
  // draft the app told the mod about, so the button works wherever drafts arrive at all.
  const read = await boxText($)
  const text = read.trim() === '' ? draftSeen : read

  if (text.trim() === '') {
    return false
  }

  const id = await sessionId($)

  if (id !== undefined && id !== live.chatId) {
    // Another chat than the last draft's: scored with this chat's memory, not the other's.
    chatFor($, id)
    live.chatId = id
    markStale()
  }

  // A draft still waiting for its timer is this same box: scored here instead.
  cancelDraft()
  live.text = text
  live.isAsked = true
  showLive($)

  if (!live.isShown) {
    // Nothing a score can be shown for (a slash command, bash mode, a draft past the limit).
    live.isAsked = false
  }

  return live.isShown
}

// Reads Claude's last message off the keystroke, then scores the newest draft.
function refresh($: EngineInterface) {
  if (live.isRefreshing) {
    return
  }

  live.isRefreshing = true
  live.isStale = false
  const version = live.version

  void (async () => {
    let claudeLast: string | undefined
    let isUnknown = false

    try {
      claudeLast = await lastClaude($)
    } catch {
      isUnknown = true
    }

    live.isRefreshing = false

    try {
      if (version !== live.version) {
        // Claude's last message changed while this read was under way: read again.
        if (live.text !== '') {
          refresh($)
        }

        return
      }

      live.claudeLast = claudeLast
      live.isUnknown = isUnknown
      showLive($)
    } catch {
      // Fail open: no live score.
    }
  })()
}

// Counts the drafts handed to onDraft; a sent or cleared draft counts too. A draft
// whose number is no longer the newest after a wait is dropped, so a late one never
// redraws the panel or the score after a newer draft or Enter.
let draftSeq = 0

// The draft as it stands after an edit: re-scores the open panel, or the live score.
async function onDraft($: EngineInterface, text: string, seq: number) {
  const id = await sessionId($)

  if (seq !== draftSeq) {
    return
  }

  if (id !== undefined && id !== live.chatId) {
    // Another chat: its own last Claude message, and a panel from another chat goes.
    // Where it runs is looked up now, so its first live score can say.
    chatFor($, id)
    live.chatId = id
    live.text = ''
    live.isAsked = false
    markStale()

    if (panelChat !== undefined && panelChat.id !== SHARED && panelChat.id !== id) {
      await closePanel($)
    }
  }

  if (isPanelOpen && SKIPPED_AT_ENTER.test(text.trimStart())) {
    // Now a slash command or bash mode, which Enter does not check: the panel goes.
    await closePanel($)
  }

  if (isPanelOpen) {
    // A held prompt comes back to the box as typed: its "??" is not part of the prompt.
    const draft = withoutAsk(text)

    if (draft === heldText || draft.trim() === '' || draft.length > MAX_LIVE_CHARS) {
      return
    }

    if (isHeldStale) {
      // Claude ended a turn since the hold: a draft may now answer a question.
      isHeldStale = false
      const chat = panelChat

      try {
        const claudeLast = await lastClaude($)

        if (isPanelOpen && panelChat === chat) {
          heldClaudeLast = claudeLast
        }
      } catch {
        // Fail open: the panel keeps scoring against what was read at the hold.
      }

      if (seq !== draftSeq || !isPanelOpen) {
        return
      }
    }

    const decision = decide(draft, heldClaudeLast, currentLevel())
    const view = toView(draft, decision, usualOf(panelChat), memoryOf(panelChat, decision, draft))

    if (view !== null) {
      heldText = draft
      heldSent = draft
      await update($, heldView, () => view)

      return
    }

    // Good enough to send now: the panel has done its job and the live score takes over.
    await closePanel($)
  }

  if (text.trim() === '') {
    // An emptied box: the next draft is a new one, scored only if it is a task or asked again.
    // Before the check below: after Claude ends a turn the last draft is forgotten (''), and
    // an emptied box would look unchanged.
    live.isAsked = false
  }

  if (text === live.text) {
    return
  }

  live.text = text

  if (live.isStale || live.isRefreshing) {
    refresh($)

    return
  }

  showLive($)
}

// Scoring happens after the editor has the box back: each edit only notes the newest
// draft and starts one timer, so keys typed before it fires are scored once, together.
let pendingDraft: string | undefined
let draftTimer: { cancel: () => void } | undefined
/** The box as the app last reported it (an edit or a change); '' once it is sent or held. Only
 *  the Score button reads it, and only where the app will not give the box itself. */
let draftSeen = ''

function scheduleDraft($: EngineInterface, text: string) {
  pendingDraft = text
  draftSeen = text
  // Each edit starts the timer again (the last one fires): a refused timer never
  // fires and cannot be told apart from a slow one, so waiting on it would leave
  // the score off until Enter.
  const old = draftTimer
  draftTimer = undefined
  old?.cancel()

  draftTimer = $.clock.after(0, () => {
    const draft = pendingDraft
    draftTimer = undefined
    pendingDraft = undefined

    if (draft !== undefined) {
      draftSeq += 1
      // Fail open: an error while scoring leaves the score off.
      onDraft($, draft, draftSeq).catch(() => {})
    }
  })
}

// A draft that has not been scored yet is dropped (it was sent, held or cleared).
function cancelDraft() {
  draftTimer?.cancel()
  draftTimer = undefined
  pendingDraft = undefined
  draftSeq += 1
}

// The draft left the box (sent or held): its live score goes, and Claude will answer.
function clearLive($: EngineInterface) {
  cancelDraft()
  draftSeen = ''
  live.text = ''
  live.isAsked = false
  markStale()
  setLive($, undefined)
}

/** Calls `fn` once after `ms` milliseconds, unless cancelled first. A refused `$.clock.after` does
 *  not throw: its callback just never runs. So a `$.clock.sleep` waits beside it, and whichever ends
 *  first calls `fn`; only when both are refused is there no bound. A sleep that is refused or
 *  cancelled calls nothing. Never throws. */
function within($: EngineInterface, ms: number, fn: () => void): { cancel: () => void } {
  let isDone = false
  let timer: { cancel: () => void } | undefined
  const stop = new AbortController()
  const cancel = () => {
    isDone = true
    timer?.cancel()
    stop.abort()
  }
  const fire = () => {
    if (!isDone) {
      cancel()
      fn()
    }
  }

  try {
    timer = $.clock.after(ms, fire)
  } catch {
    // The sleep still bounds it.
  }

  try {
    $.clock.sleep(ms, { signal: stop.signal }).then(fire, () => undefined)
  } catch {
    // The timer still bounds it.
  }

  return { cancel }
}

/** How long a chat's first look at its log may take, in milliseconds. The hold waits for it (the
 *  hold is logged before the prompt is dropped), so it stays well under ENTER_BUDGET_MS: a normal
 *  check takes 10 to 35 ms, and this plus that leaves room inside the 250. */
export const LOG_READ_MS = 100

/** A look at the log that ran out of time: `settled` ends when its read answers at last. */
type Unfinished = { settled: Promise<unknown> }

// Works out where this chat's log goes and keeps what the file already holds, since
// each entry rewrites the whole file. Never throws: no home folder, no log; a file
// that is missing or cannot be read starts empty. A look that does not end within
// LOG_READ_MS logs nothing (its answer, should it come, is dropped), and returns what
// is still under way so the next record can look again: every record waits for this
// look, and one that never ended stopped them all, so each hold in the chat ran out of
// time and was taken back. Writing anyway would replace what the file holds with this
// chat's new entries alone, so the file is written only after a look that ended in time.
async function openLog($: EngineInterface, chat: Chat): Promise<Unfinished | undefined> {
  let isLate = false
  let timer: { cancel: () => void } | undefined
  const late = new Promise<void>(resolve => {
    timer = within($, LOG_READ_MS, () => {
      isLate = true
      resolve()
    })
  })
  const looking = (async () => {
    const data = await dataFolder($)

    if (data === undefined || isLate) {
      return
    }

    const file = logPath(data, chat.id)
    let text = ''

    try {
      // Every record waits for this, so nothing was added meanwhile. No more than the cap,
      // one byte over it to tell a file at the cap from a bigger one.
      const read = await $.fs.read(file, { length: MAX_LOG_BYTES + 1 })
      text = typeof read === 'string' ? read : ''
    } catch {
      // No file yet, or it cannot be read.
    }

    if (isLate) {
      return
    }

    // Measured in bytes, as the read is cut (a cut character comes back as U+FFFD, which
    // counts 3 bytes, so a cut read is never taken for a whole one).
    if (new TextEncoder().encode(text).length > MAX_LOG_BYTES) {
      // Bigger than the cap: no log for this chat, and the file is left as it is. The mod
      // never writes more than MAX_ENTRIES (about 150 KB), so this file is not one it wrote
      // as is. Rewriting it from a cut read would lose its end, starting it afresh would
      // lose all of it, and reading only its end needs its size first (one more call that
      // could hang). Leaving it alone loses only this chat's new entries.
      return
    }

    chat.entries = parse(text)
    chat.logFile = file
  })()
  // Once the time is up nobody waits for the look: an error in it then has nowhere to go.
  const settled = looking.catch(() => undefined)

  try {
    await Promise.race([looking, late])
  } catch {
    // Fail open: no log for this chat.
  } finally {
    timer?.cancel()
  }

  return isLate ? { settled } : undefined
}

// Adds one entry to this chat's log file. Never throws: a log that cannot be
// written must not get in the way of a prompt.
async function record($: EngineInterface, chat: Chat, entry: Omit<LogEntry, 't' | 'session'>) {
  try {
    if (chat.id === SHARED) {
      // No chat id, no file name.
      return
    }

    const opening = (chat.opening ??= openLog($, chat))
    const unfinished = await opening

    if (unfinished !== undefined) {
      // The look ran out of time (a slow disk, say): look again at a later record, once its
      // read has answered. Never while it hangs, so a read that never answers costs one wait
      // of LOG_READ_MS, not one per entry (a hold logs two, which could run past the limit).
      void unfinished.settled.then(() => {
        if (chat.opening === opening) {
          chat.opening = undefined
        }
      })
    }

    if (chat.logFile === undefined) {
      return
    }

    chat.entries.push({ t: new Date(await $.clock.now()).toISOString(), session: chat.id, ...entry })
    chat.entries.splice(0, chat.entries.length - MAX_ENTRIES)
    await $.fs.write(chat.logFile, serialize(chat.entries))
  } catch {
    // Fail open.
  }
}

/** What the user typed after a nudge: done what it suggested (accepted), or two prompts later
 *  not (ignored). Counts and names only; never the words typed. */
async function trackNudge($: EngineInterface, chat: Chat, text: string) {
  const pending = chat.pending

  if (pending === undefined) {
    return
  }

  const outcome = follow(pending, text)

  if (outcome !== undefined) {
    chat.pending = undefined
    await record($, chat, { event: outcome === 'accepted' ? 'nudge_accepted' : 'nudge_ignored', nudge_id: pending.id, skill: pending.skill, shown: pending.isShown })
  }
}

/** The Token Optimizer: at most one nudge per prompt, for a typed task whether it
 *  is sent, given a tip or held. Returns the one line to show when the nudge is shown (a held-back
 *  one returns nothing, but is logged). The caller decides where the line goes: a toast, or the
 *  hold note. Fails open: any error means no nudge. */
async function nudge(
  $: EngineInterface,
  chat: Chat,
  decision: Decision,
  isTopicChanged: boolean,
  isLate: () => boolean = () => false,
): Promise<string | undefined> {
  try {
    if (chat.id === SHARED || decision.role !== 'task' || decision.score === undefined) {
      return undefined
    }

    const metrics = await readMetrics($, {
      topicChanged: isTopicChanged,
      missingPlan: decision.verdict !== 'pass' && !decision.score.points.plan.met,
    })

    if (isLate()) {
      // The Enter check ran out of time while usage was read: nothing is decided or counted.
      return undefined
    }

    const chosen = decideNudge(loaded.catalog, metrics, loaded.installed, chat.nudges, chat.id)

    if (chosen === undefined) {
      return undefined
    }

    chat.pending = pendingFrom(chosen)
    await record($, chat, { event: 'nudge', nudge_id: chosen.nudge.id, skill: chosen.nudge.skill, shown: chosen.shown })

    return chosen.shown ? chosen.nudge.message : undefined
  } catch {
    return undefined
  }
}

/** The Score button found nothing to score. Claude Code draws a toast under the plugin's
 *  name, so the line does not say Headroom again. */
export const NOTHING_TO_SCORE = 'Type a prompt, then press Score. To score at Enter instead, end it with a space and ??'

/** The prompt box's text where the app shares it; '' where it shares none or cannot be read. */
async function boxText($: EngineInterface): Promise<string> {
  try {
    return (await $.prompt.read()).text
  } catch {
    return ''
  }
}

/** A panel's held prompt, as "Send anyway" keeps it to put the panel back. */
type Held = { chat: Chat; text: string; sent: string; claudeLast: string | undefined }

/** Puts back the panel a "Send anyway" closed when its prompt did not go. */
async function reopenPanel($: EngineInterface, held: Held) {
  isPanelOpen = true
  panelChat = held.chat
  heldText = held.text
  heldSent = held.sent
  heldClaudeLast = held.claudeLast
  $.ui.status(STATUS)
  await redrawFor($, held.chat)
}

async function closePanel($: EngineInterface) {
  if (!isPanelOpen) {
    return
  }

  isPanelOpen = false
  heldText = ''
  heldSent = ''
  heldHasMedia = false
  panelChat = undefined
  // The next draft is scored afresh.
  live.text = ''
  $.ui.status(undefined)
  await update($, heldView, () => null)
  await update($, openView, () => false)
}

/** How long the Enter check may take before the prompt is let through, in milliseconds.
 *  The check must stay under 300 ms and fail open on a timeout; a normal check
 *  takes 10 to 35 ms. The number is a placeholder under that limit. */
export const ENTER_BUDGET_MS = 250

/** Enter checks still deciding. Send anyway waits for none of them: a press while one runs sends
 *  nothing, because that check sends or holds the prompt itself, and a press then sent it twice. */
let enterChecks = 0

/** One Enter check: whether its time ran out, the hold it made, and what to put back if it did. */
type Run = {
  isLate: boolean
  held?: { chat: Chat; key: string; isRejection: boolean; hadHeldRejection: boolean; isLogging: boolean; seq: number }
  /** This prompt's chat, once it is known. */
  chat?: Chat
  /** What the check would send, once scored; null once the chat's memory has it, or for a dropped prompt. */
  toRemember?: { chat: Chat; decision: Decision; text: string } | null
  /** The hold still waiting for a follow-up when this Enter began (prompts only), and its chat's hold count then. */
  earlier?: { chat: Chat; key: string; seq: number }
  /** The panel count when this Enter began, and the panel this check opened, if any. */
  panelAtStart: number
  ownPanel?: number
}

/** No newer check has opened a panel since this one began: what is on screen and waiting is its own or older. */
const isCurrent = (run: Run): boolean => panelSeq === run.panelAtStart || panelSeq === run.ownPanel

/** A prompt as typed, without the trailing "!!" that skips a hold or the "??" that asks for a score. */
const plain = <E extends { text: string }>(e: E): E => {
  if (e.text.trimEnd().endsWith('!!')) {
    return { ...e, text: e.text.trimEnd().slice(0, -2).trimEnd() }
  }

  return asksScore(e.text) ? { ...e, text: withoutAsk(e.text) } : e
}

/** Stops a check whose time ran out (thrown after a wait; the wrapper has moved on). */
const LATE = Symbol('late')

/** The check ran out of time: the prompt goes through, so the screen, the log and memory are put
 *  back as for any prompt that is sent. A hold still waiting when this Enter began is answered in
 *  its log, a panel on screen closes, a hold this check made is taken back, and the chat remembers
 *  the prompt. `text` is what was sent, as scored. Nothing here is waited for: the calls that were
 *  too slow may be the same ones. */
function undoHold($: EngineInterface, run: Run, text: string) {
  const earlier = run.earlier
  // A newer check has opened its own panel since this one began: that panel is not this check's to close.
  const isMine = isCurrent(run)

  // The earlier hold is answered only by a prompt in its own chat, and only if no newer hold in
  // that chat (this check's own, or another's) has taken its place since.
  if (earlier !== undefined && run.chat === earlier.chat && earlier.chat.holdSeq === earlier.seq && earlier.chat.isAfterHold) {
    // Answered with what is known: the same prompt, or another one (scored, if it got that far).
    earlier.chat.isAfterHold = false
    const decision = run.toRemember?.decision
    void record(
      $,
      earlier.chat,
      hash(text) === earlier.key
        ? { event: 'sent_same', via: 'timeout' }
        : { event: 'sent_edited', via: 'timeout', ...(decision === undefined ? {} : { verdict: decision.verdict, ...facts(decision) }) },
    )
  }

  if (isMine) {
    void closePanel($).catch(() => undefined)
  }

  rollBack($, run)
  const remembered = run.toRemember
  run.toRemember = null

  if (remembered) {
    rememberSent(remembered.chat, remembered.decision, remembered.text)
  } else if (remembered === undefined && run.chat !== undefined) {
    // Not scored before the time ran out (Claude's last message was not read): scored without it,
    // as a resent held prompt is. With no chat known, nothing can be remembered.
    rememberSent(run.chat, decide(text, undefined, currentLevel()), text)
  }
}

/** Takes back a hold this check made: the chat's memory of it, and its log entry is answered.
 *  The chat stops waiting after a hold unless a newer hold in it has taken this one's place. */
function rollBack($: EngineInterface, run: Run) {
  const held = run.held

  if (held === undefined) {
    return
  }

  if (held.chat.holdSeq === held.seq) {
    held.chat.isAfterHold = false
  }

  if (held.isRejection) {
    held.chat.hasHeldRejection = held.hadHeldRejection
    held.chat.heldRejections.delete(held.key)
  } else {
    heldTasks.delete(held.key)
  }

  if (held.isLogging) {
    // The log says "hold", or will once its write lands: add what happened next, so the hold
    // is not left unanswered. The log keeps its entries in order, so this one comes after.
    void record($, held.chat, { event: 'sent_same', via: 'timeout' })
  }
}

export const register: Register = on => {
  // The first-run tour: its own hooks, in ./tour.
  registerTour(on)

  on('prompt.submit', async ($, e, next) => {
    tourOnSubmit($, e)
    const isTyped = e.origin.kind === 'composer' || e.origin.kind === 'bridge'

    if (!isTyped) {
      return next(e)
    }

    // What the check below decides. Only this handler calls next, once: the check may still be
    // running after its time is up, and must never send the prompt a second time.
    type Outcome = { send: typeof e } | { drop: string }
    const run: Run = { isLate: false, panelAtStart: panelSeq }

    if (e.command === undefined && e.isMeta !== true && holdChat?.isAfterHold === true) {
      run.earlier = { chat: holdChat, key: holdKey, seq: holdChat.holdSeq }
    }

    // After each wait the check stops if its time ran out meanwhile: the prompt has gone through
    // and the screen and memory have been put back, so nothing more may change them.
    const stopIfLate = () => {
      if (run.isLate) {
        throw LATE
      }
    }

    // The chat remembers the prompt about to be sent, once: from here, or by undoHold if time runs out first.
    const rememberNow = (): boolean => {
      const remembered = run.toRemember
      run.toRemember = null

      return remembered ? rememberSent(remembered.chat, remembered.decision, remembered.text) : false
    }

    const check = async (): Promise<Outcome> => {
      clearLive($)

      if (e.command !== undefined) {
        // A slash command is never checked, and the held prompt left the box with it.
        await closePanel($)
        stopIfLate()
        const known = chats.get((await sessionId($)) ?? SHARED)
        stopIfLate()

        if (known !== undefined) {
          await trackNudge($, known, `/${e.command.name}`)
          stopIfLate()
        }

        return { send: e }
      }

      if (e.isMeta === true) {
        return { send: e }
      }

      // A trailing "!!" skips the hold. (A leading "!" is Claude Code's bash mode,
      // so a prompt that starts with it never reaches this hook.)
      const isSkip = e.text.trimEnd().endsWith('!!')
      // A trailing "??" after a space asks for a score: the prompt is scored whatever it is,
      // the score is shown, and the prompt goes on without the marker. It never adds a hold.
      const isAsk = !isSkip && asksScore(e.text)
      const sent = isSkip ? e.text.trimEnd().slice(0, -2).trimEnd() : withoutAsk(e.text)
      // Scored, hashed, shown and logged: only the user's words, without blocks the app
      // adds (hooks/clean.ts). What goes on to Claude is the prompt as it came.
      const text = userText(sent)
      const startedAt = await $.clock.now()
      stopIfLate()
      const key = hash(text)
      const chat = await chatOf($)
      run.chat = chat
      stopIfLate()
      await trackNudge($, chat, text)
      stopIfLate()

      if (panelChat !== undefined && panelChat !== chat) {
        // Belt and braces: a panel left open by another chat. Every path below closes
        // or replaces the panel anyway; this keeps the panel's chat right if one changes.
        await closePanel($)
        stopIfLate()
      }

      if (!isSkip && (heldTasks.has(key) || chat.heldRejections.has(key))) {
        run.toRemember = { chat, decision: decide(text, undefined, currentLevel()), text }
        await closePanel($)
        stopIfLate()

        if (chat.isAfterHold) {
          chat.isAfterHold = false
          await record($, chat, { event: 'sent_same', via: 'enter' })
          stopIfLate()
        }

        rememberNow()

        return { send: isAsk ? { ...e, text: sent } : e }
      }

      const claudeLast = await lastClaude($)
      stopIfLate()
      const decision = decide(text, claudeLast, currentLevel())
      run.toRemember = { chat, decision, text }
      const isRejection = decision.role === 'vague_rejection'
      const memory = memoryOf(chat, decision, text)
      const view = toView(text, decision, usualOf(chat), memory)
      // Held only where Headroom's band has been drawn: a chat that never draws it
      // (a side chat, a surface without the band) would see its prompt vanish with no panel to say
      // why. There the prompt goes through, with the tip as a toast.
      const isUnseen = view !== null && !isBandSeen
      const wouldHold = view !== null && !(isRejection && chat.hasHeldRejection) && !isUnseen

      if (isSkip && wouldHold) {
        await closePanel($)
        stopIfLate()
        chat.isAfterHold = false
        await record($, chat, { event: 'skip', ...facts(decision) })
        stopIfLate()
        rememberNow()

        return { send: { ...e, text: sent } }
      }

      if (!wouldHold) {
        await closePanel($)
        stopIfLate()

        if (chat.isAfterHold) {
          // A different prompt after a hold: its score shows whether the hold helped.
          chat.isAfterHold = false
          await record($, chat, { event: 'sent_edited', verdict: decision.verdict, ...facts(decision) })
          stopIfLate()
        }

        const isTipped = (decision.verdict === 'nudge' || isUnseen) && decision.score !== undefined

        if (isTipped && decision.score !== undefined) {
          $.ui.toast(tipLine(decision.score, usualOf(chat), memory.recalled, memory.known, decision.level ?? null))
          await record($, chat, {
            event: 'tip',
            ...facts(decision),
            ...(memory.recalled.length === 0 ? {} : { recalled: memory.recalled }),
          })
          stopIfLate()
        } else if (isAsk) {
          // Asked for with "??": the score as a toast, whatever the prompt is. Shown only:
          // not logged, and what the chat remembers is decided by the coach's own reading.
          const asked = decision.role === 'task' && decision.score !== undefined ? decision : scoreAnyway(text, currentLevel())

          if (asked?.score !== undefined) {
            const known = memoryOf(chat, asked, text)
            $.ui.toast(tipLine(asked.score, usualOf(chat), known.recalled, known.known, asked.level ?? null))
          }
        }

        const isTopicChanged = rememberNow()
        const line = await nudge($, chat, decision, isTopicChanged, () => run.isLate)
        stopIfLate()

        if (line !== undefined) {
          // After the tip, if there was one: the tip says how to score better, the nudge how to spend less.
          $.ui.toast(line)
        }

        return { send: { ...e, text: sent } }
      }

      stopIfLate()
      run.held = { chat, key, isRejection, hadHeldRejection: chat.hasHeldRejection, isLogging: false, seq: ++chat.holdSeq }

      if (isRejection) {
        chat.hasHeldRejection = true
        chat.heldRejections.add(key)
      } else {
        rememberTask(key)
      }

      chat.isAfterHold = true
      holdChat = chat
      holdKey = key
      heldText = text
      heldSent = sent
      heldHasMedia = (e.attachments?.length ?? 0) > 0
      heldClaudeLast = claudeLast
      isHeldStale = false
      panelChat = chat
      isPanelOpen = true
      run.ownPanel = ++panelSeq
      // Claude has not answered a dropped prompt: what was just read stays current.
      live.chatId = chat.id === SHARED ? live.chatId : chat.id
      live.claudeLast = claudeLast
      live.isStale = false
      live.isUnknown = false
      await update($, heldView, () => view)

      if (run.isLate) {
        // The panel was drawn after the time ran out, so after it was taken away: take it away
        // again, or, if a newer prompt has opened its own panel since, draw that one back.
        if (!isPanelOpen) {
          void update($, heldView, () => null).catch(() => undefined)
        } else if (panelSeq !== run.ownPanel && panelChat !== undefined) {
          void redrawFor($, panelChat).catch(() => undefined)
        }

        throw LATE
      }

      $.ui.status(STATUS)
      run.held.isLogging = true
      await record($, chat, { event: 'hold', ...facts(decision) })
      stopIfLate()
      // Claude Code puts a dropped prompt back in the box itself. Filling it here as
      // well doubled the text, so the second Enter never matched.
      // A held task can carry a nudge too (for example /grill-me for a prompt with no plan).
      const held = isRejection ? undefined : await nudge($, chat, decision, isNewTopic(chat.topic, text), () => run.isLate)
      stopIfLate()
      const ms = (await $.clock.now()) - startedAt
      // Dropped, not sent: the chat remembers it when it is sent (Enter again, or an edit).
      run.toRemember = null

      return { drop: `${isRejection ? REJECTION_NOTE : HOLD_NOTE}${held === undefined ? '' : ` ${held}`} (checked in ${ms} ms)` }
    }

    // The Enter check fails open on a timeout. The check races a timer: when the
    // timer wins, the prompt goes through as it was typed, and a hold this check had started
    // is taken back. A refused timer is backed by a sleep (`within`); only when both are
    // refused is there no bound.
    let timer: { cancel: () => void } | undefined
    const late = new Promise<'late'>(resolve => {
      timer = within($, ENTER_BUDGET_MS, () => {
        run.isLate = true
        resolve('late')
      })
    })
    enterChecks++
    let outcome: Outcome | 'late'

    try {
      const checking = check()
      // Once the time is up nobody waits for the check: an error in it (LATE included) then has
      // nowhere to go.
      checking.catch(() => undefined)
      outcome = await Promise.race([checking, late])
    } catch {
      // A check that fails (a refused panel write, say) is treated as a late one: whatever hold
      // it had started is taken back, then the prompt goes through. Left alone, the chat would
      // keep a hold that never showed, and Send anyway could send the prompt a second time.
      run.isLate = true
      outcome = 'late'
    } finally {
      enterChecks--
      timer?.cancel()
    }

    if (outcome === 'late') {
      undoHold($, run, userText(plain(e).text))

      // A slash command goes on untouched; a prompt goes without its "!!" marker.
      return next(e.command !== undefined ? e : plain(e))
    }

    return 'drop' in outcome ? { drop: outcome.drop } : next(outcome.send)
    // Fail open: any error lets the prompt through (without its "!!" marker).
  }).catch(($, e, next) => next(plain(e)))

  // While typing, the keystroke is passed on first and the box returned as it is, at
  // once: the draft is scored afterwards, on a timer, so no key waits for a score.
  // With the panel open the panel's score follows the draft; otherwise a complex task
  // gets a live score on the status line. The event carries no surface: the score
  // shows wherever Claude Code raises it (the terminal; the desktop app does not
  // share drafts, so there the score comes at Enter).
  on('prompt.edit', async ($, e, next) => {
    const box = await next(e)

    try {
      scheduleDraft($, box.text)
    } catch {
      // Fail open: typing goes on without a score.
    }

    return box
  }).catch(($, e, next) => next(e))

  // The box changed without an edit: a recalled prompt, an undo, a clear.
  on('prompt.change', async ($, e, next) => {
    const result = await next(e)

    try {
      scheduleDraft($, e.text)
    } catch {
      // Fail open.
    }

    return result
  }).catch(($, e, next) => next(e))

  // Claude's last message changed: read it again before the next live score, and
  // take down a score that may now be wrong (a draft can turn into a reply).
  on('turn.complete', ($, e, next) => {
    if (e.agentId === undefined) {
      markStale()
      isHeldStale = true
      live.text = ''

      try {
        if (!isPanelOpen) {
          setLive($, undefined)
        }

        // An ingest may have rewritten the snapshot meanwhile: a stat, in the background.
        checkSnapshot($)
      } catch {
        // Fail open.
      }
    }

    return next(e)
  })

  // A chat starts: look at the snapshot in the background, so the first prompt can
  // already name the user's usual missing points. Never waited for.
  on('session.start', ($, e, next) => {
    tourOnStart($, e.surface !== null)

    if (e.surface === null) {
      isBandSeen = false
    }

    try {
      checkSnapshot($)
      // The person's level, read once per chat into memory: never waited for, and
      // null (as before levels) until it lands or when it cannot be read.
      void loadLevel($).catch(() => {})
      // Where the chat runs, in the background, so its first prompt can already say.
      void sessionId($)
        .then(id => {
          if (id !== undefined) {
            chatFor($, id)
          }
        })
        .catch(() => {})
    } catch {
      // Fail open.
    }

    return next(e)
  })

  // A chat ends (/clear, a resume, an exit): its panel and live score go with it,
  // so a held prompt never shows in the next chat. Held task prompts stay remembered
  // for every chat; the chat's own rejection hold and log stay, by chat id.
  on('session.end', async ($, e, next) => {
    try {
      // The waiting draft first: a panel that cannot close must not leave it to be
      // scored after the chat has ended.
      clearLive($)
      await closePanel($)
    } catch {
      // Fail open.
    }

    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    // This chat draws the band, so a held prompt's panel can be seen here.
    isBandSeen = true

    if (e.props.hasSurvey) {
      tourHidden()

      return next(e)
    }

    const view = await read($, heldView)
    const isOpen = await read($, openView)
    const onToggle = async () => {
      await update($, openView, open => !open)
    }
    // The Headroom title's own click opens the platform: it runs the
    // `headroom` command, which starts the app if needed and opens it in the browser
    // (that code is Python's, in src/headroom/platform/). The strip and panel stay as
    // they are. Not on the Enter path; a failure only says so. With the mod on its own (no
    // Headroom app) the command cannot start: the toast says the mod still works.
    const onOpen = async () => {
      let message: string | undefined

      try {
        const { exitCode } = await $.process.run(['headroom'], { timeoutMs: 30_000 })
        message = exitCode === 0 ? undefined : 'Headroom did not open. Run headroom in a terminal.'
      } catch {
        message = "The Headroom app isn't installed or didn't start. The mod works on its own."
      }

      try {
        if (message !== undefined) {
          $.ui.toast(message)
        }
      } catch {
        // A refused toast: the click just does nothing.
      }
    }

    // The idle line's Score button: scores what is in the box now, whatever it is. Never on
    // the Enter path; a failure only says so.
    const onScore = async () => {
      let isScored = false

      try {
        isScored = await scoreBox($)
      } catch {
        // Fail open: no score.
      }

      try {
        if (!isScored) {
          $.ui.toast(NOTHING_TO_SCORE)
        }
      } catch {
        // A refused toast: the click just does nothing.
      }
    }

    if (view === null) {
      const strip = await read($, liveView)

      if (strip === null) {
        // The tour, while it shows: only when nothing of the person's own is there to draw.
        // A held prompt's panel and a draft's live score (shown while typing) come first.
        const tour = await drawTour($, e).catch(() => undefined)

        if (tour !== undefined) {
          return tour
        }

        // Otherwise the idle line, so every chat shows Headroom from the start;
        // nothing when there is no row to draw it in.
        if (e.props.maxRows < 1) {
          return next(e)
        }

        const ui = $.ui.resolve(e)

        return e.surface === 'terminal'
          ? IdleTerminal(ui, { columns: e.props.bodyColumns, onOpen, onScore })
          : IdleIde(ui, { onOpen, onScore })
      }

      tourHidden()

      const ui = $.ui.resolve(e)

      return e.surface === 'terminal'
        ? LiveStripTerminal(ui, { view: strip, isOpen, columns: e.props.bodyColumns, onToggle, onOpen })
        : LiveStripIde(ui, { view: strip, isOpen, onToggle, onOpen })
    }

    tourHidden()
    const ui = $.ui.resolve(e)

    if (e.surface === 'terminal') {
      return HeldPanelTerminal(ui, { view, columns: e.props.bodyColumns, maxRows: e.props.maxRows, isOpen, onToggle, onOpen })
    }

    return HeldPanelIde(ui, {
      view,
      isOpen,
      onToggle,
      onOpen,
      onEdit: async () => {
        const chat = panelChat
        await closePanel($)

        if (chat !== undefined) {
          await record($, chat, { event: 'dismiss' })
        }
      },
      onSend: async () => {
        const chat = panelChat

        if (!isPanelOpen || chat === undefined || heldSent === '' || enterChecks > 0) {
          return
        }

        if (heldHasMedia) {
          $.ui.toast(MEDIA_NOTE)

          return
        }

        // All the send needs, read before the first wait: the send waits for Claude to be free,
        // and a newer hold may come meanwhile. The hold is answered now, so an Enter meanwhile
        // is not logged against it. closePanel turns the panel off at once, so a second press
        // finds nothing to send.
        const held: Held = { chat, text: heldText, sent: heldSent, claudeLast: heldClaudeLast }
        const seq = chat.holdSeq
        const key = chat === holdChat ? holdKey : undefined
        const wasAfterHold = chat.isAfterHold
        chat.isAfterHold = false
        await closePanel($)
        // The box, where the app shares it with mods (the terminal does; the desktop app sends mods
        // no drafts and is expected to read as empty). Text typed there after the hold goes instead of the held
        // prompt, cleaned as Enter would: without a trailing "!!", and never a slash command or a
        // bash line. Otherwise the held prompt goes as it came, blocks the app added included.
        const box = await boxText($)
        const typed = plain({ text: box }).text
        const isFromBox =
          typed.trim() !== '' && !SKIPPED_AT_ENTER.test(typed.trimStart()) && userText(typed) !== userText(held.sent)
        const sent = isFromBox ? typed : held.sent
        const text = userText(sent)
        const decision = decide(text, held.claudeLast, currentLevel())
        // As the person's own words (asUser): without it Claude reads "The headroom plugin
        // sent a message: ..." in front of the prompt.
        const isSent = await $.prompt
          .submit({ text: sent, asUser: true, consent: SEND_ANYWAY_CONSENT })
          .then(result => result.drop === undefined)
          .catch(() => false)
        const isSameHold = chat.holdSeq === seq

        if (!isSent) {
          // Nothing went. If no newer hold came meanwhile, the hold is unanswered again and its
          // panel comes back, so the prompt is never lost.
          if (isSameHold) {
            chat.isAfterHold = wasAfterHold

            if (!isPanelOpen) {
              await reopenPanel($, held)
            }
          }

          $.ui.toast(NOT_SENT_NOTE)

          return
        }

        // The prompt after a nudge, like any typed one: it can accept or use up the nudge.
        await trackNudge($, chat, text)

        if (isFromBox && (await boxText($)) === box) {
          // Sent from here, so the box would keep it: emptied, as Enter would have, unless
          // something else was typed there while the send waited.
          await $.prompt.fill({ text: '', mode: 'replace' }).catch(() => undefined)
        }

        if (wasAfterHold) {
          if (hash(text) === key) {
            await record($, chat, { event: 'sent_same', via: 'button' })
          } else {
            await record($, chat, { event: 'sent_edited', via: 'button', verdict: decision.verdict, ...facts(decision) })
          }
        }

        rememberSent(chat, decision, text)
      },
    })
  })
}
