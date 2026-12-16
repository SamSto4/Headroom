// No scrolling until More: folded, the live strip and the held panel are one or
// two lines (the score, up to 2 missing points, a More button) at a fixed small height that
// nothing can make taller. More opens the full view: all 7 rows with bars, the words found,
// WHAT TO ADD and WHAT HEADROOM KNOWS. Less folds it again.
//
// A good example: a missing point's row may carry one of the GOOD example
// sentences (`good`). The opened views show it under the row as one dim line, `e.g. "…"`,
// cut to the panel's width. Folded, nothing of it shows. A row with no `good` is as before.

import type { PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { exampleLine } from './rows'
import { lines, textOf, walk } from './test-draw'

const TYPED = { origin: { kind: 'composer' }, wait: false } as const
const BAND = {
  plugin: 'headroom',
  component: 'AbovePrompt',
  props: {
    bodyColumns: 80,
    maxRows: 30,
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    scroll: { offset: 0, bodyRows: 30 },
    view: {},
  },
} as const

// A weak complex draft, made up for the tests: it meets the goal only.
const WEAK = "Let's make a web page for the bakery"
// A long weak prompt: every folded line must still be cut, never wrapped.
const LONG = `${WEAK}, ${'and it should look nice and feel friendly and be quick, '.repeat(12)}please`
const SURFACES = ['terminal', 'desktop', 'vscode'] as const
const POINTS = ['Goal', 'Where', 'Context', 'Finished product', 'Example', 'Constraints', 'Plan']

type Engine = Parameters<TestBody>[0]
type Editor = { edit: (e: PromptEditInput) => Promise<PromptEditResult> }
type Surface = (typeof SURFACES)[number]

const engine = (on: Parameters<TestBody>[1]) => {
  const clock = mock.clock(on, { now: 1000 })
  on('session.messages', () => ({ value: [] }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', () => ({ value: undefined }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)

    return { text, cursor: e.start + e.inputText.length }
  })
  on('prompt.change', (_, e) => ({ text: e.text }))

  return { clock }
}

const typeDraft = async ($: Engine, clock: { settle: () => Promise<void> }, text: string) => {
  await ($.prompt as unknown as Editor).edit({ origin: { kind: 'composer' }, text: '', cursor: 0, start: 0, end: 0, inputText: text })
  await clock.settle()
}

const drawn = async ($: Engine, surface: Surface) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  const tree = await ui.drawn()
  await ui.unmount()

  return tree
}

const press = async ($: Engine, surface: Surface, key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  await ui.press({ key })
  await ui.unmount()
}

