import { expect, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { logPath, MAX_ENTRIES, serialize } from './log'
import type { LogEntry } from './log'
import { posix } from './test-paths'
import { RULES } from './rules.generated'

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

// Stands for the engine: a clock, an empty chat, a home folder, and a disk that
// keeps the last content written to each path.
// isPluginRefused: the app turns away a prompt a plugin sends ("Send anyway").
const engine = (on: Parameters<TestBody>[1], isPluginRefused = false) => {
  const files = new Map<string, string>()
  let now = Date.UTC(2026, 11, 4, 9, 0, 0)
  on('clock.now', () => ({ value: (now += 1000) }))
  on('session.messages', () => ({ value: [] }))
  const chat = { id: 'chat-1' }
  on('session.id', () => ({ value: chat.id }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? '/home/sam' : undefined }))
  const disk = { isFull: false }
  on('fs.write', (_, e) => {
    if (disk.isFull) {
      throw new Error('disk full')
    }

    files.set(posix(e.path), e.text)

    return { value: undefined }
  })
  on('ui.toast', () => ({ value: undefined }))
  on('ui.status', () => ({ value: undefined }))
  on('prompt.submit', (_, e) => (isPluginRefused && e.origin.kind === 'plugin' ? { drop: 'refused' } : { text: e.text }))

  const entries = (id = 'chat-1'): LogEntry[] =>
    (files.get(`/home/sam/.headroom/mod-log/${id}.jsonl`) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(line => JSON.parse(line) as LogEntry)

  return { files, entries, disk, chat }
}

test('pure: the path, the file format and the cap', async () => {
  expect(logPath('/Users/sam/.headroom/', 'abc-123')).toBe('/Users/sam/.headroom/mod-log/abc-123.jsonl')
  expect(logPath('C:\\Users\\yoshi\\.headroom', '../x')).toBe('C:\\Users\\yoshi\\.headroom/mod-log/___x.jsonl')

  const many = Array.from({ length: MAX_ENTRIES + 5 }, (_, i) => ({
    t: String(i),
    session: 's',
    event: 'hold' as const,
  }))
  const lines = serialize(many).trimEnd().split('\n')
  expect(lines.length).toBe(MAX_ENTRIES)
  expect(JSON.parse(lines[0] ?? '{}').t).toBe('5')
})

test('a hold then Enter again is logged as hold, sent_same; never the prompt text', async ($, on) => {
  const disk = engine(on)

  await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })

  const log = disk.entries()
  expect(log.map(e => e.event)).toEqual(['hold', 'sent_same'])
  expect(log[0]?.session).toBe('chat-1')
  expect(log[0]?.kind).toBe('task')
  // Scoring v5: Goal is met (so it is held as before) but a bare request has no bar: 0/10.
  expect(log[0]?.score10).toBe(0)
  expect(log[0]?.met).toBe(1)
  expect(log[0]?.missing).toEqual(['goal', 'where', 'done'])
  expect(log[0]?.rules_version).toBe(RULES.version)
  expect(log[0]?.t).toMatch(/^2026-12-04T09:00:\d\d\.000Z$/)
  expect(log[1]?.via).toBe('enter')
  expect([...disk.files.values()].join('')).not.toMatch(/web page/)
})

test('a hold then a better prompt is logged as sent_edited with the new score', async ($, on) => {
  const disk = engine(on)

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  await $.prompt.submit({
    text: 'build me a dashboard in site/index.html for the sales team, done when it shows sales by month from data/sales.csv, plain HTML only, like the mockup in docs/mock.png',
    ...TYPED,
  })

  const log = disk.entries()
  expect(log.map(e => e.event)).toEqual(['hold', 'sent_edited'])
  expect((log[1]?.score10 ?? 0) > (log[0]?.score10 ?? 10)).toBe(true)
  expect(log[1]?.verdict).toBe('silent')
})

