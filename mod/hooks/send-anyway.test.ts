import { expect, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

// "Send anyway" on the desktop panel: what it sends, what it logs, and that the prompt is never lost.
const TYPED = { origin: { kind: 'composer' }, wait: false } as const
const BAND = {
  plugin: 'headroom',
  component: 'AbovePrompt',
  surface: 'desktop',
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
const REMINDER =
  '<system-reminder>\nThis chat is a side chat. When you suggest a next message, suggest only a follow-up.\n</system-reminder>\n\n'
const GOOD = "The checkout button stopped working after yesterday's deploy. Fix it, the code is in src/checkout/."

type Answer = { text: string } | { drop: string }

// Stands for the engine. `plugin` answers the prompt the button sends; `box` is what the box
// reads as when the button is pressed.
// `slow`, when given, is waited for each time the chat id is read: it stands for a slow Enter check.
const engine = (on: Parameters<TestBody>[1], plugin: (text: string) => Promise<Answer>, box = '', slow?: () => Promise<void>) => {
  const files = new Map<string, string>()
  let now = Date.UTC(2026, 11, 4, 9, 0, 0)
  on('clock.now', () => ({ value: (now += 1000) }))
  on('session.messages', () => ({ value: [] }))
  on('session.id', async () => {
    await slow?.()

    return { value: 'chat-1' }
  })
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? '/home/sam' : undefined }))
  on('fs.write', (_, e) => {
    // Windows resolves '/home/sam/...' to 'C:\home\sam\...': drop the drive so the key is the same everywhere.
    files.set(e.path.replace(/\\/g, '/').replace(/^[A-Za-z]:/, ''), e.text)

    return { value: undefined }
  })
  const toasts: string[] = []
  on('ui.toast', (_, e) => {
    toasts.push(e.text)

    return { value: undefined }
  })
  on('ui.status', () => ({ value: undefined }))
  const entered: string[] = []
  on('prompt.submit', async (_, e) => {
    if (e.origin.kind === 'plugin') {
      const answer = await plugin(e.text)

      if ('text' in answer) {
        entered.push(e.text)
      }

      return answer
    }

    entered.push(e.text)

    return { text: e.text }
  })
  const fills: string[] = []
  on('prompt.read', () => ({ value: { text: box, cursor: 0 } }))
  on('prompt.fill', (_, e) => {
    fills.push(e.text)

    return { isFilled: true }
  })
  const events = () =>
    (files.get('/home/sam/.headroom/mod-log/chat-1.jsonl') ?? '')
      .split('\n')
      .filter(Boolean)
      .map(line => JSON.parse(line) as { event: string; via?: string })
      .map(entry => entry.event + (entry.via === undefined ? '' : `:${entry.via}`))

  return { events, toasts, entered, fills }
}

const sent = async (text: string): Promise<Answer> => ({ text })
const refused = async (): Promise<Answer> => ({ drop: 'refused' })
/** A send that waits (for Claude to be free) until `release` is called. */
const gated = (answer: (text: string) => Answer) => {
  let release!: () => void
  const gate = new Promise<void>(resolve => {
    release = resolve
  })

  return {
    plugin: async (text: string) => {
      await gate

      return answer(text)
    },
    release: () => release(),
  }
}
/** Lets the press run up to its send, which then waits at the gate. */
const tick = async () => {
  for (let i = 0; i < 500; i++) {
    await Promise.resolve()
  }
}

test('a newer hold while the send waits: the held prompt is still logged as sent_same via button', async ($, on) => {
  const wait = gated(text => ({ text }))
  const d = engine(on, wait.plugin)

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount(BAND)
  const press = ui.press({ key: 'send' })
  await tick()
  const newer = await $.prompt.submit({ text: 'make an app', ...TYPED })
  expect(newer.drop).toMatch(/Headroom held this prompt/)
  wait.release()
  await press
  await ui.unmount()

  expect(d.entered).toEqual(['build me a dashboard'])
  expect(d.events()).toEqual(['hold', 'hold', 'sent_same:button'])
})

