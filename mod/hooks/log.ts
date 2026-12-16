// The mod's hold log: what Headroom did at Enter and what the person did next.
// One file per chat, so two chats never overwrite each other. Counts and scores
// only: no prompt text is ever written. Python reads these files
// (src/headroom/analytics/holds.py) to show which holds helped.

import type { Decision } from './gate'
import { RULES } from './rules.generated'

/** Inside the data folder (datadir.ts); Python's analytics/holds.py LOG_DIR. */
export const LOG_DIR = 'mod-log'
export const MAX_ENTRIES = 500
/** The most of a log file read back, in bytes. 500 entries the mod writes come to about 150 KB, so
 *  only a file the mod did not write this way is bigger (and a read of the whole file is refused
 *  over 4 MiB). */
export const MAX_LOG_BYTES = 1024 * 1024

export type LogEvent =
  // A weak prompt was held and the panel shown.
  | 'hold'
  // A 3-4 point prompt was sent with a one-line tip.
  | 'tip'
  // After a hold: the same prompt was sent unchanged (Enter again or the button).
  | 'sent_same'
  // After a hold: a different prompt was sent. Its score says whether the hold helped.
  | 'sent_edited'
  // A trailing "!!" skipped a hold that would have happened.
  | 'skip'
  // "Edit" was pressed on the panel (desktop app and VS Code).
  | 'dismiss'
  // Token Optimizer: a nudge was decided (shown, or held back for measurement), then what the person
  // did in their next two prompts. Names and counts only (hooks/optimizer.ts).
  | 'nudge'
  | 'nudge_accepted'
  | 'nudge_ignored'

export type LogEntry = {
  /** When, in UTC. */
  t: string
  session: string
  event: LogEvent
  kind?: 'task' | 'rejection'
  score10?: number
  met?: number
  /** Up to 3 missing points, most important first. */
  missing?: string[]
  /** The rules version that scored it (rules.json), so scores from older rules are never mixed
   *  with newer ones. Absent in entries written before version 5. */
  rules_version?: number
  /** The person's level when it was scored (1 just starting to 4 expert); absent when
   *  not answered. `score10` stays the prompt's own, unweighted, so people stay comparable. */
  level?: 1 | 2 | 3 | 4
  /** For nudge events: the catalog entry and its skill; false when held back for measurement. */
  nudge_id?: string
  skill?: string
  shown?: boolean
  /** For a tip: missing points given earlier in this chat (names only, never their words). */
  recalled?: string[]
  /** For sent_edited: what the mod decided about the new prompt (absent when the time ran out before it was scored). */
  verdict?: string
  /** For sent_same and sent_edited: 'enter', 'button', or 'timeout' when the Enter check ran out of time. */
  via?: 'enter' | 'button' | 'timeout'
}

/** The parts of a decision that are safe to log: numbers and point names only. `score10` is the
 *  prompt's own score, never the one weighted for the level; the level is logged beside it. */
export const facts = (
  decision: Decision,
): Pick<LogEntry, 'kind' | 'score10' | 'met' | 'missing' | 'rules_version' | 'level'> =>
  decision.score === undefined
    ? { kind: decision.role === 'vague_rejection' ? 'rejection' : 'task' }
    : {
        kind: 'task',
        score10: decision.score.score10,
        met: decision.score.met,
        missing: decision.score.missing.slice(0, 3),
        rules_version: RULES.version,
        ...(decision.level === undefined ? {} : { level: decision.level }),
      }

export const logPath = (data: string, session: string): string =>
  `${data.replace(/[\\/]+$/, '')}/${LOG_DIR}/${session.replace(/[^A-Za-z0-9_-]/g, '_')}.jsonl`

/** A file written by `serialize`, read back: a line that is not an entry is left out. */
export const parse = (text: string): LogEntry[] =>
  text
    .split('\n')
    .flatMap(line => {
      try {
        const entry: unknown = JSON.parse(line)

        return typeof entry === 'object' && entry !== null && typeof (entry as LogEntry).event === 'string'
          ? [entry as LogEntry]
          : []
      } catch {
        return []
      }
    })
    .slice(-MAX_ENTRIES)

/** The whole file: one JSON entry per line, newest last, oldest dropped past the cap. */
export const serialize = (entries: LogEntry[]): string =>
  entries
    .slice(-MAX_ENTRIES)
    .map(entry => JSON.stringify(entry))
    .join('\n') + '\n'
