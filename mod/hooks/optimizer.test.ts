// The Token Optimizer in the mod: the catalog and the installed commands are read in
// the background, a nudge is decided for a prompt that is neither held nor given a tip, and what the
// person does next is logged. Plus: a change of topic ends what the chat gave earlier.

import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { decide } from './gate'
import { posix } from './test-paths'

const TYPED = { origin: { kind: 'composer' }, wait: false } as const
const HOME = '/home/sam'
const CATALOG_PATH = `${HOME}/.headroom/nudges.json`
const LOG_PATH = `${HOME}/.headroom/mod-log/chat-a.jsonl`

const nudge = (id: string, skill: string, metric: string, op: string, value: number | boolean, holdout = 0) => ({
  id,
  skill,
  when: { metric, op, value },
  cooldown_prompts: 1,
  max_per_session: 5,
  holdout,
  message: `use ${skill}`,
})
const catalog = (holdout = 0) =>
  JSON.stringify({
    version: 1,
    nudges: [
      nudge('caveman-at-80', 'caveman', 'window_use_ratio', '>=', 0.8, holdout),
      nudge('handoff-on-topic-change', 'handoff', 'topic_changed', '==', true, holdout),
      nudge('grill-me-before-build', 'grill-me', 'complex_prompt_missing_plan', '==', true, holdout),
    ],
  })

// A small clear request: scored, not held, no tip.
const SMALL = 'rename getUser to fetchUser in src/api/user.ts'
const MENU = 'Build a menu page in src/menu/page.tsx for the bakery, because customers keep phoning to ask; keep the current colours and add no new packages'
// A 3-4 point task with no plan: sent with a tip.
const TIPPED = 'Add a dark mode toggle to the settings page so users can switch themes, keep the current colours'
const SAME = "Let's make a web page for the bakery"
// A strong prompt (labelled silent in the golden set) about another subject than MENU.
const OTHER =
  "Users get logged out after about 5 minutes instead of 24 hours. The session expiry is set in src/auth/session.ts and we use express-session with a Redis store. Fix it so sessions last 24 hours; check it by logging in, waiting 6 minutes and reloading the dashboard. Don't change the cookie name."

type Engine = Parameters<TestBody>[0]

// data: HEADROOM_DATA, which moves the data folder (catalog and hold log) as it moves Python's.
const engine = (on: On, opts: { installed?: string[]; fiveHour?: number; failUsage?: boolean; catalog?: string; data?: string } = {}) => {
  const clock = mock.clock(on, { now: Date.UTC(2026, 11, 5, 9, 0, 0) })
  const files = new Map<string, string>()
  const lives: (string | undefined)[] = []
  const toasts: string[] = []
  files.set(opts.data === undefined ? CATALOG_PATH : `${opts.data}/nudges.json`, opts.catalog ?? catalog())

  on('session.id', () => ({ value: 'chat-a' }))
  on('session.cwd', () => ({ value: '/Users/sam/app' }))
  on('session.messages', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () => {
    if (opts.failUsage === true) {
      throw new Error('no usage')
    }

    return {
      value: {
        startedAt: 0,
        context: { window: 200000, percent: 30 },
        rateLimits: [{ kind: 'five_hour', percentUsed: opts.fiveHour ?? 85 }],
      },
    }
  })
  on('command.list', () => ({
    value: (opts.installed ?? ['caveman', 'handoff', 'grill-me']).map(name => ({ name, description: '', source: 'user' })),
  }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? HOME : e.name === 'HEADROOM_DATA' ? opts.data : undefined }))
  on('fs.stat', (_, e) => {
    throw new Error(`stat ${posix(e.path)} failed: ENOENT`)
  })
  on('fs.read', (_, e) => {
    const text = files.get(posix(e.path))

    if (text === undefined) {
      throw new Error(`read ${posix(e.path)} failed: ENOENT`)
    }

    return { value: text }
  })
  on('fs.write', (_, e) => {
    files.set(posix(e.path), e.text)

    return { value: undefined }
  })
  on('ui.status', () => ({ value: undefined }))
  on('state.set', (_, e, next) => {
    if (e.key === 'live') {
      lives.push((e.value as { line?: string } | null)?.line)
    }

    return next(e)
  })
  on('ui.toast', (_, e) => {
    toasts.push(e.text)

    return { value: undefined }
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)

    return { text, cursor: e.start + e.inputText.length }
  })
  on('turn.complete', (_, e) => ({ text: e.answer }))

  const events = () =>
    (files.get(LOG_PATH) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(l => JSON.parse(l) as { event: string; nudge_id?: string; shown?: boolean })
      .filter(e => e.event.startsWith('nudge'))

  return { clock, files, lives, toasts, last: () => lives.at(-1), events }
}

const send = async ($: Engine, clock: { settle: () => Promise<void> }, text: string) => {
  const result = await $.prompt.submit({ text, ...TYPED })
  await clock.settle()

  return result
}

const typed = async ($: Engine, clock: { settle: () => Promise<void> }, text: string) => {
  await ($.prompt as unknown as { edit: (e: unknown) => Promise<unknown> }).edit({
    origin: { kind: 'composer' },
    text: '',
    cursor: 0,
    start: 0,
    end: 0,
    inputText: text,
  })
  await clock.settle()
}

test('the test prompts are what the tests say they are', () => {
  expect(decide(SMALL).verdict).toBe('pass')
  expect(decide(SAME).verdict).toBe('hold')
  expect(decide(TIPPED).verdict).toBe('nudge')
  expect(decide(OTHER).verdict).toBe('silent')
})

