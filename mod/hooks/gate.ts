// What to do with a typed prompt at Enter (docs/rubric.md).
// Pure: no files, no clock, so every rule is unit-tested without Claude Code.

import { userText } from './clean'
import { BUILD_VERBS, LABELS, namedHints, levelRule, VAGUE_VERBS, normalize, paths, requests, rule, score, words } from './rubric'
import type { Point, Score } from './rubric'
import { filledBy, shownScore } from './memory'
import type { KnownBars } from './memory'
import type { Level } from './profile'
import { RULES } from './rules.generated'

/** bypass: not scored. pass: a small task, scored, never held. hold / nudge / silent: a complex task. */
export type Verdict = 'bypass' | 'pass' | 'hold' | 'nudge' | 'silent'

export type Role = 'empty' | 'reply' | 'vague_rejection' | 'quick_ask' | 'task'

export type Decision = {
  verdict: Verdict
  role: Role
  reason: string
  /** Present for tasks only. */
  score?: Score
  /** The person's level it was decided for: scored tasks only; absent when not answered. */
  level?: Level
}

// A reply that rejects Claude's work. Placeholder list until the mod matches labelled
// examples (no fixed word list in the finished mod).
const REJECTION = rule('rejection')

const PLAIN_NO = rule('plain_no')

const LEADING_NO = rule('leading_no')

const ENDS_WITH_QUESTION = rule('ends_with_question')

const QUESTION_START = rule('question_start')

const POLITE_REQUEST = rule('polite_request')

const COMPLEX_WORDS = RULES.limits.complex_words
const SHORT_REJECTION = RULES.limits.short_rejection_words
const QUIET_FROM = RULES.limits.quiet_from

/** True when Claude's last message asks the user something. */
export const asksQuestion = (claudeLast: string | undefined): boolean =>
  claudeLast !== undefined && ENDS_WITH_QUESTION.test(claudeLast.trim())

const isBuild = (text: string): boolean => requests(text, [BUILD_VERBS]).length > 0 || VAGUE_VERBS.test(text)

/** A complex task: long, or a build request, or about two or more files. */
export const isComplex = (raw: string): boolean => {
  const text = normalize(raw)

  return words(text) >= COMPLEX_WORDS || isBuild(text) || paths(text).length >= 2
}

/** `level`: the person's level (null: not answered), which sets how few points are held
 *  (rules.json "levels"); the decision carries it for the number and the tip. */
export const decide = (text: string, claudeLast?: string, level: Level | null = null): Decision => {
  // Only the user's words count: blocks the app adds to a prompt are not scored. Both engines
  // score one text form (normalize), so curly quotes and odd spaces count like plain ones.
  const prompt = userText(normalize(text))
  const hasClaude = claudeLast !== undefined && claudeLast.trim() !== ''

  if (prompt === '') {
    return { verdict: 'bypass', role: 'empty', reason: 'empty' }
  }

  if (asksQuestion(claudeLast)) {
    // "no" answers the question; "no, not like that" rejects the work behind it.
    const afterNo = prompt.replace(LEADING_NO, '')
    const isRejection =
      afterNo !== '' && REJECTION.test(afterNo) && !PLAIN_NO.test(afterNo) && words(prompt) < SHORT_REJECTION

    return isRejection
      ? { verdict: 'hold', role: 'vague_rejection', reason: 'rejects the work without saying what to change' }
      : { verdict: 'bypass', role: 'reply', reason: 'answers Claude' }
  }

  if (hasClaude && REJECTION.test(prompt)) {
    return words(prompt) < SHORT_REJECTION
      ? { verdict: 'hold', role: 'vague_rejection', reason: 'rejects the work without saying what to change' }
      : { verdict: 'bypass', role: 'reply', reason: 'rejection that says what to change' }
  }

  const isAsk = QUESTION_START.test(prompt) && !(POLITE_REQUEST.test(prompt) && isBuild(prompt))

  if (isAsk) {
    return { verdict: 'bypass', role: 'quick_ask', reason: 'a question, not a task' }
  }

  const result = score(prompt)
  const leveled = level === null ? {} : { level }

  if (!isComplex(prompt)) {
    // A short message after Claude's turn with nothing to build is a reply.
    return result.points.goal.met
      ? { verdict: 'pass', role: 'task', reason: 'small task', score: result, ...leveled }
      : { verdict: 'bypass', role: 'reply', reason: 'no task in it' }
  }

  const reason = `complex task, ${result.met} of 7 points`

  if (result.met < levelRule(level).hold_below) {
    return { verdict: 'hold', role: 'task', reason, score: result, ...leveled }
  }

  return result.met < QUIET_FROM
    ? { verdict: 'nudge', role: 'task', reason, score: result, ...leveled }
    : { verdict: 'silent', role: 'task', reason, score: result, ...leveled }
}

/** A prompt scored because the person asked (the strip's Score button, a trailing "??"),
 *  whatever it is: a question, a reply, a small task. It is shaped as a task so it can be
 *  shown like one, and it is for showing only: never held, never logged, never remembered.
 *  Undefined for an empty prompt. `decide` is not involved and does not change. */