test('a refused send leaves a newer, answered hold alone: nothing is logged against it later', async ($, on) => {
  const wait = gated(() => ({ drop: 'refused' }))
  const d = engine(on, wait.plugin)

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount(BAND)
  const press = ui.press({ key: 'send' })
  await tick()
  await $.prompt.submit({ text: 'make an app', ...TYPED })
  await $.prompt.submit({ text: 'make an app', ...TYPED })
  wait.release()
  await press
  await ui.unmount()
  await $.prompt.submit({ text: GOOD, ...TYPED })

  expect(d.events()).toEqual(['hold', 'hold', 'sent_same:enter', 'tip'])
})

test('a refused send brings the panel back, so the held prompt is never lost', async ($, on) => {
  const d = engine(on, refused)

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount(BAND)
  await ui.press({ key: 'send' })

  // The whole prompt shows once the panel is opened (folded, it is the score and what to add).
  await ui.press({ key: 'held-toggle' })
  expect(await ui.find({ type: 'Text', text: /build me a dashboard/ })).toBeDefined()
  await ui.press({ key: 'held-toggle' })
  expect(d.toasts.at(-1)).toMatch(/could not send it/)
  expect(d.fills).toEqual([])
  expect(d.events()).toEqual(['hold'])

  // The panel is the held prompt's again: the next press tries once more.
  await ui.press({ key: 'send' })
  await ui.unmount()
  expect(d.toasts.filter(t => /could not send it/.test(t))).toHaveLength(2)
})

test('the box holding just the held words sends the held prompt as it came, block included', async ($, on) => {
  const d = engine(on, sent, 'build me a dashboard')

  await $.prompt.submit({ text: `${REMINDER}build me a dashboard`, ...TYPED })
  const ui = await $.ui.mount(BAND)
  await ui.press({ key: 'send' })
  await ui.unmount()

  expect(d.entered).toEqual([`${REMINDER}build me a dashboard`])
  expect(d.events()).toEqual(['hold', 'sent_same:button'])
})

test('a trailing "!!" in the box is taken off, as Enter would', async ($, on) => {
  const d = engine(on, sent, 'build me a dashboard with a chart !!')

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount(BAND)
  await ui.press({ key: 'send' })
  await ui.unmount()

  expect(d.entered).toEqual(['build me a dashboard with a chart'])
  expect(d.events()).toEqual(['hold', 'sent_edited:button'])
})

test('a slash command or bash line in the box is not sent by the button: the held prompt goes', async ($, on) => {
  const d = engine(on, sent, '/clear')

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount(BAND)
  await ui.press({ key: 'send' })
  await ui.unmount()

  expect(d.entered).toEqual(['build me a dashboard'])
  // The box keeps what is in it.
  expect(d.fills).toEqual([])
})

test('a held prompt with a picture is not sent without it: the panel stays and says to press Enter', async ($, on) => {
  const d = engine(on, sent)

  await $.prompt.submit({
    text: 'build me a dashboard like this',
    attachments: [{ type: 'image', mediaType: 'image/png', id: 'img-1' }],
    ...TYPED,
  })
  const ui = await $.ui.mount(BAND)
  await ui.press({ key: 'send' })

  expect(d.entered).toEqual([])
  // The whole prompt shows once the panel is opened (folded, it is the score and what to add).
  await ui.press({ key: 'held-toggle' })
  expect(await ui.find({ type: 'Text', text: /build me a dashboard like this/ })).toBeDefined()
  expect(d.toasts.at(-1)).toMatch(/picture or file/)
  await ui.unmount()
})

test('a press while an Enter check is still running sends nothing: the prompt goes once', async ($, on) => {
  let slow: Promise<void> | undefined
  let release!: () => void
  const d = engine(on, sent, '', () => slow ?? Promise.resolve())

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount(BAND)
  slow = new Promise<void>(resolve => {
    release = resolve
  })
  const again = $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  await tick()
  await ui.press({ key: 'send' })
  release()
  await again
  await ui.unmount()

  expect(d.entered).toEqual(['build me a dashboard'])
  expect(d.events()).toEqual(['hold', 'sent_same:enter'])
})
