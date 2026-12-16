// More ways to break the snapshot (hooks/snapshot.ts) than snapshot.test.ts tries: a
// slow read, reads and env lookups that fail, a file that stops being usable, every
// point as the user's habit, the whole golden set, and the paths the snapshot must
// never touch (rejections, "!!", small tasks, the desktop panel).

import type { FsBytes, PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { toView } from '../components/view'
import { addLine, decide, endGoalQuestion, liveLine, orderMissing, tipLine, topMissing } from './gate'
import { GOLDEN } from './golden-cases'
import { facts } from './log'
import type { LogEntry } from './log'
import { HINTS, LABELS, POINTS, score } from './rubric'
import type { Point } from './rubric'
import { MAX_LOOK_MS, MAX_SNAPSHOT_BYTES } from './snapshot'
import { posix } from './test-paths'

const TYPED = { origin: { kind: 'composer' }, wait: false } as const
const BAND = {
  plugin: 'headroom',
  component: 'AbovePrompt',
  props: {
    bodyColumns: 100,
    maxRows: 30,
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    scroll: { offset: 0, bodyRows: 30 },
    view: {},
  },
} as const

const WEAK = "Let's make a web page for the bakery"
const WEAK_LINE = '1.2/10 · add: where, finished product'
const USUAL_LINE = '1.2/10 · add: context, example'
const MIDDLING = "The checkout button stopped working after yesterday's deploy. Fix it, the code is in src/checkout/."
const HOME = '/home/sam'
const FILE = '/home/sam/.headroom/snapshot.json'
const USUAL: Point[] = ['context', 'example']

const snapshotText = (fields: Record<string, unknown> = {}): string =>
  JSON.stringify({
    enough_data: true,
    generated_at: '2026-12-04T09:00:00Z',
    miss_rate: { goal: 0, where: 0.2, context: 0.9, done: 0.3, example: 0.8, constraints: 0.1, plan: 0.05 },
    rules_version: 1,
    snapshot_version: 1,
    tasks: 40,
    weakest: USUAL,
    ...fields,
  }) + '\n'

type Engine = Parameters<TestBody>[0]
type On = Parameters<TestBody>[1]

// Stands for the engine, as in snapshot.test.ts, with more ways for the disk and the
// environment to misbehave.
const engine = (on: On) => {
  const clock = mock.clock(on, { now: Date.UTC(2026, 11, 4, 9, 0, 0) })
  const disk = {
    text: undefined as string | undefined,
    mtimeMs: 1,
    /** undefined: the stat carries no version. */
    version: 1 as number | undefined,
    statMs: 0,
    readMs: 0,
    /** Thrown by the next stats (other than "missing"), or by the reads. */
    statError: undefined as Error | undefined,
    readError: undefined as Error | undefined,
    /** What a read answers in place of the text (bytes, say). */
    readValue: undefined as string | FsBytes | undefined,
    stats: [] as string[],
    reads: 0,
  }
  const env: Record<string, string | undefined> = { HOME }
  const envFails = { now: false }
  const chat = { id: 'chat-a' }
  const claude = { last: undefined as string | undefined }
  const statuses: (string | undefined)[] = []
  const tips: string[] = []
  const logs = new Map<string, string>()

  on('session.id', () => ({ value: chat.id }))
  on('session.messages', () => ({
    value: claude.last === undefined ? [] : [{ role: 'assistant', text: claude.last, toolUses: [] }],
  }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  // A Mac, so the USERPROFILE tests mean the same on every OS (datadir.ts reads the platform).
  on('session.info', () => ({ value: { transcriptPath: '/home/sam/.claude/projects/work/chat.jsonl', platform: 'macos' } }))
  on('env.get', (_, e) => {
    if (envFails.now) {
      throw new Error('env refused')
    }

    return { value: env[e.name] }
  })
  on('fs.stat', async (_, e) => {
    disk.stats.push(posix(e.path))

    if (disk.statMs > 0) {
      await clock.sleep(disk.statMs)
    }

    if (disk.statError !== undefined) {
      throw disk.statError
    }

    if (posix(e.path) !== FILE || disk.text === undefined) {
      throw new Error(`stat ${posix(e.path)} failed: ENOENT`)
    }

    return { value: { kind: 'file', size: disk.text.length, mtimeMs: disk.mtimeMs, isLink: false, version: disk.version } }
  })
  on('fs.read', async (_, e) => {
    if (posix(e.path) !== FILE) {
      // The hold log, read back once per chat memory (log.ts): only the snapshot's
      // reads are counted, slowed or refused here.
      const log = logs.get(posix(e.path))

      if (log === undefined) {
        throw new Error(`read ${posix(e.path)} failed: ENOENT`)
      }

      return { value: log }
    }

    disk.reads += 1

    if (disk.readMs > 0) {
      await clock.sleep(disk.readMs)
    }

    if (disk.readError !== undefined) {
      throw disk.readError
    }

    if (posix(e.path) !== FILE || disk.text === undefined) {
      throw new Error(`read ${posix(e.path)} failed: ENOENT`)
    }

    return { value: disk.readValue ?? (e.length === undefined ? disk.text : disk.text.slice(0, e.length)) }
  })
  on('fs.write', (_, e) => {
    logs.set(posix(e.path), e.text)

    return { value: undefined }
  })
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
  on('ui.toast', (_, e) => {
    tips.push(e.text)

    return { value: undefined }
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)

    return { text, cursor: e.start + e.inputText.length }
  })
  on('turn.complete', (_, e) => ({ text: e.answer }))

  const entries = (id = 'chat-a'): LogEntry[] =>
    (logs.get(`${HOME}/.headroom/mod-log/${id}.jsonl`) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(line => JSON.parse(line) as LogEntry)

  return { clock, disk, env, envFails, chat, claude, statuses, tips, logs, entries, last: () => statuses.at(-1) }
}

const start = async ($: Engine, clock: { settle: () => Promise<void> }) => {
  await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
  await clock.settle()
}

const turnEnds = async ($: Engine, clock: { settle: () => Promise<void> }) => {
  await ($.turn as unknown as { complete: (e: unknown) => Promise<unknown> }).complete({ answer: 'Done.', isInterrupted: false })
  await clock.settle()
}

const type = async ($: Engine, clock: { settle: () => Promise<void> }, text: string) => {
  const edit = ($.prompt as unknown as { edit: (e: PromptEditInput) => Promise<PromptEditResult> }).edit
  const box = await edit({ origin: { kind: 'composer' }, text: '', cursor: 0, start: 0, end: 0, inputText: text })
  await clock.settle()

  return box
}

const panelText = async ($: Engine, pattern: RegExp | string, surface: 'terminal' | 'desktop' = 'terminal') => {
  const ui = await $.ui.mount({ ...BAND, surface })
  // Folded, the panel shows only the score and the missing points: it is
  // opened to look, then folded again.
  const toggle = await ui.find({ key: 'held-toggle' })
  const isFolded = toggle !== undefined && /more/i.test(toggle.text)

  if (isFolded) {
    await ui.press({ key: 'held-toggle' })
  }

  const found = await ui.find({ type: 'Text', text: pattern })

  if (isFolded) {
    await ui.press({ key: 'held-toggle' })
  }
  await ui.unmount()

  return found
}

test('pure: every point can be the habit, and each names a real question, label and hint', async () => {
  // A prompt that meets nothing, so every point is missing.
  const none = score('do it')
  expect([...none.missing].sort()).toEqual([...POINTS].sort())

  for (const p of POINTS) {
    expect(orderMissing(none, [p])[0]).toBe(p)
    expect(topMissing(none, [p])[0]).toBe(p)
    const question = endGoalQuestion(none, [p])
    expect(typeof question).toBe('string')
    expect(question).toMatch(/\?$/)
    expect(addLine(none, [p]).startsWith(`${LABELS[p].toLowerCase()} (${HINTS[p].replace(/\?$/, '')})`)).toBe(true)
    expect(tipLine(none, [p])).not.toMatch(/undefined/)
  }

  // Seven points, seven different questions.
  expect(new Set(POINTS.map(p => endGoalQuestion(none, [p]))).size).toBe(POINTS.length)
})

test('pure: over the whole golden set the snapshot only reorders, and never changes a score', async () => {
  const usuals: (readonly Point[])[] = [USUAL, ['plan'], [...POINTS].reverse(), ['goal', 'goal', 'done'], [...POINTS]]
  let reordered = 0

  for (const c of GOLDEN) {
    const s = score(c.prompt)
    const missing = [...s.missing]
    const d = decide(c.prompt, c.claudeLast ?? undefined)
    const met = POINTS.filter(p => !s.missing.includes(p))

    // No snapshot, an empty one, or one naming only points this prompt meets: today's lines.
    for (const usual of [undefined, [], met]) {
      expect(orderMissing(s, usual)).toEqual(missing)
      expect(addLine(s, usual)).toBe(addLine(s))
      expect(tipLine(s, usual)).toBe(tipLine(s))
      expect(endGoalQuestion(s, usual)).toBe(endGoalQuestion(s))
      expect(liveLine(d, usual)).toBe(liveLine(d))
      expect(toView(c.prompt, d, usual)).toEqual(toView(c.prompt, d))
    }

    for (const usual of usuals) {
      const order = orderMissing(s, usual)
      // The same points, each once: only the order moves.
      expect([...order].sort()).toEqual([...missing].sort())
      // The usual ones the prompt misses lead, in the usual order.
      const lead = [...new Set(usual.filter(p => missing.includes(p)))]
      expect(order.slice(0, lead.length)).toEqual(lead)
      expect(order.slice(lead.length)).toEqual(missing.filter(p => !lead.includes(p)))
      reordered += order.join() === missing.join() ? 0 : 1

      // The score in every line, the verdict and the panel rows never change.
      expect(tipLine(s, usual).startsWith(`${s.score10}/10. Tip: add `)).toBe(true)
      const live = liveLine(d, usual)
      expect(live === undefined ? undefined : live.split(' · ')[0]).toBe(liveLine(d)?.split(' · ')[0])
      const view = toView(c.prompt, d, usual)
      const today = toView(c.prompt, d)
      expect(view === null ? null : { ...view, add: '', question: '' }).toEqual(
        today === null ? null : { ...today, add: '', question: '' },
      )
      expect(s.missing).toEqual(missing)
      expect(facts(d)).toEqual(facts(decide(c.prompt, c.claudeLast ?? undefined)))
    }
  }

  expect(reordered).toBeGreaterThan(0)
})

test('a slow read never holds up Enter or a key, and lands later', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText()
  disk.readMs = MAX_LOOK_MS - 1000

  // Claude Code starts the chat: the look starts, the read is slow.
  await start($, clock)
  expect(disk.reads).toBe(1)

  // Typing and Enter while the read is out: today's order, nothing waits for it.
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)
  const held = await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(held.drop).toMatch(/held this prompt.*checked in 0 ms/)
  expect(await panelText($, `${addLine(score(WEAK))}. How will you check it worked?`)).toBeDefined()
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toBeUndefined()

  // A turn ends while the read is still out: no second look runs alongside it.
  await turnEnds($, clock)
  expect(disk.stats.length).toBe(1)

  // The read lands: the next draft names the usual points first.
  await clock.advance(MAX_LOOK_MS)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(liveLine(decide(`${WEAK} now`), USUAL))
})

test('a read slower than the limit is given up; a later look reads the file again', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText()
  disk.readMs = 10 * MAX_LOOK_MS
  await start($, clock)
  await clock.advance(MAX_LOOK_MS)
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)

  // Its answer, landing late, is dropped.
  await clock.advance(10 * MAX_LOOK_MS)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(liveLine(decide(`${WEAK} now`)))

  // The file is unchanged, but it was never read in full: the next look reads it.
  disk.readMs = 0
  await turnEnds($, clock)
  expect(disk.reads).toBe(2)
  await type($, clock, WEAK)
  expect(last()).toBe(USUAL_LINE)
})

