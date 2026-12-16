// The Headroom title opens the platform: clicking the bold "Headroom" in
// the live strip or the held panel runs the `headroom` command and leaves the strip or
// panel as it was; the strip's own button still opens and folds it.

import type { PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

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

// Types a weak complex draft into an empty box, so the live strip shows.
const typeWeak = async ($: Engine, clock: { settle: () => Promise<void> }) => {
  await ($.prompt as unknown as Editor).edit({
    origin: { kind: 'composer' },
    text: '',
    cursor: 0,
    start: 0,
    end: 0,
    inputText: WEAK,
  })
  await clock.settle()
}

const label = async ($: Engine, surface: 'terminal' | 'desktop' | 'vscode', key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  const found = await ui.find({ key })
  await ui.unmount()

  return found?.text
}

const press = async ($: Engine, surface: 'terminal' | 'desktop' | 'vscode', key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  await ui.press({ key })
  await ui.unmount()
}

test('the live strip: a title click runs headroom and the strip stays folded; its button still opens it', async ($, on) => {
  const { clock, runs } = engine(on)
  await typeWeak($, clock)

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const closed = surface === 'terminal' ? 'more ▸' : 'More'
    const opened = surface === 'terminal' ? 'less ▾' : 'Less'
    const before = runs.length

    expect(await label($, surface, 'open-headroom')).toBe('Headroom')
    await press($, surface, 'open-headroom')
    expect(runs.slice(before)).toEqual([['headroom']])
    expect(await label($, surface, 'live-toggle')).toBe(closed)

    // A click elsewhere (the strip's own button) still opens it, and folds it again.
    await press($, surface, 'live-toggle')
    expect(await label($, surface, 'live-toggle')).toBe(opened)
    expect(runs.length).toBe(before + 1)

    // The title in the opened strip opens the platform too, and the strip stays open.
    await press($, surface, 'open-headroom')
    expect(runs.slice(before)).toEqual([['headroom'], ['headroom']])
    expect(await label($, surface, 'live-toggle')).toBe(opened)

    await press($, surface, 'live-toggle')
    expect(await label($, surface, 'live-toggle')).toBe(closed)
  }
})

test('the held panel: a title click runs headroom and the panel stays as it is', async ($, on) => {
  const { runs } = engine(on)

  const held = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const closed = surface === 'terminal' ? 'more ▸' : 'More'
    const before = runs.length

    await press($, surface, 'open-headroom')
    expect(runs.slice(before)).toEqual([['headroom']])
    expect(await label($, surface, 'held-toggle')).toBe(closed)

    const ui = await $.ui.mount({ ...BAND, surface })
    expect(await ui.find({ type: 'Text', text: /held/i })).toBeDefined()
    await ui.unmount()
  }

  // Nothing was sent or dropped by the clicks: the next Enter still sends the held prompt.
  const second = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(second.drop).toBeUndefined()
})

test('when headroom is missing or fails, the click only says so', async ($, on) => {
  const { clock, toasts } = engine(on, 1)
  await typeWeak($, clock)

  await press($, 'terminal', 'open-headroom')
  expect(toasts.at(-1)).toMatch(/Headroom did not open/)
  expect(await label($, 'terminal', 'live-toggle')).toBe('more ▸')
})

// The mod on its own: someone has the mod but not the Headroom app. The click
// says so once, calmly, and says the mod works without it; it never asks them to run a command.
test('with no Headroom app, the click says so once and that the mod works on its own', async ($, on) => {
  const { clock, toasts } = engine(on, 'missing')
  await typeWeak($, clock)

  await press($, 'terminal', 'open-headroom')
  expect(toasts).toEqual(["The Headroom app isn't installed or didn't start. The mod works on its own."])
  expect(await label($, 'terminal', 'live-toggle')).toBe('more ▸')
})