// What "folded" means on every surface: at most `max` lines, every Text cut at the end of its
// line (never wrapped), nothing that scrolls, no floating box, and none of the open view's parts.
const expectFolded = (tree: unknown, surface: Surface, max: number) => {
  const shown = lines(tree)
  const all = textOf(tree)
  const nodes = walk(tree)

  expect(shown.length).toBeLessThanOrEqual(max)
  expect(shown.length).toBeGreaterThanOrEqual(1)

  for (const node of nodes) {
    expect(node.props?.overflowY).toBeUndefined()
    expect(node.props?.overflowX).toBeUndefined()
    expect(node.props?.position).toBeUndefined()
    expect(node.props?.borderStyle).toBeUndefined()

    if (node.type === 'Text') {
      expect(node.props?.wrap === 'wrap').toBe(false)
    }
  }

  // Every line of text is cut, not wrapped: each outermost Text says so.
  const root = nodes[0]
  const outer = (n: unknown, isInText: boolean): { props?: Record<string, unknown> }[] => {
    if (typeof n !== 'object' || n === null) {
      return []
    }

    const node = n as { type: string; props?: Record<string, unknown>; children?: unknown[] }
    const isText = node.type === 'Text'

    return [...(isText && !isInText ? [node] : []), ...(node.children ?? []).flatMap(c => outer(c, isInText || isText || node.type === 'Button'))]
  }

  for (const text of outer(root, false)) {
    expect(text.props?.wrap).toBe('truncate-end')
  }

  // The terminal pins the height in rows; a desktop's is pinned by the lines themselves.
  if (surface === 'terminal') {
    expect(root?.props?.height).toBe(max)
    expect(root?.props?.overflow).toBe('hidden')
  }

  // The detail is not there until More.
  expect(all).not.toMatch(/found "/)
  expect(all).not.toMatch(/WHAT TO ADD|WHAT HEADROOM KNOWS/)
  expect(all).not.toMatch(/[█▒░▬▭]/)
  // No row of the seven: their labels are capitalised, the folded line's names are not.
  expect(all).not.toMatch(/Finished product|Constraints|Example|Plan/)
}

const expectOpen = (tree: unknown, surface: Surface) => {
  const all = lines(tree).join('\n')

  for (const point of POINTS) {
    expect(all).toMatch(new RegExp(`${point} +\\S`))
  }

  expect(all).toMatch(surface === 'terminal' ? /Goal +█░░░░ +found "make"/ : /Goal +▬▭▭▭▭ +found "make"/)
  expect(all).toMatch(surface === 'terminal' ? /Where +░░░░░/ : /Where +▭▭▭▭▭/)
  expect(all).toMatch(/WHAT TO ADD/)
  expect(all).toMatch(/WHAT HEADROOM KNOWS/)
  expect(all).toMatch(/which file, folder or page/)
}

test('the live strip folded is one line with the score, the missing points and More; More opens it, Less folds it', async ($, on) => {
  const { clock } = engine(on)
  await typeDraft($, clock, WEAK)

  for (const surface of SURFACES) {
    const toggle = surface === 'terminal' ? ['more ▸', 'less ▾'] : ['More', 'Less']
    const closed = await drawn($, surface)

    expectFolded(closed, surface, 1)
    expect(textOf(closed)).toMatch(/Headroom/)
    expect(textOf(closed)).toMatch(/1\.2\/10 · add: \w+, [\w ]+/)
    expect(textOf(closed)).toContain(`[${toggle[0]}]`)

    await press($, surface, 'live-toggle')
    const open = await drawn($, surface)
    expectOpen(open, surface)
    expect(textOf(open)).toContain(`[${toggle[1]}]`)
    expect(lines(open).length).toBeGreaterThan(9)

    await press($, surface, 'live-toggle')
    expectFolded(await drawn($, surface), surface, 1)
  }
})

test('the held panel folded is two lines with the score, the missing points and More; More opens it, Less folds it', async ($, on) => {
  engine(on)
  const held = await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)

  for (const surface of SURFACES) {
    const toggle = surface === 'terminal' ? ['more ▸', 'less ▾'] : ['More', 'Less']
    const closed = await drawn($, surface)

    expectFolded(closed, surface, 2)
    expect(textOf(closed)).toMatch(/held/i)
    expect(textOf(closed)).toMatch(/1\.2/)
    // Up to 2 missing points, by name, without their hints.
    expect(textOf(closed)).toMatch(/Add: ?[\w ]+ and [\w ]+\./)
    expect(textOf(closed)).not.toMatch(/which file, folder or page/)
    expect(textOf(closed)).toContain(`[${toggle[0]}]`)
    // The whole prompt is not shown until More.
    expect(textOf(closed)).not.toContain(WEAK)

    // The end-goal question is there folded too, on every surface, cut if too long.
    expect(textOf(closed)).toContain('How will you check it worked?')

    if (surface !== 'terminal') {
      expect(textOf(closed)).toContain('[Edit]')
      expect(textOf(closed)).toContain('[Send anyway]')
    }

    await press($, surface, 'held-toggle')
    const open = await drawn($, surface)
    expectOpen(open, surface)
    expect(textOf(open)).toContain(WEAK)
    expect(textOf(open)).toContain(`[${toggle[1]}]`)

    await press($, surface, 'held-toggle')
    expectFolded(await drawn($, surface), surface, 2)
  }
})