test('a usable snapshot that becomes unusable goes back to today, then forward again', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText()
  await start($, clock)
  await type($, clock, WEAK)
  expect(last()).toBe(USUAL_LINE)

  const steps: [string, string][] = [
    [snapshotText({ enough_data: false }), WEAK_LINE],
    [snapshotText(), USUAL_LINE],
    [snapshotText({ snapshot_version: 2 }), WEAK_LINE],
    [snapshotText({ weakest: ['plan'] }), '1.2/10 · add: plan, where'],
    [snapshotText({ weakest: ['speed', 42, null] }), WEAK_LINE],
    [snapshotText({ weakest: { context: 1 } }), WEAK_LINE],
    [snapshotText({ enough_data: 1 }), WEAK_LINE],
    [snapshotText({ snapshot_version: 1.0, weakest: ['goal'] }), WEAK_LINE], // goal is met: today's order
    ['﻿' + snapshotText(), WEAK_LINE], // a byte-order mark: not JSON to JSON.parse
    [snapshotText().trimEnd() + '\n\n  \n', USUAL_LINE],
    [snapshotText({ weakest: ['example', 'context'] }), '1.2/10 · add: example, context'],
  ]

  for (const [i, [text, line]] of steps.entries()) {
    disk.text = text
    disk.mtimeMs += 1
    await turnEnds($, clock)
    await type($, clock, `${WEAK} ${'.'.repeat(i + 1)}`)
    expect(last()?.split(' · ')[1]).toBe(line.split(' · ')[1])
  }
})

