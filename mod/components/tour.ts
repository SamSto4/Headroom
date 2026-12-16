// The first-run tour's words and order: a made-up demo panel and the steps
// whose callouts point at its parts one after another. Pure: no drawing, no engine.
// The demo is synthetic: nobody's prompt, only the look of an opened panel.
//
// Before the demo, one question: how long the person has used A.I. and how
// good they are at it, one pick from four levels. The pick is saved (../hooks/profile.ts);
// moving on without one saves nothing.

import type { Level } from '../hooks/profile'
import { HINTS, LABELS, POINTS } from '../hooks/rubric'
import type { Point } from '../hooks/rubric'
import type { ShownRow } from './rows'

/** The part of the demo panel a step's callout points at. `rules` points at nothing. */
export type TourTarget = 'score' | 'bars' | 'evidence' | 'add' | 'toggle' | 'rules'

type Lines = readonly [string] | readonly [string, string]

/** A step: the question (its own card, no demo panel), or a callout on the demo panel. */
export type TourStep =
  | { target: 'question'; /** The question, in two short lines. */ lines: Lines }
  | { target: TourTarget; /** One or two short plain lines. */ lines: Lines }

/** The four answers to the question, in order: a short name and what it means. */
export const LEVELS: readonly { level: Level; name: string; detail: string }[] = [
  { level: 1, name: 'Just starting', detail: 'under 3 months, beginner' },
  { level: 2, name: 'Getting there', detail: 'a few months, some practice' },
  { level: 3, name: 'Comfortable', detail: 'about a year, confident' },
  { level: 4, name: 'Expert', detail: 'years, advanced' },
]

export const TOUR_STEPS: readonly TourStep[] = [
  // The question's words, cut in two so each line fits a narrow panel.
  { target: 'question', lines: ['Really quickly, how long have you used A.I.', 'and at what level is your proficiency?'] },
  { target: 'score', lines: ['The score: how many of the 7 points your prompt covers,', 'plus how detailed each one is.'] },
  { target: 'bars', lines: ['Each point fills up to 5 bars as you add detail.'] },
  { target: 'evidence', lines: ['These are the words Headroom found in your prompt.'] },
  { target: 'add', lines: ['What to add: the missing points that would help most.'] },
  { target: 'toggle', lines: ['More opens this detail.', 'Less folds it back so it stays small.'] },
  { target: 'rules', lines: ['Under 3 points: held once. 3-4: a tip. 5 or more: quiet.', 'Headroom never rewrites your prompt.'] },
]

/** "step 2 of 6", from the step's index. */
export const stepLabel = (index: number): string => `step ${index + 1} of ${TOUR_STEPS.length}`

/** The step after this one; null after the last (the tour is over). */
export const nextStep = (index: number): number | null => (index + 1 < TOUR_STEPS.length ? index + 1 : null)

/** A step number the tour can show: a whole number with a step behind it. */
export const isStep = (value: unknown): value is number =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0 && value < TOUR_STEPS.length

/** Whether this step is the question: the only one whose buttons and digit keys pick a level. */
export const isQuestion = (index: number): boolean => TOUR_STEPS[index]?.target === 'question'

/** The level a digit key picks ("1" to "4"); undefined for any other key. */
export const levelOfKey = (key: string): Level | undefined => LEVELS.find(l => String(l.level) === key)?.level

/**
 * What a key at the prompt does while the tour shows: the step to show next (null: over),
 * whether the tour takes the key from the prompt, and the level it picked, if it picked one.
 * Enter moves on only when the box is empty: with a draft in it, Enter is the draft's (it
 * sends). Escape ends the tour and still goes to the prompt: it may be stopping Claude
 * mid-turn, which the tour must never get in the way of. A digit 1 to 4 picks a level and
 * moves on, only on the question and only when the box is empty: anywhere else, and with a
 * draft in the box, a digit is typed into the prompt as always.
 */
export const afterKey = (step: number, key: string, isBoxEmpty: boolean): { step: number | null; isTaken: boolean; level?: Level } => {
  if (key === 'escape') {
    return { step: null, isTaken: false }
  }

  if (key === 'return' && isBoxEmpty) {
    return { step: nextStep(step), isTaken: true }
  }

  const level = isQuestion(step) && isBoxEmpty ? levelOfKey(key) : undefined

  if (level !== undefined) {
    return { step: nextStep(step), isTaken: true, level }
  }

  return { step, isTaken: false }
}

/** `text` in lines of `width` cells at most, broken between words (a longer word is cut). */
export const wrapWords = (text: string, width: number): string[] => {
  const out: string[] = []
  let line = ''

  for (const word of text.split(/\s+/).filter(w => w !== '')) {
    let rest = word

    if (line !== '' && line.length + 1 + rest.length <= width) {
      line = `${line} ${rest}`
      continue
    }

    if (line !== '') {
      out.push(line)
    }

    while (rest.length > width && width > 0) {
      out.push(rest.slice(0, width))
      rest = rest.slice(width)
    }

    line = rest
  }

  return line === '' ? out : [...out, line]
}

// The demo: Goal, Where and Context met, with the words "found"; the other four missing,
// each with its real hint. The bars show different amounts of detail, out of 5.
const FOUND: Partial<Record<Point, { words: string; bars: number }>> = {
  goal: { words: 'should be', bars: 4 },
  where: { words: 'like', bars: 2 },
  context: { words: 'must', bars: 3 },
}

const row = (p: Point): ShownRow => {
  const found = FOUND[p]

  return found === undefined
    ? { label: LABELS[p], isMet: false, bars: 0, text: HINTS[p] }
    : { label: LABELS[p], isMet: true, bars: found.bars, text: `found "${found.words}"` }
}

const named = (p: Point): string => `${LABELS[p].toLowerCase()} (${HINTS[p].replace(/\?$/, '')})`

export const TOUR_DEMO: { score: string; rows: readonly ShownRow[]; add: string; question: string } = {
  // 3 of 7 points, out of 10.
  score: '4.3',
  rows: POINTS.map(row),
  add: `${named('done')} and ${named('example')}`,
  question: 'How will you check it worked?',
}

/** What /headroom-tour answers in the transcript. */
export const TOUR_NOTE =
  'The Headroom tour is above the prompt box: press ⏎ Next to step through it. Skip passes the question, and after that closes the tour.'
