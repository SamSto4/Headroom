// The bar beside each rubric point: 5 cells from `bars` and `knownBars` when a row has them,
// and the old full / half / empty bar when it does not.

import { expect, test } from 'claude-code/testing'

import { barCells, barText, ideBar, terminalBar } from './bars'

test('without bars a row is drawn as before: met full, recalled half, else empty', () => {
  expect(barText(terminalBar({ isMet: true }))).toBe('█████')
  expect(barText(terminalBar({ isMet: false, isRecalled: true }))).toBe('▒▒▒▒▒')
  expect(barText(terminalBar({ isMet: false }))).toBe('░░░░░')
  expect(barText(ideBar({ isMet: true }))).toBe('▬▬▬▬▬')
  expect(barText(ideBar({ isMet: false, isRecalled: true }))).toBe('▬▬▭▭▭')
  expect(barText(ideBar({ isMet: false }))).toBe('▭▭▭▭▭')
})

test('with bars a row draws 5 cells: filled, then known in a lighter shade, then empty', () => {
  expect(terminalBar({ isMet: true, bars: 2, knownBars: 1 })).toEqual({ filled: '██', known: '▒', empty: '░░' })
  expect(ideBar({ isMet: true, bars: 2, knownBars: 1 })).toEqual({ filled: '▬▬', known: '▬', empty: '▭▭' })
  expect(barText(terminalBar({ isMet: true, bars: 5 }))).toBe('█████')
  // bars wins over isMet and isRecalled: a met point with little detail is not drawn full.
  expect(barText(terminalBar({ isMet: true, bars: 1 }))).toBe('█░░░░')
  expect(barText(terminalBar({ isMet: false, isRecalled: true, bars: 0, knownBars: 3 }))).toBe('▒▒▒░░')
  expect(barText(ideBar({ isMet: false, bars: 0 }))).toBe('▭▭▭▭▭')
})

test('a bar is always 5 cells, whatever the numbers', () => {
  for (const row of [
    { isMet: true, bars: 9, knownBars: 9 },
    { isMet: true, bars: 4, knownBars: 4 },
    { isMet: false, bars: -2, knownBars: 7 },
    { isMet: false, bars: 2.7, knownBars: Number.NaN },
    { isMet: false, bars: Number.POSITIVE_INFINITY },
  ]) {
    expect([...barText(terminalBar(row))].length).toBe(5)
    expect([...barText(ideBar(row))].length).toBe(5)
  }

  expect(barCells({ isMet: true, bars: 4, knownBars: 4 })).toEqual({ filled: 4, known: 1, empty: 0 })
  expect(barCells({ isMet: true, bars: 2.7 })).toEqual({ filled: 2, known: 0, empty: 3 })
  expect(barCells({ isMet: true })).toBeUndefined()
})