test('a refused stat, a failed read or a read of bytes means today, and the next look recovers', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText()
  await start($, clock)
  await type($, clock, WEAK)
  expect(last()).toBe(USUAL_LINE)

  // Refused (not missing): today's order.
  disk.statError = new Error('stat failed: EACCES')
  await turnEnds($, clock)
  await type($, clock, `${WEAK} .`)
  expect(last()).toBe(liveLine(decide(`${WEAK} .`)))

  // Allowed again, the file unchanged: read again and used.
  disk.statError = undefined
  const reads = disk.reads
  await turnEnds($, clock)
  expect(disk.reads).toBe(reads + 1)
  await type($, clock, `${WEAK} ..`)
  expect(last()).toBe(liveLine(decide(`${WEAK} ..`), USUAL))

  // Rewritten, then the read fails (the file went between the stat and the read).
  disk.mtimeMs += 1
  disk.readError = new Error('read failed: ENOENT')
  await turnEnds($, clock)
  await type($, clock, `${WEAK} ...`)
  expect(last()).toBe(liveLine(decide(`${WEAK} ...`)))

  // The read works again with the same stat: the failed read did not count as read.
  disk.readError = undefined
  await turnEnds($, clock)
  await type($, clock, `${WEAK} ....`)
  expect(last()).toBe(liveLine(decide(`${WEAK} ....`), USUAL))

  // A read that answers bytes, not text: today's order, no error.
  disk.mtimeMs += 1
  disk.readValue = { base64: btoa(snapshotText()) }
  await turnEnds($, clock)
  await type($, clock, `${WEAK} .....`)
  expect(last()).toBe(liveLine(decide(`${WEAK} .....`)))
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held this prompt/)
})