test('a long prompt does not make the folded strip or panel any taller', async ($, on) => {
  const { clock } = engine(on)
  await typeDraft($, clock, LONG)

  for (const surface of SURFACES) {
    expectFolded(await drawn($, surface), surface, 1)
  }

  const held = await $.prompt.submit({ text: LONG, ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)

  for (const surface of SURFACES) {
    const closed = await drawn($, surface)
    expectFolded(closed, surface, 2)
    expect(textOf(closed)).not.toContain('feel friendly')
  }
})

test('a held reply folded is two lines too: what should change, and More', async ($, on) => {
  on('clock.now', () => ({ value: 1000 }))
  on('session.messages', () => ({ value: [{ role: 'assistant', text: 'Done. All 42 tests pass.', toolUses: [] }] }))
  on('prompt.submit', (_, e) => ({ text: e.text }))

  await $.prompt.submit({ text: 'no, not like that', ...TYPED })

  for (const surface of SURFACES) {
    const closed = await drawn($, surface)
    expectFolded(closed, surface, 2)
    expect(textOf(closed)).toMatch(/reply held/i)
    expect(textOf(closed)).toMatch(/what is wrong, or what you want instead/)
    expect(textOf(closed)).toContain('What should change?')
    expect(textOf(closed)).not.toMatch(/\/10/)
  }
})

// One of the GOOD example sentences, and a made-up second one.
const GOOD = 'Help me identify and resolve the three biggest performance bottlenecks in my application.'
const GOOD_WHERE = 'The fix goes in src/pages/menu.tsx, next to the price list.'

type Rows = { rows?: { label: string; isMet: boolean; good?: string }[] }

// The mod fills `good` itself (view.ts, from the example sentences); here the views kept in state get
// these examples in its place on their way in, and a row not named gets none, so each test says
// exactly which rows have one. Goal is met in WEAK, so its example must never show.
const withGood = (on: Parameters<TestBody>[1], good: Record<string, string>) => {
  on('state.set', (_, e, next) => {
    const value = e.value as Rows | null

    if ((e.key !== 'held' && e.key !== 'live') || value === null || value.rows === undefined) {
      return next(e)
    }

    const rows = value.rows.map(({ good: _, ...row }) => (good[row.label] === undefined ? row : { ...row, good: good[row.label] }))

    return next({ ...e, value: { ...value, rows } } as typeof e)
  })
}

/** The lines of the tree that are an example, and the Text nodes that draw them. */
const examples = (tree: unknown) => ({
  shown: lines(tree).filter(l => l.includes('e.g. "')),
  nodes: walk(tree).filter(n => n.type === 'Text' && textOf(n).trimStart().startsWith('e.g. "') && !(n.children ?? []).some(c => typeof c === 'object')),
})

test('pure: the example line is for a missing point with a good example, cut to the width it is given', () => {
  const row = { label: 'Where', isMet: false, text: 'which file, folder or page?', good: GOOD }

  expect(exampleLine(row)).toBe(`e.g. "${GOOD}"`)
  // Cut inside the quotes, with "…", to exactly the width.
  expect(exampleLine(row, 40)).toBe('e.g. "Help me identify and resolve the…"')
  expect(exampleLine(row, 40)?.length).toBeLessThanOrEqual(40)
  expect(exampleLine(row, 60)?.length).toBeLessThanOrEqual(60)
  expect(exampleLine(row, 200)).toBe(`e.g. "${GOOD}"`)
  // Line breaks and runs of spaces in the sentence are flattened: it is one line.
  expect(exampleLine({ ...row, good: '  Fix the\n  login   page. ' })).toBe('e.g. "Fix the login page."')

  // Nothing for a row with no example, an empty one, a met point, or one given earlier in the chat.
  expect(exampleLine({ label: 'Where', isMet: false, text: '' })).toBeUndefined()
  expect(exampleLine({ ...row, good: '   ' })).toBeUndefined()
  expect(exampleLine({ ...row, isMet: true })).toBeUndefined()
  expect(exampleLine({ ...row, isRecalled: true })).toBeUndefined()
  // Nor for one Headroom already knows from memory (scoring v5's lighter bars).
  expect(exampleLine({ ...row, bars: 0, knownBars: 2 })).toBeUndefined()
  expect(exampleLine({ ...row, bars: 0, knownBars: 0 })).toBe(`e.g. "${GOOD}"`)
})

test('opened, a missing point with a good example shows it under its row as one dim cut line; folded shows none', async ($, on) => {
  const { clock } = engine(on)
  withGood(on, { Goal: 'never shown: the goal is met', Where: GOOD_WHERE, Example: GOOD })

  for (const kind of ['live', 'held'] as const) {
    if (kind === 'live') {
      await typeDraft($, clock, WEAK)
    } else {
      expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/Headroom held this prompt/)
    }

    for (const surface of SURFACES) {
      // Folded: as ever, and no example.
      const closed = await drawn($, surface)
      expectFolded(closed, surface, kind === 'live' ? 1 : 2)
      expect(textOf(closed)).not.toMatch(/e\.g\./)
      expect(textOf(closed)).not.toContain('bottlenecks')

      await press($, surface, `${kind}-toggle`)
      const open = await drawn($, surface)
      const { shown, nodes } = examples(open)
      const all = lines(open)

      expectOpen(open, surface)
      // Two examples, each right under its own point's row. At 80 columns the long one is
      // cut to the panel's inside (the terminal counts cells; a desktop cuts where the card ends).
      expect(shown.map(l => l.replace(/^│ +/, ''))).toEqual([
        `e.g. "${GOOD_WHERE}"`,
        surface === 'terminal' ? 'e.g. "Help me identify and resolve the three biggest performance bottlen…"' : `e.g. "${GOOD}"`,
      ])
      expect(all[all.findIndex(l => /^│ Where +\S/.test(l)) + 1]).toContain(GOOD_WHERE)
      expect(all[all.findIndex(l => /^│ Example +\S/.test(l)) + 1]).toContain('Help me identify')
      // The met point's example is not shown.
      expect(textOf(open)).not.toContain('never shown')

      // Dim, and cut at the end of the line, never wrapped.
      expect(nodes.length).toBe(2)

      for (const node of nodes) {
        expect(node.props?.wrap).toBe('truncate-end')
        expect(surface === 'terminal' ? node.props?.dimColor : node.props?.color).toBe(surface === 'terminal' ? true : 'inactive')
      }

      if (surface === 'terminal') {
        // Inside the 80-column panel: its border and padding take 4.
        for (const line of shown) {
          expect(line.replace(/^│ /, '').length).toBeLessThanOrEqual(BAND.props.bodyColumns - 4)
        }
      }

      await press($, surface, `${kind}-toggle`)
      expect(textOf(await drawn($, surface))).not.toMatch(/e\.g\./)
    }
  }
})

test('with no good example the opened views show no example line at all', async ($, on) => {
  const { clock } = engine(on)
  withGood(on, {})
  await typeDraft($, clock, WEAK)

  for (const surface of SURFACES) {
    await press($, surface, 'live-toggle')
    const open = await drawn($, surface)

    expectOpen(open, surface)
    expect(textOf(open)).not.toMatch(/e\.g\./)
    expect(examples(open).shown).toEqual([])
    await press($, surface, 'live-toggle')
  }

  await $.prompt.submit({ text: WEAK, ...TYPED })

  for (const surface of SURFACES) {
    await press($, surface, 'held-toggle')
    expect(textOf(await drawn($, surface))).not.toMatch(/e\.g\./)
    await press($, surface, 'held-toggle')
  }
})
