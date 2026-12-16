// The idle line: every chat shows one Headroom line above the prompt box from
// the start, so the mod is visibly there before anything is typed. It gives way to the tour,
// a draft's live score and a held prompt's panel, and its title opens the platform.
// It says only "Headroom", on every surface.

import type { PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'
import { textOf, walk } from './test-draw'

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

const WEAK = "Let's make a web page for the bakery"

// exitCode 'missing': the command cannot start (no Headroom app, as for someone with the mod only).
const engine = (on: Parameters<TestBody>[1], exitCode: number | 'missing' = 0) => {
  const clock = mock.clock(on, { now: 1000 })
  const runs: (readonly string[])[] = []
  const toasts: string[] = []
  on('session.messages', () => ({ value: [] }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', (_, e) => {
    toasts.push(e.text)

    return { value: undefined }
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)

    return { text, cursor: e.start + e.inputText.length }
  })
  on('prompt.change', (_, e) => ({ text: e.text }))
  on('process.run', (_, e) => {
    runs.push(e.argv)

    if (exitCode === 'missing') {
      throw new Error('spawn headroom ENOENT')
    }

    return { value: { exitCode, stdout: "", stderr: "", isStdoutTruncated: false, isStderrTruncated: false } }
  })

  return { clock, runs, toasts }
}

type Engine = Parameters<TestBody>[0]
type Editor = { edit: (e: PromptEditInput) => Promise<PromptEditResult> }

// Types a draft into an empty box. A weak complex draft gets the live strip.
const typeDraft = async ($: Engine, clock: { settle: () => Promise<void> }, draft: string) => {
  await ($.prompt as unknown as Editor).edit({
    origin: { kind: 'composer' },
    text: '',
    cursor: 0,
    start: 0,
    end: 0,
    inputText: draft,
  })
  await clock.settle()
}

const typeWeak = ($: Engine, clock: { settle: () => Promise<void> }) => typeDraft($, clock, WEAK)

// Empties the box (select all, delete).
const clearDraft = async ($: Engine, clock: { settle: () => Promise<void> }, draft: string) => {
  await ($.prompt as unknown as Editor).edit({
    origin: { kind: 'composer' },
    text: draft,
    cursor: draft.length,
    start: 0,
    end: draft.length,
    inputText: '',
  })
  await clock.settle()
}

const label = async ($: Engine, surface: 'terminal' | 'desktop' | 'vscode', key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  const found = await ui.find({ key })
  await ui.unmount()

  return found?.text
}

// The idle line as drawn: the Headroom title's button and the Score button, nothing else.
// The strip, a held panel and the tour have a Headroom title too, so the whole band's text
// is compared.
const IDLE_TERMINAL = '[Headroom][score ▸]'
const IDLE_IDE = '[Headroom][Score]'
const idleOf = (surface: 'terminal' | 'desktop' | 'vscode') => (surface === 'terminal' ? IDLE_TERMINAL : IDLE_IDE)

// The band as drawn on a surface.
const drawn = async ($: Engine, surface: 'terminal' | 'desktop' | 'vscode', columns: number = BAND.props.bodyColumns) => {
  const ui = await $.ui.mount({ ...BAND, surface, props: { ...BAND.props, bodyColumns: columns } })
  const tree = await ui.drawn()
  await ui.unmount()

  return tree
}

// The band's text on a surface: idleOf(surface) when the idle line is what is drawn.
const idle = async ($: Engine, surface: 'terminal' | 'desktop' | 'vscode') => textOf(await drawn($, surface))

const press = async ($: Engine, surface: 'terminal' | 'desktop' | 'vscode', key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  await ui.press({ key })
  await ui.unmount()
}

test('a new chat shows the idle line on every surface, before anything is typed: "Headroom" and the Score button', async ($, on) => {
  const { runs } = engine(on)

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    expect(await idle($, surface)).toBe(idleOf(surface))
    // One Text, the title, inside its button: no hint beside it. The other button is Score.
    const tree = await drawn($, surface)
    expect(walk(tree).filter(n => n.type === 'Text').length).toBe(1)
    expect(walk(tree).filter(n => n.type === 'Button').length).toBe(2)
  }

  // Its title opens the platform, as the strip's does, in the terminal and the IDEs.
  await press($, 'terminal', 'open-headroom')
  await press($, 'desktop', 'open-headroom')
  expect(runs).toEqual([['headroom'], ['headroom']])
})

test('in the terminal the idle line is one row, as wide as the prompt box', async ($, on) => {
  engine(on)

  for (const columns of [80, 52]) {
    const root = walk(await drawn($, 'terminal', columns))[0]
    expect(root?.props?.height).toBe(1)
    expect(root?.props?.width).toBe(columns)
    expect(root?.props?.overflow).toBe('hidden')
  }
})

test('a draft that is not scored keeps the idle line: a slash command, bash mode, a draft past the limit', async ($, on) => {
  const { clock } = engine(on)
  // Each is the weak draft that gets a live score on its own, so only the prefix or the
  // length keeps the strip away. Past the limit is 10,000 characters, as in live.test.ts.
  const long = `${WEAK} ${'x.'.repeat(6000)}`

  for (const draft of [`/help ${WEAK}`, `!${WEAK}`, long]) {
    await typeDraft($, clock, draft)
    expect(await idle($, 'terminal')).toBe(IDLE_TERMINAL)
    expect(await idle($, 'desktop')).toBe(IDLE_IDE)
    await clearDraft($, clock, draft)
  }
})

test("a draft's live score takes the idle line's place, and it comes back when the box empties", async ($, on) => {
  const { clock } = engine(on)
  await typeWeak($, clock)

  expect(await idle($, 'terminal')).not.toBe(IDLE_TERMINAL)
  expect(await label($, 'terminal', 'live-toggle')).toBe('more ▸')

  // The box emptied (select all, delete).
  await clearDraft($, clock, WEAK)
  expect(await idle($, 'terminal')).toBe(IDLE_TERMINAL)
})

test("a held prompt's panel takes the idle line's place", async ($, on) => {
  engine(on)
  const held = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)

  expect(await idle($, 'terminal')).not.toBe(IDLE_TERMINAL)
  expect(await idle($, 'desktop')).not.toBe(IDLE_IDE)
  expect(await label($, 'desktop', 'held-toggle')).toBe('More')
})

test('with no room above the prompt box, nothing is drawn', async ($, on) => {
  engine(on)
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal', props: { ...BAND.props, maxRows: 0 } })
  expect(textOf(await ui.drawn())).not.toContain('Headroom')
  await ui.unmount()
})

// A side chat: a chat that starts with no surface draws no band, so a held
// prompt would vanish with no panel. Until the band is drawn there, nothing is held.
const START = { source: 'startup', cwd: '/work', transcriptPath: '/work/t.jsonl' } as const

test('a chat with no surface yet sends a weak prompt with a tip, never holds it unseen', async ($, on) => {
  const { toasts } = engine(on)
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  await $.session.start({ ...START, surface: null, isInteractive: false } as never)

  const sent = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(sent.drop).toBeUndefined()
  expect(toasts.some(t => /\/10\. Tip: add/.test(t))).toBe(true)
})

test('once the band is drawn in that chat, a weak prompt is held as usual', async ($, on) => {
  engine(on)
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  await $.session.start({ ...START, surface: null, isInteractive: false } as never)

  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await ui.unmount()

  const held = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)
})