test('at 80% window use a nudge toasts its one line and is logged as shown; the first prompt only loads the catalog', async ($, on) => {
  const { clock, toasts, events } = engine(on)

  await send($, clock, SMALL)
  expect(toasts).toEqual([])

  await send($, clock, SMALL)
  expect(toasts).toEqual(['use caveman'])
  expect(events()).toEqual([expect.objectContaining({ event: 'nudge', nudge_id: 'caveman-at-80', shown: true })])
})

test('HEADROOM_DATA: the catalog is read from that folder and the nudge logged there, where Python looks', async ($, on) => {
  const { clock, files, toasts } = engine(on, { data: '/data/headroom' })

  await send($, clock, SMALL)
  await send($, clock, SMALL)
  expect(toasts).toEqual(['use caveman'])
  expect(files.get('/data/headroom/mod-log/chat-a.jsonl')).toMatch(/"nudge_id":"caveman-at-80"/)
  expect(files.has(LOG_PATH)).toBe(false)
})

test('below the threshold, with the skill missing, with no usage reading or a broken catalog: no nudge, prompt sent', async ($, on) => {
  const a = engine(on, { fiveHour: 50 })
  await send($, a.clock, SMALL)
  expect((await send($, a.clock, SMALL)).drop).toBeUndefined()
  expect(a.toasts).toEqual([])
})

test('a skill that is not installed is never suggested', async ($, on) => {
  const { clock, toasts } = engine(on, { installed: ['handoff'] })
  await send($, clock, SMALL)
  await send($, clock, SMALL)
  expect(toasts).toEqual([])
})

test('a usage reading that fails means no nudge and never blocks the prompt', async ($, on) => {
  const { clock, toasts } = engine(on, { failUsage: true })
  await send($, clock, SMALL)
  expect((await send($, clock, SMALL)).drop).toBeUndefined()
  expect(toasts).toEqual([])
})

test('a catalog that is not usable means no nudges', async ($, on) => {
  const { clock, toasts } = engine(on, { catalog: 'not json' })
  await send($, clock, SMALL)
  await send($, clock, SMALL)
  expect(toasts).toEqual([])
})

test('a held-back nudge shows nothing but is logged with shown false, for the comparison', async ($, on) => {
  const { clock, toasts, events } = engine(on, { catalog: catalog(1) })
  await send($, clock, SMALL)
  await send($, clock, SMALL)
  expect(toasts).toEqual([])
  expect(events()).toEqual([expect.objectContaining({ event: 'nudge', shown: false })])
})

test('typing the suggested command next is logged as accepted', async ($, on) => {
  const { clock, events } = engine(on)
  await send($, clock, SMALL)
  await send($, clock, SMALL)
  await $.prompt.submit({ text: '/caveman', command: { name: 'caveman', args: '' }, ...TYPED } as never)
  expect(events().map(e => e.event)).toEqual(['nudge', 'nudge_accepted'])
})

test('ignoring a nudge for two prompts is logged as ignored, and never the words typed', async ($, on) => {
  const { clock, events, files } = engine(on)
  await send($, clock, SMALL)
  await send($, clock, SMALL)
  await send($, clock, 'a secret thing nobody should log')
  await send($, clock, 'and another secret thing')
  expect(events().map(e => e.event)).toContain('nudge_ignored')
  expect(files.get(LOG_PATH) ?? '').not.toMatch(/secret/)
})

test('a change of topic ends what the chat gave: Where is asked for again, and the handoff nudge can fire', async ($, on) => {
  const { clock, last, toasts } = engine(on, { fiveHour: 10 })

  await send($, clock, MENU)
  await $.turn.complete({ answer: 'Built it.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })

  // Same subject: the place is remembered, so the strip does not ask for it again.
  await typed($, clock, SAME)
  expect(last()).not.toMatch(/where/)

  // Another subject: the old place is forgotten.
  await typed($, clock, "Let's make an invoice tracker for the shop")
  expect(last()).toMatch(/where/)

  // Sending a new, strong subject marks the change for the handoff nudge.
  await send($, clock, OTHER)
  expect(toasts).toContain('use handoff')
})

test('the catalog is ready by the first Enter when a key was typed before it', async ($, on) => {
  const { clock, toasts } = engine(on)
  await typed($, clock, SMALL)
  await send($, clock, SMALL)
  expect(toasts).toEqual(['use caveman'])
})

test('a held task carries the nudge in its hold note, and the prompt is still held', async ($, on) => {
  const { clock, events } = engine(on, { fiveHour: 10 })
  await typed($, clock, SAME)
  const held = await send($, clock, SAME)
  expect(held.drop).toMatch(/held this prompt.*use grill-me/)
  expect(events().map(e => e.nudge_id)).toEqual(['grill-me-before-build'])
})

test('a tipped task gets its tip and then the nudge, as a second toast', async ($, on) => {
  const { clock, toasts } = engine(on, { fiveHour: 10 })
  await typed($, clock, TIPPED)
  expect((await send($, clock, TIPPED)).drop).toBeUndefined()
  expect(toasts.length).toBe(2)
  expect(toasts[0]).toMatch(/Tip/)
  expect(toasts[1]).toBe('use grill-me')
})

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

test('a held prompt sent with Send anyway counts as the next prompt after its nudge', async ($, on) => {
  const { clock, events } = engine(on)
  await send($, clock, SMALL)
  expect((await send($, clock, SAME)).drop).toMatch(/held/)
  expect(events().map(e => e.event)).toEqual(['nudge'])

  const ui = await $.ui.mount(BAND)
  await ui.press({ key: 'send' })
  await ui.unmount()
  await clock.settle()
  // The button's prompt was the first after the nudge; this is the second, so the nudge is ignored.
  await send($, clock, SMALL)

  expect(events().map(e => e.event).slice(0, 2)).toEqual(['nudge', 'nudge_ignored'])
})
