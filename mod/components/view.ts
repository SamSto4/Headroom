// What the held-prompt panel shows, built once from a decision so the terminal
// and IDE panels always agree. Pure: no drawing here.

import type { ElementTable } from 'claude-code'

import { addLine, endGoalQuestion, liveLine } from '../hooks/gate'
import type { Decision } from '../hooks/gate'
import { filledBy, knownBarsFor, shownScore, stillMissing } from '../hooks/memory'
import type { ChatMemory, KnownBars, Place } from '../hooks/memory'
import { exampleFor, HINTS, LABELS, levelRule, POINTS } from '../hooks/rubric'
import type { Point, Score } from '../hooks/rubric'
import type { HeldView, Known, LiveView, Row } from '../types'

/** The three elements a panel draws with, as `$.ui.resolve(e)` hands them out. */
export type Ui = Pick<ElementTable<'terminal'>, 'Box' | 'Text' | 'Button'>

export type { HeldView, Known, LiveView, Row }

const QUOTE_MAX = 120

const quote = (text: string): string => {
  const flat = text.trim().replace(/\s+/g, ' ')

  return flat.length > QUOTE_MAX ? `${flat.slice(0, QUOTE_MAX - 1)}…` : flat
}

/** `usual`: the points this user usually misses (the snapshot), named first in `add` and
 *  `question`. The rows, the score and whether to hold never change with it. `memory.known`:
 *  bars memory and project info give (scoring v5), drawn lighter and counted in the score. */
export const toView = (
  prompt: string,
  decision: Decision,
  usual?: readonly Point[],
  memory?: {
    recalled: readonly Point[]
    chat: ChatMemory | undefined
    place: Place | undefined
    yours: readonly Point[] | undefined
    known?: KnownBars
  },
): HeldView | null => {
  if (decision.verdict !== 'hold') {
    return null
  }

  if (decision.score === undefined) {
    return {
      kind: 'rejection',
      prompt: quote(prompt),
      score: '',
      rows: [],
      add: 'what is wrong, or what you want instead',
      question: 'What should change?',
      fullPrompt: prompt.trim(),
      scoreNote: '',
      known: memory === undefined ? [] : knownLines(memory.chat, memory.place, memory.yours),
    }
  }

  const result = decision.score
  const level = decision.level ?? null
  const known = memory?.known ?? {}
  const recalled = notAsked(result, memory?.recalled ?? [], known)
  const withMemory = shownScore(result, known)

  return {
    kind: 'task',
    prompt: quote(prompt),
    score: String(shownScore(result, known, level)),
    rows: POINTS.map(p => rowFor(result, p, recalled, memory?.chat, known, levelRule(level).examples)),
    add: addLine(result, usual, recalled, level),
    question: endGoalQuestion(result, usual),
    fullPrompt: prompt.trim(),
    scoreNote: noteFor(result.score10, withMemory, recalled),
    known: memory === undefined ? [] : knownLines(memory.chat, memory.place, memory.yours),
  }
}

/** The recalled points plus those memory fills: neither is asked for again (scoring v5). */
const notAsked = (result: Score, recalled: readonly Point[], known: KnownBars): Point[] => [
  ...new Set([...recalled, ...filledBy(result, known)]),
]

/** A number from the prompt's own words, so a missing row's GOOD example varies from prompt to
 *  prompt but is the same each time for one prompt (and the same in the panel and the live view,
 *  which both have the score, not always the text). FNV-1a over every point's matches. */
const seedOf = (result: Score): number => {
  let h = 0x811c9dc5

  for (const ch of POINTS.map(p => result.points[p].matches.join('\u0001')).join('\u0002')) {
    h = Math.imul(h ^ ch.charCodeAt(0), 0x01000193) >>> 0
  }

  return h
}

/** One rubric row: covered (with its words), given earlier in this chat or known from memory,
 *  or missing (with the hint and one of the GOOD examples, `good`, unless the person's level
 *  says no examples: experts). `bars`: the prompt's own (scoring v5); `knownBars`:
 *  what memory adds. A point is drawn as met when the prompt gives it at least one bar, so a
 *  bare request ("build a website") shows Goal as still to say. */