test('a stat with no version still reads only when the time or size changes', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText()
  disk.version = undefined
  await start($, clock)
  await turnEnds($, clock)
  await turnEnds($, clock)
  expect(disk.stats.length).toBe(3)
  expect(disk.reads).toBe(1)

  disk.text = snapshotText({ weakest: ['plan'] })
  await turnEnds($, clock)
  expect(disk.reads).toBe(2)
  await type($, clock, WEAK)
  expect(last()).toBe('1.2/10 · add: plan, where')
})

test('a snapshot that appears mid-chat is picked up when a turn ends', async ($, on) => {
  const { clock, disk, last } = engine(on)
  await start($, clock)
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)

  disk.text = snapshotText()
  await turnEnds($, clock)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(liveLine(decide(`${WEAK} now`), USUAL))
})

test('an environment that cannot be read means today, and the path is found on a later look', async ($, on) => {
  const { clock, disk, envFails, last } = engine(on)
  disk.text = snapshotText()
  envFails.now = true
  await start($, clock)
  expect(disk.stats).toEqual([])
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held this prompt/)
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toBeUndefined()

  envFails.now = false
  await turnEnds($, clock)
  expect(disk.stats).toEqual([FILE])
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(liveLine(decide(`${WEAK} now`), USUAL))
})

