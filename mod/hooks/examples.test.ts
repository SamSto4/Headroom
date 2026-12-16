// The labelled examples: 5 GOOD, 5 ALRIGHT and 5 BAD sentences for each point, scored
// on their own for their point. The same file and rules as Python's tests/test_rubric_examples.py
// (golden-cases.ts EXAMPLES): BAD meets nothing, ALRIGHT gets 1-2 bars, GOOD at least 2 and more
// than ALRIGHT on average.

import { expect, test } from 'claude-code/testing'

import { toLiveView, toView } from '../components/view'
import { decide } from './gate'
import { EXAMPLES } from './golden-cases'
import { exampleFor, POINTS, score } from './rubric'
import type { Point } from './rubric'
import { RULES } from './rules.generated'

// The same ids as KNOWN_MISSES in tests/test_rubric_examples.py, where each has its reason.
const KNOWN_MISSES = ['done-alright-4']

const barsOf = (c: { point: string; text: string }): number => score(c.text).points[c.point as Point].bars

test("each of the labelled examples gets its tier of bars", () => {
  expect(EXAMPLES.length).toBe(105)

  for (const c of EXAMPLES.filter(e => !KNOWN_MISSES.includes(e.id))) {
    const point = score(c.text).points[c.point as Point]
    const ok =
      c.tier === 'bad' ? !point.met && point.bars === 0 : c.tier === 'alright' ? point.met && point.bars >= 1 && point.bars <= 2 : point.met && point.bars >= 2

    expect(`${c.id}: ${ok ? 'ok' : `met ${point.met}, ${point.bars} bars`}`).toBe(`${c.id}: ok`)
  }

  expect(KNOWN_MISSES.every(id => EXAMPLES.some(e => e.id === id && e.tier !== 'bad'))).toBe(true)
})

test('GOOD beats ALRIGHT on average for every point', () => {
  for (const p of POINTS) {
    const mean = (tier: string): number => {
      const rows = EXAMPLES.filter(e => e.point === p && e.tier === tier)

      return rows.reduce((sum, e) => sum + barsOf(e), 0) / rows.length
    }

    expect(`${p}: ${mean('good') > mean('alright')}`).toBe(`${p}: true`)
  }
})

test('the rule file carries the examples, and exampleFor gives a GOOD one, wrapping around', () => {
  for (const p of POINTS) {
    for (const tier of ['good', 'alright', 'bad'] as const) {
      expect(RULES.examples[p]?.[tier]).toEqual(EXAMPLES.filter(e => e.point === p && e.tier === tier).map(e => e.text))
    }

    const good = RULES.examples[p]!.good
    expect(exampleFor(p)).toBe(good[0])
    expect(good.map((_, n) => exampleFor(p, n))).toEqual(good)
    expect(exampleFor(p, good.length + 1)).toBe(good[1])
    expect(exampleFor(p, -1)).toBe(good[good.length - 1])
  }
})

test("a missing point's row carries one GOOD example, picked from the prompt and stable", () => {
  const text = 'Make a dashboard that tracks monthly expenses and visualizes spending trends'
  const view = toView(text, decide(text))
  expect(view?.kind).toBe('task')

  for (const row of view?.rows ?? []) {
    const p = POINTS.find(q => RULES.labels[q] === row.label)!

    if (row.isMet) {
      expect(row.good).toBe(undefined)
    } else {
      expect(RULES.examples[p]!.good.includes(row.good ?? '')).toBe(true)
    }
  }

  // The same prompt gets the same examples, in the panel and in the live view.
  expect(toView(text, decide(text))?.rows).toEqual(view?.rows)
  expect(toLiveView(decide(text), undefined, [], undefined, undefined, undefined)?.rows).toEqual(view?.rows)
})
