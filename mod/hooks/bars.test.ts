// Scoring v5: bars of 0-5 per point, the graded score, and what memory fills in.
// The same labelled examples as Python's tests/test_rubric_bars.py (golden-cases.ts GRADED).

import { expect, test } from 'claude-code/testing'

import { toLiveView, toView } from '../components/view'
import { addLine, decide, liveLine, tipLine } from './gate'
import { GRADED } from './golden-cases'
import { facts } from './log'
import { knownBarsFor, knownFrom, recall, remember, rememberBars, shownScore } from './memory'
import { MAX_BARS, POINTS, score, score10Of } from './rubric'
import { RULES } from './rules.generated'

test("the website prompts get their graded score, bars and verdict", () => {
  for (const c of GRADED) {
    const s = score(c.prompt)
    const bars = Object.fromEntries(POINTS.map(p => [p, s.points[p].bars]))
    const inRange = s.score10 >= c.scoreMin && s.score10 <= c.scoreMax

    expect(`${c.id}: ${inRange ? 'in range' : `${s.score10} ${JSON.stringify(bars)}`}`).toBe(`${c.id}: in range`)
    expect(`${c.id}: ${POINTS.filter(p => s.points[p].bars > 0).join(',')}`).toBe(`${c.id}: ${c.covered.join(',')}`)

    for (const [point, most] of Object.entries(c.barsMax)) {
      expect(`${c.id} ${point}: ${(bars[point] ?? 0) <= most}`).toBe(`${c.id} ${point}: true`)
    }

    expect(s.covered).toBe(c.covered.length)
    expect(`${c.id}: ${decide(c.prompt).verdict}`).toBe(`${c.id}: ${c.verdict}`)
    // The labelled negatives keep version 4's points: a trigger rule never adds one there.
    expect(`${c.id}: ${POINTS.filter(p => s.points[p].met).join(',')}`).toBe(`${c.id}: ${c.met.join(',')}`)
  }
})

test('the score is mostly coverage and a little depth: 10 x (0.8 x covered/7 + 0.2 x bars/35)', () => {
  expect(MAX_BARS).toBe(5)
  expect(score10Of({})).toBe(0)
  expect(score10Of({ goal: 1 })).toBe(1.2)
  expect(score10Of({ goal: 2 })).toBe(1.3)
  expect(score10Of({ goal: 1, where: 1, context: 1 })).toBe(3.6)
  expect(score10Of(Object.fromEntries(POINTS.map(p => [p, 1])))).toBe(8.4)
  expect(score10Of(Object.fromEntries(POINTS.map(p => [p, 5])))).toBe(10)
  expect(score10Of({ goal: 9, where: -2 })).toBe(score10Of({ goal: 5 }))
})

test('a bare request keeps its verdict but has no Goal bar', () => {
  for (const text of ['I want to build a Website', "Let's make a web page.", 'build an app']) {
    const s = score(text)
    expect(s.points.goal.met).toBe(true)
    expect(s.points.goal.bars).toBe(0)
    expect(s.score10).toBe(0)
    expect(decide(text).verdict).toBe('hold')
    // One meaning for the user: Goal is still to say, named first, row unlit.
    expect(s.missing[0]).toBe('goal')
    expect(addLine(s)).toMatch(/^goal \(/)
    expect(liveLine(decide(text))).toMatch(/^0\/10 · add: goal, /)
    const row = toLiveView(decide(text), undefined, [], undefined, undefined, undefined)?.rows.find(r => r.label === 'Goal')
    expect(row?.isMet).toBe(false)
    expect(row?.bars).toBe(0)
  }
})

test('a mod log entry says which rules scored it, so old scores are never mixed with new ones', () => {
  expect(facts(decide("Let's make a web page for the bakery"))).toEqual({
    kind: 'task',
    score10: 1.2,
    met: 1,
    missing: ['where', 'done', 'context'],
    rules_version: RULES.version,
  })
  expect(facts(decide('no, not like that', 'Done.'))).toEqual({ kind: 'rejection' })
})

// A complex task giving where, context and constraints, then a follow-up giving none.
const FIRST =
  'Build a menu page in src/menu/page.tsx for the bakery, because customers keep phoning to ask; keep the current colours and add no new packages'
const FOLLOW_UP = "Let's make a web page for the bakery"

test('memory fills bars, counts in the shown score, and is kept apart from the prompt\'s own bars', () => {
  const first = score(FIRST)
  const chat = rememberBars({}, first)
  expect(Object.keys(chat).sort()).toEqual(['constraints', 'context', 'where'])
  expect(chat.where).toBe(first.points.where.bars)

  const next = score(FOLLOW_UP)
  const known = knownFrom(chat)
  const filled = knownBarsFor(next, known)
  expect(filled.where).toBe(first.points.where.bars)
  expect(filled.goal).toBe(0)
  expect(shownScore(next, known)).toBeGreaterThan(next.score10)
  expect(shownScore(next, {})).toBe(next.score10)
  expect(shownScore(next)).toBe(next.score10)

  // A later prompt with fewer details keeps the most the chat gave; a new topic starts afresh.
  expect(rememberBars(chat, next)).toEqual(chat)
  // Project or profile facts (none gathered yet) merge in by the most bars per point.
  expect(knownFrom(chat, { done: 2, where: 1 }, undefined)).toEqual({ ...chat, done: 2 })

  // The rows carry the prompt's own bars and what memory adds; the score shown includes both.
  const memory = { recalled: recall(remember({}, first), next), chat: remember({}, first), place: undefined, yours: undefined, known }
  const view = toView(FOLLOW_UP, decide(FOLLOW_UP), undefined, memory)
  expect(view?.score).toBe(String(shownScore(next, known)))
  const where = view?.rows.find(r => r.label === 'Where')
  expect(where?.bars).toBe(0)
  expect(where?.knownBars).toBe(first.points.where.bars)
  expect(where?.isRecalled).toBe(true)
  const goal = view?.rows.find(r => r.label === 'Goal')
  expect(goal?.bars).toBe(next.points.goal.bars)
  expect(goal?.knownBars).toBe(0)
  expect(view?.rows.every(r => r.bars + r.knownBars <= MAX_BARS)).toBe(true)

  // A point memory filled is not asked for again.
  expect(addLine(next, undefined, memory.recalled)).not.toMatch(/^where/)
  expect(liveLine(decide(FOLLOW_UP), undefined, memory.recalled, known)).toMatch(new RegExp(`^${shownScore(next, known)}/10`))
  expect(tipLine(next, undefined, memory.recalled, known)).toMatch(new RegExp(`^${shownScore(next, known)}/10`))

  const live = toLiveView(decide(FOLLOW_UP), undefined, memory.recalled, memory.chat, undefined, undefined, known)
  expect(live?.score).toBe(view?.score)
  expect(live?.rows).toEqual(view?.rows)

  // The verdict is the prompt's own, whatever memory knows.
  expect(decide(FOLLOW_UP).verdict).toBe('hold')
})

test('rows without memory: own bars only, and a covered point is a met one', () => {
  for (const c of GRADED) {
    const d = decide(c.prompt)
    const view = toLiveView(d, undefined, [], undefined, undefined, undefined)
    const s = score(c.prompt)

    expect(view?.rows.map(r => r.bars)).toEqual(POINTS.map(p => s.points[p].bars))
    expect(view?.rows.every(r => r.knownBars === 0)).toBe(true)
    expect(view?.rows.map(r => r.isMet)).toEqual(POINTS.map(p => s.points[p].bars > 0))
    expect(view?.score).toBe(String(s.score10))
  }
})
