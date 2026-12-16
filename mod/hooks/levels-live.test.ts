// The person's level through the mod as it runs: read once when a chat starts, set
// at once by a pick in the tour, used at Enter for the hold, the tip and the panel, and logged
// beside the prompt's own score. Enter never waits for the file. The pure rules are in
// levels.test.ts.

import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import type { LogEntry } from './log'
import { textOf } from '../components/test-draw'
import { posix } from './test-paths'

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
const START = { cwd: '/', surface: 'terminal', isInteractive: true } as const
const RUN_TOUR = {
  command: 'headroom-tour',
  args: '',
  origin: { kind: 'composer' },
  presentation: { isFullscreen: false, columns: 80 },
} as const
const PROFILE = '/home/sam/.headroom/profile.json'
const SEEN = '/home/sam/.headroom/tour-seen'

// 2 points met, 2.5/10: held with no level, a tip for levels 1 and 2.
const TOGGLE = 'add a toggle to generate images in src/gallery.tsx'
// 3 points met, 3.7/10: a tip at every level.
const PORTFOLIO = 'I want to build a website for my coding portfolio in which I have 3 projects and deploy it to Vercel'
// 1 point met, 0/10: held at every level.
const BARE = 'I want to build a Website'

type Engine = Parameters<TestBody>[0]

// The mod runs in the engine's own copy of its modules, so these tests see the level only
// through what the mod does (the pure tests in levels.test.ts call profile.ts directly).

// Stands for the engine: a home folder, a disk kept in memory (the tour already seen), one chat,
// and the toasts shown. `gate`: while set, a read of the profile waits for it.
const engine = (on: Parameters<TestBody>[1], profile?: string) => {
  const files = new Map<string, string>([[SEEN, 'seen\n']])
  const world = { gate: undefined as Promise<void> | undefined }
  const toasts: string[] = []

  if (profile !== undefined) {
    files.set(PROFILE, profile)
  }

  const clock = mock.clock(on, { now: Date.UTC(2026, 11, 9, 9) })
  on('session.messages', () => ({ value: [] }))
  on('session.id', () => ({ value: 'chat-1' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? '/home/sam' : undefined }))
  on('fs.read', async (_, e) => {
    const path = posix(e.path)

    if (path === PROFILE && world.gate !== undefined) {
      await world.gate
    }

    const text = files.get(path)

    if (text === undefined) {
      throw new Error('ENOENT')
    }

    return { value: text }
  })
  on('fs.exists', (_, e) => ({ value: files.has(posix(e.path)) }))
  on('fs.write', (_, e) => {
    files.set(posix(e.path), e.text)

    return { value: e.ifVersion === undefined ? undefined : { isSet: true, version: 1 } }
  })
  on('command.register', (_, e) => ({ value: { command: e.name } }))
  on('ui.toast', (_, e) => {
    toasts.push(e.text)

    return { value: undefined }
  })
  on('ui.status', () => ({ value: undefined }))
  on('prompt.submit', (_, e) => ({ text: e.text }))

  const entries = (): LogEntry[] =>
    (files.get('/home/sam/.headroom/mod-log/chat-1.jsonl') ?? '')
      .split('\n')
      .filter(Boolean)
      .map(line => JSON.parse(line) as LogEntry)

  const start = async ($: Engine) => {
    await $.session.start({ ...START })
    await clock.settle()
  }

  return { files, world, toasts, entries, clock, start }
}

const drawn = async ($: Engine) => {
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const tree = await ui.drawn()
  await ui.unmount()

  return tree
}

const press = async ($: Engine, key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key })
  await ui.unmount()
}

test("a chat start reads the level: a beginner's 2-point task gets a tip, logged with the prompt's own score", async ($, on) => {
  const { toasts, entries, start } = engine(on, '{"level": 1, "set": "2026-12-09"}\n')
  await start($)

  const sent = await $.prompt.submit({ text: TOGGLE, ...TYPED })
  expect(sent.drop).toBeUndefined()
  expect(sent.text).toBe(TOGGLE)
  expect(toasts[0]).toBe(
    '2.8/10. Tip: add finished product (what does done look like for the toggle) and context (what happens with it now, and who is it for).',
  )
  const tip = entries().find(e => e.event === 'tip')
  expect(tip?.score10).toBe(2.5)
  expect(tip?.level).toBe(1)
})

test('a pick in the tour counts from the next prompt: an expert gets the short tip', async ($, on) => {
  const { files, toasts, start } = engine(on)
  await start($)

  await $.command.run(RUN_TOUR)
  await press($, 'tour-level-4')
  expect(files.get(PROFILE)).toContain('"level":4')

  await $.prompt.submit({ text: PORTFOLIO, ...TYPED })
  expect(toasts).toContain('3.5/10. Tip: add finished product and constraints.')
})

test("an expert's held panel shows the weighted number and no GOOD examples, and the hold logs the level", async ($, on) => {
  const { entries, start } = engine(on, '{"level": 4}\n')
  await start($)

  expect((await $.prompt.submit({ text: TOGGLE, ...TYPED })).drop).toMatch(/Headroom held this prompt/)
  await press($, 'held-toggle')
  const open = textOf(await drawn($))
  expect(open).toMatch(/2\.4\/10/)
  expect(open).not.toMatch(/e\.g\./)
  expect(open).not.toMatch(/\(what does done look like/)
  const hold = entries().find(e => e.event === 'hold')
  expect(hold?.score10).toBe(2.5)
  expect(hold?.level).toBe(4)
})

test('with no level the held panel is as before: the plain number, GOOD examples, full hints, no level logged', async ($, on) => {
  const { entries, start } = engine(on)
  await start($)

  expect((await $.prompt.submit({ text: TOGGLE, ...TYPED })).drop).toMatch(/Headroom held this prompt/)
  await press($, 'held-toggle')
  const open = textOf(await drawn($))
  expect(open).toMatch(/2\.5\/10/)
  expect(open).toMatch(/e\.g\./)
  expect(open).toMatch(/\(what does done look like for the toggle\)/)
  expect('level' in (entries().find(e => e.event === 'hold') ?? {})).toBe(false)
})

test('Enter never waits for the level: a read that has not answered scores as no level', async ($, on) => {
  const { world, toasts, clock, start } = engine(on, '{"level": 1}\n')
  let release = () => {}
  world.gate = new Promise(resolve => {
    release = resolve
  })
  void start($)

  // Held, as with no level, though the file says level 1.
  expect((await $.prompt.submit({ text: TOGGLE, ...TYPED })).drop).toMatch(/Headroom held this prompt/)

  // Once the read lands, the next 2-point task is a beginner's: a tip, not a hold.
  release()
  await clock.settle()
  const next = await $.prompt.submit({ text: 'add a button to create a chart on the dashboard page', ...TYPED })
  expect(next.drop).toBeUndefined()
  expect(toasts.at(-1)).toMatch(/^2\.8\/10\. Tip: add /)
})