export const scoreAnyway = (text: string, level: Level | null = null): Decision | undefined => {
  const prompt = userText(normalize(text))

  if (prompt === '') {
    return undefined
  }

  return { verdict: 'silent', role: 'task', reason: 'scored on request', score: score(prompt), ...(level === null ? {} : { level }) }
}

/** A small stable hash, so held prompts are remembered without their text. */
export const hash = (text: string): string => {
  let h = 5381

  for (const ch of text.trim().toLowerCase()) {
    h = ((h << 5) + h + ch.codePointAt(0)!) | 0
  }

  return String(h >>> 0)
}

const END_GOAL = RULES.end_goal as Record<Point, string>

/**
 * The missing points in the order to name them. `usual`: the points this user usually
 * misses, most missed first (the snapshot's `weakest`). Missing points in `usual` come
 * first, in its order, then the rest in rubric priority; names not missing or repeated
 * are ignored. No `usual` (or an empty one): `result.missing`, as before snapshots.
 * Display only: the score, `result.missing` and the verdict never change.
 */
export const orderMissing = (result: Score, usual?: readonly Point[]): Point[] => {
  if (usual === undefined || usual.length === 0) {
    return [...result.missing]
  }

  const first = [...new Set(usual.filter(p => result.missing.includes(p)))]

  return [...first, ...result.missing.filter(p => !first.includes(p))]
}

/** The one or two missing points to name, most useful first (the user's usual ones first).
 *  `recalled`: points given earlier in this chat, which are not asked for again. */
export const topMissing = (result: Score, usual?: readonly Point[], recalled: readonly Point[] = []): Point[] =>
  orderMissing(result, usual)
    .filter(p => !recalled.includes(p))
    .slice(0, 2)

/** "Add: where (which file, folder or page?) and ...". An expert's (short_tip):
 *  "where and finished product", without the hints. */
export const addLine = (result: Score, usual?: readonly Point[], recalled: readonly Point[] = [], level: Level | null = null): string => {
  const isShort = levelRule(level).short_tip

  const top = topMissing(result, usual, recalled)

  if (isShort) {
    return top.map(p => LABELS[p].toLowerCase()).join(' and ')
  }

  const hints = namedHints(top, result)

  return top.map((p, i) => `${LABELS[p].toLowerCase()} (${hints[i]!.replace(/\?$/, '')})`).join(' and ')
}

/** About the user's most-missed point when this prompt misses it too; otherwise about
 *  the finished product (or the first missing point). */
export const endGoalQuestion = (result: Score, usual?: readonly Point[]): string => {
  const habit = usual?.find(p => result.missing.includes(p))
  const point = habit ?? (result.missing.includes('done') ? 'done' : (result.missing[0] ?? 'done'))

  return END_GOAL[point]
}

/** `recalled` plus the points memory fills (scoring v5): none of them is asked for again. */
const notAsked = (result: Score, recalled: readonly Point[], known: KnownBars): Point[] => [
  ...new Set([...recalled, ...filledBy(result, known)]),
]

/** The one-line tip for a prompt meeting 3 or 4 points (2 to 4 for a beginner). Claude Code
 *  draws a toast under the plugin's name, so the line does not say Headroom again.
 *  `known`: bars memory knows, which count in the score shown (scoring v5). `level`: the
 *  person's level, which weights the number and makes an expert's tip short. */
export const tipLine = (
  result: Score,
  usual?: readonly Point[],
  recalled: readonly Point[] = [],
  known: KnownBars = {},
  level: Level | null = null,
): string => {
  const skip = notAsked(result, recalled, known)
  const add = addLine(result, usual, skip, level)
  const score = shownScore(result, known, level)

  // Everything missing was given earlier in this chat: nothing left to suggest.
  return add === '' && skip.length > 0 ? `${score}/10.` : `${score}/10. Tip: add ${add}.`
}

/**
 * The status line shown while a complex task is typed: "2.9/10 · add: where, finished
 * product". Claude Code draws it after the plugin's name ("headroom: 2.9/10 · ..."), so
 * it does not say Headroom itself. Undefined for anything that is not a complex task
 * (bypass, pass).
 */
export const liveLine = (
  decision: Decision,
  usual?: readonly Point[],
  recalled: readonly Point[] = [],
  known: KnownBars = {},
): string | undefined => {
  const isComplexTask = decision.role === 'task' && decision.verdict !== 'pass' && decision.verdict !== 'bypass'

  if (!isComplexTask || decision.score === undefined) {
    return undefined
  }

  const missing = topMissing(decision.score, usual, notAsked(decision.score, recalled, known)).map(p => LABELS[p].toLowerCase())
  const score = shownScore(decision.score, known, decision.level ?? null)

  return missing.length === 0 ? `${score}/10` : `${score}/10 · add: ${missing.join(', ')}`
}

export const HOLD_NOTE = 'Headroom held this prompt. Press Enter again to send it as it is.'

export const REJECTION_NOTE =
  'Headroom held this reply: what should change? Say what is wrong or what you want instead. Press Enter again to send it as it is.'