test('an empty HOME finds no snapshot, just as it writes no hold log', async ($, on) => {
  const { clock, disk, env, logs, last } = engine(on)
  disk.text = snapshotText()
  env.HOME = ''
  env.USERPROFILE = '/profiles/sam'
  await start($, clock)
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held this prompt/)
  expect(disk.stats).toEqual([])
  expect([...logs.keys()]).toEqual([])
})

test('a file exactly at the size limit is read; one byte more is not', async ($, on) => {
  const { clock, disk, last } = engine(on)
  const base = snapshotText()
  disk.text = base.trimEnd() + ' '.repeat(MAX_SNAPSHOT_BYTES - base.length) + '\n'
  expect(disk.text.length).toBe(MAX_SNAPSHOT_BYTES)
  await start($, clock)
  expect(disk.reads).toBe(1)
  await type($, clock, WEAK)
  expect(last()).toBe(USUAL_LINE)

  disk.text = `${disk.text} `
  disk.mtimeMs += 1
  await turnEnds($, clock)
  expect(disk.reads).toBe(1)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(liveLine(decide(`${WEAK} now`)))
})

test('a new chat id looks once; Enters in a known chat never look', async ($, on) => {
  const { clock, disk, chat } = engine(on)
  disk.text = snapshotText()

  await $.prompt.submit({ text: MIDDLING, ...TYPED })
  await clock.settle()
  await $.prompt.submit({ text: MIDDLING, ...TYPED })
  await clock.settle()
  expect(disk.stats.length).toBe(1)

  chat.id = 'chat-b'
  await $.prompt.submit({ text: MIDDLING, ...TYPED })
  await clock.settle()
  expect(disk.stats.length).toBe(2)
  expect(disk.reads).toBe(1) // unchanged file: one read in all

  chat.id = 'chat-a'
  await $.prompt.submit({ text: MIDDLING, ...TYPED })
  await clock.settle()
  expect(disk.stats.length).toBe(2)
})

test('rejections, "!!", small tasks and the log are the same with a snapshot', async ($, on) => {
  const { clock, disk, claude, tips, entries, last } = engine(on)
  disk.text = snapshotText({ weakest: [...POINTS].reverse() })
  await start($, clock)

  // A vague rejection: the reply panel, as without a snapshot.
  claude.last = 'Done. All 42 tests pass.'
  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toMatch(/what should change\?/)
  expect(await panelText($, /what is wrong, or what you want instead/)).toBeDefined()
  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toBeUndefined()
  claude.last = undefined
  await turnEnds($, clock)

  // A small task and a skipped hold: no tip, no panel, no live score.
  await type($, clock, 'rename getUser to fetchUser in src/api/user.ts')
  expect(last()).toBeUndefined()
  expect((await $.prompt.submit({ text: 'rename getUser to fetchUser in src/api/user.ts', ...TYPED })).drop).toBeUndefined()
  expect((await $.prompt.submit({ text: 'make a landing page !!', ...TYPED })).drop).toBeUndefined()
  expect(tips).toEqual([])

  expect(entries().map(({ t, session, ...rest }) => rest)).toEqual([
    { event: 'hold', kind: 'rejection' },
    { event: 'sent_same', via: 'enter' },
    { event: 'skip', ...facts(decide('make a landing page')) },
  ])
})

test('the desktop panel names the usual points first, like the terminal one', async ($, on) => {
  const { clock, disk } = engine(on)
  disk.text = snapshotText()
  await start($, clock)
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held this prompt/)

  const usual = toView(WEAK, decide(WEAK), USUAL)
  const today = toView(WEAK, decide(WEAK))
  expect(usual?.add).not.toBe(today?.add)

  const literal = (text: string) => new RegExp(text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))

  for (const surface of ['terminal', 'desktop'] as const) {
    expect(await panelText($, literal(usual!.add), surface)).toBeDefined()
    expect(await panelText($, literal(usual!.question), surface)).toBeDefined()
    expect(await panelText($, literal(today!.add), surface)).toBeUndefined()
  }
})
