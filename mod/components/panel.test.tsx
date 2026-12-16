import { expect, test } from 'claude-code/testing'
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

test('nothing is drawn until a prompt is held', async $ => {
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.find({ type: 'Text', text: /held/i })).toBeUndefined()
  await ui.unmount()
})

test('a held prompt shows the panel on every surface, with score, rows and what to add', async ($, on) => {
  on('clock.now', () => ({ value: 1000 }))
  on('session.messages', () => ({ value: [] }))
  on('prompt.submit', (_, e) => ({ text: e.text }))

  const first = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(first.drop).toMatch(/Headroom held this prompt/)

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })

    expect(await ui.find({ type: 'Text', text: /held/i })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /^0$/ })).toBeDefined()
    // Folded, the panel is the score and what to add; More shows the prompt and every row.
    expect(await ui.find({ type: 'Text', text: /make a web page/ })).toBeUndefined()
    await ui.press({ key: 'held-toggle' })
    expect(await ui.find({ type: 'Text', text: /make a web page/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Finished product/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /which file, folder or page/ })).toBeDefined()
    await ui.press({ key: 'held-toggle' })
    await ui.unmount()
  }

  // The second Enter sends the prompt and the panel goes away.
  const second = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(second.drop).toBeUndefined()

  const after = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await after.find({ type: 'Text', text: /held/i })).toBeUndefined()
  await after.unmount()
})

// A prompt edited after the hold and still weak, made up for the tests.
const EDITED = 'build me a dashboard with a chart and a table'

// The box as the app shares it when "Send anyway" is pressed: '' where it shares none
// (an SDK host, as the desktop app may be).
const desk = (on: Parameters<TestBody>[1], box = '') => {
  on('clock.now', () => ({ value: 1000 }))
  on('session.messages', () => ({ value: [] }))
  const entered: string[] = []
  const origins: unknown[] = []
  const fills: string[] = []
  on('prompt.submit', (_, e) => {
    entered.push(e.text)
    origins.push(e.origin)

    return { text: e.text }
  })
  on('prompt.read', () => ({ value: { text: box, cursor: box.length } }))
  on('prompt.fill', (_, e) => {
    fills.push(e.text)

    return { isFilled: true }
  })

  return { entered, origins, fills }
}

test('"Send anyway" sends the held prompt as the person\'s own words and closes the panel; "Edit" just closes it', async ($, on) => {
  const { entered, origins, fills } = desk(on)

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await ui.press({ key: 'send' })
  // The box is empty (the desktop app does not put a dropped prompt back): the held prompt goes.
  expect(entered).toEqual(['build me a dashboard'])
  expect(origins.at(-1)).toMatchObject({ kind: 'plugin', asUser: true })
  // Nothing was in the box, so nothing is cleared from it.
  expect(fills).toEqual([])
  expect(await ui.find({ type: 'Text', text: /held/i })).toBeUndefined()
  await ui.unmount()

  await $.prompt.submit({ text: 'make an app', ...TYPED })
  const again = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await again.press({ key: 'edit' })
  expect(await again.find({ type: 'Text', text: /held/i })).toBeUndefined()
  expect(entered).toEqual(['build me a dashboard'])
  await again.unmount()
})

test('"Send anyway" sends the box when the app shares it, edit and all, and empties the box', async ($, on) => {
  const { entered, fills } = desk(on, EDITED)

  const held = await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  // The person added to the prompt in the box, then pressed the button: the edit goes, never the held text.
  await ui.press({ key: 'send' })
  expect(entered).toEqual([EDITED])
  expect(fills).toEqual([''])
  expect(await ui.find({ type: 'Text', text: /held/i })).toBeUndefined()
  await ui.unmount()
})

test('a second press of "Send anyway" sends nothing more, and the next weak prompt is held as usual', async ($, on) => {
  const { entered } = desk(on)

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await Promise.all([ui.press({ key: 'send' }), ui.press({ key: 'send' })])
  await ui.unmount()
  expect(entered).toEqual(['build me a dashboard'])

  const next = await $.prompt.submit({ text: 'make an app', ...TYPED })
  expect(next.drop).toMatch(/Headroom held this prompt/)
  expect(entered).toEqual(['build me a dashboard'])
})

test('a held vague rejection shows the reply panel without a score', async ($, on) => {
  on('clock.now', () => ({ value: 1000 }))
  on('session.messages', () => ({
    value: [{ role: 'assistant', text: 'Done. All 42 tests pass.', toolUses: [] }],
  }))
  on('prompt.submit', (_, e) => ({ text: e.text }))

  await $.prompt.submit({ text: 'no, not like that', ...TYPED })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.find({ type: 'Text', text: /reply held/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /What should change\?/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /\/10/ })).toBeUndefined()
  await ui.unmount()
})

test('a chat that ends (/clear) takes its panel and held status with it', async ($, on) => {
  const statuses: (string | undefined)[] = []
  on('clock.now', () => ({ value: 1000 }))
  on('session.messages', () => ({ value: [] }))
  on('ui.status', (_, e) => {
    statuses.push(e.text)

    return { value: undefined }
  })
  // The live score is drawn above the prompt: its line counts as a status.
  on('state.set', (_, e, next) => {
    if (e.key === 'live') {
      statuses.push((e.value as { line?: string } | null)?.line)
    }

    return next(e)
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('session.end', (_, e) => ({ sessionId: e.sessionId }))

  await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(statuses.at(-1)).toMatch(/^held · /)

  await $.session.end({ reason: 'clear', sessionId: 'chat-a', resume: { id: 'chat-a' } })
  expect(statuses.at(-1)).toBeUndefined()

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /held/i })).toBeUndefined()
  await ui.unmount()
})