const rowFor = (
  result: Score,
  p: Point,
  recalled: readonly Point[],
  chat: ChatMemory | undefined,
  known: KnownBars,
  hasExamples: boolean,
): Row => {
  const isRecalled = recalled.includes(p)
  const point = result.points[p]
  const isMet = point.bars > 0

  return {
    label: LABELS[p],
    isMet,
    ...(isRecalled ? { isRecalled } : {}),
    ...(isMet || isRecalled || !hasExamples ? {} : { good: exampleFor(p, seedOf(result)) }),
    text: isMet
      ? `found "${point.evidence}"`
      : isRecalled
        ? chat?.[p] !== undefined
          ? `from earlier in this chat: "${chat[p]}"`
          : 'known from your project or past chats'
        : HINTS[p],
    bars: point.bars,
    knownBars: knownBarsFor(result, known)[p],
  }
}

/** `base`: the prompt's own score; `shown`: with what memory knows, before the level's weight,
 *  so the note never counts the level as something Headroom knows. */
const noteFor = (base: number, shown: number, recalled: readonly Point[]): string =>
  shown > base
    ? `${base} from this prompt + ${Math.round((shown - base) * 10) / 10} from what Headroom knows (lighter bars)`
    : recalled.length === 0
      ? ''
      : 'points from earlier in this chat are not asked for again'

const names = (points: readonly Point[]): string => {
  const words = points.map(p => LABELS[p].toLowerCase())

  return words.length <= 1 ? (words[0] ?? '') : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`
}

/** What the coach knows beyond this prompt, one line per source. */
export const knownLines = (memory: ChatMemory | undefined, place: Place | undefined, yours: readonly Point[] | undefined): Known[] => {
  const out: Known[] = []
  out.push({
    label: 'You',
    text:
      yours !== undefined && yours.length > 0
        ? `you usually miss ${names(yours.slice(0, 2))}`
        : 'too few past prompts yet to know your habits',
  })

  const name = place?.name
  const project = place?.project

  if (name !== undefined) {
    out.push({
      label: 'This project',
      text:
        project?.enoughData === true && project.weakest.length > 0
          ? `in ${name} you usually miss ${names(project.weakest.slice(0, 2))}`
          : project !== undefined
            ? `${name}: ${project.tasks} past ${project.tasks === 1 ? 'task' : 'tasks'}, too few to tell`
            : `${name}: no past prompts here yet`,
    })
  }

  const given = POINTS.filter(p => memory?.[p] !== undefined)
  out.push({
    label: 'This chat',
    text:
      given.length > 0
        ? `you gave ${given.map(p => `${LABELS[p].toLowerCase()} ("${memory?.[p]}")`).join(', ')}`
        : 'nothing carried over yet: the place, background and limits you give are remembered',
  })

  if (name !== undefined) {
    out.push({ label: 'Where you are', text: place?.branch === undefined ? name : `${name}, branch ${place.branch}` })
  }

  return out
}

/** The live view for a draft: undefined for anything that gets no live score. `known`: bars
 *  memory and project info give (scoring v5), drawn lighter and counted in the score. */
export const toLiveView = (
  decision: Decision,
  usual: readonly Point[] | undefined,
  recalledHere: readonly Point[],
  memory: ChatMemory | undefined,
  place: Place | undefined,
  yours: readonly Point[] | undefined,
  known: KnownBars = {},
): LiveView | undefined => {
  const line = liveLine(decision, usual, recalledHere, known)
  const result = decision.score

  if (line === undefined || result === undefined) {
    return undefined
  }

  const level = decision.level ?? null
  const recalled = notAsked(result, recalledHere, known)
  const withMemory = shownScore(result, known)

  return {
    line,
    score: String(shownScore(result, known, level)),
    scoreNote: noteFor(result.score10, withMemory, recalled),
    rows: POINTS.map(p => rowFor(result, p, recalled, memory, known, levelRule(level).examples)),
    add: stillMissing(result, recalled).length === 0 ? '' : addLine(result, usual, recalled, level),
    question: endGoalQuestion(result, usual),
    known: knownLines(memory, place, yours),
  }
}