test('a tip, a skipped hold and the panel buttons are logged', async ($, on) => {
  const disk = engine(on)

  await $.prompt.submit({
    text: "The checkout button stopped working after yesterday's deploy. Fix it, the code is in src/checkout/.",
    ...TYPED,
  })
  const skipped = await $.prompt.submit({ text: 'make a web page !!', ...TYPED })
  expect(skipped.text).toBe('make a web page')

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await ui.press({ key: 'send' })
  await ui.unmount()

  await $.prompt.submit({ text: 'make an app', ...TYPED })
  const again = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await again.press({ key: 'edit' })
  await again.unmount()

  const log = disk.entries()
  expect(log.map(e => e.event)).toEqual(['tip', 'skip', 'hold', 'sent_same', 'hold', 'dismiss'])
  expect(log[1]?.score10).toBe(0)
  expect(log[3]?.via).toBe('button')
})

test('"Send anyway" with an edit in the box is logged as sent_edited, never sent_same', async ($, on) => {
  const disk = engine(on)
  on('prompt.read', () => ({ value: { text: 'build me a dashboard with a chart and a table', cursor: 0 } }))
  on('prompt.fill', () => ({ isFilled: true }))

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await ui.press({ key: 'send' })
  await ui.unmount()

  const log = disk.entries()
  expect(log.map(e => e.event)).toEqual(['hold', 'sent_edited'])
  expect(log[1]?.verdict).toBe('hold')
  expect([...disk.files.values()].join('')).not.toMatch(/dashboard/)
})

test('"Send anyway" with the held prompt still in the box is logged as sent_same via button', async ($, on) => {
  const disk = engine(on)
  on('prompt.read', () => ({ value: { text: 'build me a dashboard', cursor: 0 } }))
  on('prompt.fill', () => ({ isFilled: true }))

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await ui.press({ key: 'send' })
  await ui.unmount()

  const log = disk.entries()
  expect(log.map(e => e.event)).toEqual(['hold', 'sent_same'])
  expect(log[1]?.via).toBe('button')
})

test('a "Send anyway" that does not go through is not logged as sent, and the box keeps its edit', async ($, on) => {
  const disk = engine(on, true)
  const fills: string[] = []
  on('prompt.read', () => ({ value: { text: 'build me a dashboard with a chart and a table', cursor: 0 } }))
  on('prompt.fill', (_, e) => {
    fills.push(e.text)

    return { isFilled: true }
  })

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await ui.press({ key: 'send' })
  await ui.unmount()

  expect(disk.entries().map(e => e.event)).toEqual(['hold'])
  // The box is only emptied once the prompt has gone.
  expect(fills).toEqual([])

  // The hold is still unanswered: what the person sends next is logged against it.
  await $.prompt.submit({
    text: "The checkout button stopped working after yesterday's deploy. Fix it, the code is in src/checkout/.",
    ...TYPED,
  })
  expect(disk.entries()[1]?.event).toBe('sent_edited')
})

test('nothing is logged for replies and quiet prompts, and a disk error never blocks a prompt', async ($, on) => {
  const disk = engine(on)

  await $.prompt.submit({ text: 'yes', ...TYPED })
  await $.prompt.submit({ text: 'rename getUser to fetchUser in src/api/user.ts', ...TYPED })
  expect(disk.entries()).toEqual([])

  disk.disk.isFull = true
  const held = await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)
})

test('each chat has its own log file, and a hold in one chat is not followed up in another', async ($, on) => {
  const disk = engine(on)

  await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })

  // A new chat (after /clear): the prompt held in the first chat is sent at once,
  // and it is not "after a hold" here, so nothing is logged for it.
  disk.chat.id = 'chat-2'
  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toBeUndefined()
  // A prompt held in this chat is followed up in this chat's file.
  await $.prompt.submit({ text: 'make a web page', ...TYPED })
  await $.prompt.submit({ text: 'make a web page', ...TYPED })

  expect(disk.entries('chat-1').map(e => e.event)).toEqual(['hold'])
  expect(disk.entries('chat-2').map(e => e.event)).toEqual(['hold', 'sent_same'])
  expect(disk.entries('chat-2').every(e => e.session === 'chat-2')).toBe(true)
})
