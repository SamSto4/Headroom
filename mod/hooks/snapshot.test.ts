// The snapshot (hooks/snapshot.ts): the user's usual missing points, named first in
// the panel, the tip and the live score; read in the background, never on the Enter
// path or a key; built-in defaults (today's output) for anything not usable. Scores,
// verdicts, holds and the hold log never change with it.

import type { PromptEditInput, PromptEditResult, SessionInfo } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { toView } from '../components/view'
import { addLine, decide, endGoalQuestion, liveLine, orderMissing, tipLine, topMissing } from './gate'
import { facts } from './log'
import type { LogEntry } from './log'
import { score } from './rubric'
import type { Point } from './rubric'
import { MAX_LOOK_MS, MAX_SNAPSHOT_BYTES, parseSnapshot, snapshotPath } from './snapshot'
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

// What Python's build_snapshot writes (src/headroom/memory/snapshot.py).
const snapshotText = (fields: Record<string, unknown> = {}): string =>
  JSON.stringify({
    enough_data: true,
    generated_at: '2026-12-04T09:00:00Z',
    miss_rate: { goal: 0, where: 0.2, context: 0.9, done: 0.3, example: 0.8, constraints: 0.1, plan: 0.05 },
    rules_version: 1,
    snapshot_version: 1,
    tasks: 40,
    weakest: ['context', 'example', 'done', 'where', 'constraints', 'plan'],
    ...fields,
  }) + '\n'

type Engine = Parameters<TestBody>[0]
type On = Parameters<TestBody>[1]

// Stands for the engine: a clock only the test moves, a disk holding the snapshot
// (whose stat the test controls), the hold log, the status line and the toasts.
const engine = (on: On) => {
  const clock = mock.clock(on, { now: Date.UTC(2026, 11, 4, 9, 0, 0) })
  const disk = {
    text: undefined as string | undefined,
    mtimeMs: 1,
    kind: 'file' as 'file' | 'dir' | 'other',
    /** What a read returns when it differs from the whole file (caught mid-write). */
    readAs: undefined as string | undefined,
    /** The file's version as its stat gives it; undefined: the same as mtimeMs. */
    version: undefined as number | undefined,
    statMs: 0,
    stats: [] as string[],
    reads: 0,
    /** The most bytes each read asked for (undefined: the whole file). */
    readLengths: [] as (number | undefined)[],
  }
  const statuses: (string | undefined)[] = []
  const tips: string[] = []
  const logs = new Map<string, string>()
  const env: Record<string, string | undefined> = { HOME }
  // The OS the engine says it runs on; undefined: it cannot say (the call throws).
  const sys = { platform: 'macos' as SessionInfo['platform'] }

  on('session.id', () => ({ value: 'chat-a' }))
  on('session.messages', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('env.get', (_, e) => ({ value: env[e.name] }))
  on('session.info', () => {
    if (sys.platform === undefined) {
      throw new Error('no session info')
    }

    return { value: { transcriptPath: '/home/sam/.claude/projects/work/chat-a.jsonl', platform: sys.platform } }
  })
  on('fs.stat', async (_, e) => {
    disk.stats.push(posix(e.path))

    if (disk.statMs > 0) {
      await clock.sleep(disk.statMs)
    }

    if (posix(e.path) !== FILE || disk.text === undefined) {
      throw new Error(`stat ${posix(e.path)} failed: ENOENT`)
    }

    return {
      value: { kind: disk.kind, size: disk.text.length, mtimeMs: disk.mtimeMs, isLink: false, version: disk.version ?? disk.mtimeMs },
    }
  })
  on('fs.read', (_, e) => {
    if (posix(e.path) !== FILE) {
      // The hold log, read back once per chat memory (log.ts): only the snapshot's
      // reads are counted here.
      const log = logs.get(posix(e.path))

      if (log === undefined) {
        throw new Error(`read ${posix(e.path)} failed: ENOENT`)
      }

      return { value: log }
    }

    disk.reads += 1
    disk.readLengths.push(e.length)

    if (posix(e.path) !== FILE || disk.text === undefined) {
      throw new Error(`read ${posix(e.path)} failed: ENOENT`)
    }

    const text = disk.readAs ?? disk.text

    return { value: e.length === undefined ? text : text.slice(0, e.length) }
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

  const entries = (): LogEntry[] =>
    (logs.get(`${HOME}/.headroom/mod-log/chat-a.jsonl`) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(line => JSON.parse(line) as LogEntry)

  return { clock, disk, env, sys, statuses, tips, entries, last: () => statuses.at(-1) }
}

// Claude Code starting a chat, then the background look landing.
const start = async ($: Engine, clock: { settle: () => Promise<void> }) => {
  await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
  await clock.settle()
}

// Claude ending a turn, then the background look landing.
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

const panelText = async ($: Engine, pattern: RegExp | string) => {
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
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

test('pure: a usable snapshot gives its weak points; anything else gives null, never an error', async () => {
  expect(parseSnapshot(snapshotText())).toEqual({
    weakest: ['context', 'example', 'done', 'where', 'constraints', 'plan'],
    projects: [],
  })
  // Unknown names are dropped and repeats kept once, in the file's order.
  expect(parseSnapshot(snapshotText({ weakest: ['plan', 'speed', 'plan', 7, null, 'where'] }))).toEqual({
    weakest: ['plan', 'where'],
    projects: [],
  })

  const unusable = [
    '',
    '{',
    snapshotText().slice(0, 60), // cut short mid-write
    'null',
    '[]',
    '"where"',
    '42',
    snapshotText({ snapshot_version: 2 }),
    snapshotText({ snapshot_version: '1' }),
    snapshotText({ snapshot_version: undefined }),
    snapshotText({ enough_data: false }),
    snapshotText({ enough_data: 'yes' }),
    snapshotText({ weakest: 'context' }),
    snapshotText({ weakest: [] }),
    snapshotText({ weakest: ['speed', 'toString', '__proto__'] }),
  ]

  for (const text of unusable) {
    expect(parseSnapshot(text)).toBeNull()
  }

  expect(snapshotPath('/home/sam/.headroom')).toBe(FILE)
  expect(snapshotPath('/home/sam/.headroom/')).toBe(FILE)
  expect(snapshotPath('C:\\Users\\sam\\.headroom\\')).toBe('C:\\Users\\sam\\.headroom/snapshot.json')
})

test('pure: usual points come first; with none the lines are exactly as before', async () => {
  const weak = score(WEAK)
  const before = [...weak.missing]
  expect(weak.missing).toEqual(['where', 'done', 'context', 'constraints', 'example', 'plan'])

  // No snapshot, or an empty one: today's order and today's lines.
  for (const usual of [undefined, []]) {
    expect(orderMissing(weak, usual)).toEqual(weak.missing)
    expect(topMissing(weak, usual)).toEqual(['where', 'done'])
    expect(addLine(weak, usual)).toBe(addLine(weak))
    expect(tipLine(weak, usual)).toBe(tipLine(weak))
    expect(endGoalQuestion(weak, usual)).toBe('How will you check it worked?')
    expect(liveLine(decide(WEAK), usual)).toBe(WEAK_LINE)
  }

  // The user's usual points first, in their order, then the rest by priority.
  expect(orderMissing(weak, USUAL)).toEqual(['context', 'example', 'where', 'done', 'constraints', 'plan'])
  expect(topMissing(weak, USUAL)).toEqual(['context', 'example'])
  expect(addLine(weak, USUAL)).toBe('context (what happens with the web page now, and who is it for) and example (a sample of it, or "like X")')
  expect(tipLine(weak, USUAL)).toBe(`1.2/10. Tip: add ${addLine(weak, USUAL)}.`)
  expect(endGoalQuestion(weak, USUAL)).toBe('What is happening now that you want changed?')
  expect(liveLine(decide(WEAK), USUAL)).toBe(USUAL_LINE)

  // A usual point the prompt already meets is skipped; one usual point fills one slot.
  expect(topMissing(weak, ['goal', 'plan'])).toEqual(['plan', 'where'])
  expect(endGoalQuestion(weak, ['goal', 'plan'])).toBe('Should Claude show a plan before building?')
  // Repeats count once; none missing means today's order.
  expect(orderMissing(weak, ['plan', 'plan', 'where'])).toEqual(['plan', 'where', 'done', 'context', 'constraints', 'example'])
  expect(addLine(weak, ['goal'])).toBe(addLine(weak))
  expect(endGoalQuestion(weak, ['goal'])).toBe(endGoalQuestion(weak))

  // Display only: the score and its missing list never change.
  expect(weak.missing).toEqual(before)
  expect(decide(WEAK)).toEqual(decide(WEAK))

  // The panel: "add" and the question follow the usual points; rows and score do not.
  const today = toView(WEAK, decide(WEAK))
  const usual = toView(WEAK, decide(WEAK), USUAL)
  expect(usual?.add).toBe(addLine(weak, USUAL))
  expect(usual?.question).toBe(endGoalQuestion(weak, USUAL))
  expect({ ...usual, add: today?.add, question: today?.question }).toEqual(today)
  expect(toView(WEAK, decide(WEAK), [])).toEqual(today)
})

test('with a snapshot the panel, the tip and the live score name the usual points first', async ($, on) => {
  const { clock, disk, tips, last } = engine(on)
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  await start($, clock)

  await type($, clock, WEAK)
  expect(last()).toBe(USUAL_LINE)

  const held = await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)
  expect(await panelText($, `${addLine(score(WEAK), USUAL)}. What is happening now that you want changed?`)).toBeDefined()
  expect(await panelText($, addLine(score(WEAK)))).toBeUndefined()

  const tipped = await $.prompt.submit({ text: MIDDLING, ...TYPED })
  expect(tipped.drop).toBeUndefined()
  expect(tips).toEqual([tipLine(score(MIDDLING), ['context', 'example'])])
  expect(tips[0]).toMatch(/^3\.8\/10\. Tip: add example \(/)
})

test('without a usable snapshot the output is exactly as today', async ($, on) => {
  const { clock, disk, tips, last } = engine(on)
  const unusable = [
    undefined, // no file
    snapshotText({ snapshot_version: 2 }),
    snapshotText({ enough_data: false }),
    snapshotText().slice(0, 40), // partial
    'not json',
  ]

  for (const text of unusable) {
    disk.text = text
    disk.mtimeMs += 1
    await turnEnds($, clock)

    await type($, clock, WEAK)
    expect(last()).toBe(WEAK_LINE)
  }

  const held = await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)
  expect(await panelText($, `${addLine(score(WEAK))}. How will you check it worked?`)).toBeDefined()

  await $.prompt.submit({ text: MIDDLING, ...TYPED })
  expect(tips).toEqual([tipLine(score(MIDDLING))])
})

test('scores, verdicts, holds and the hold log are the same with a snapshot', async ($, on) => {
  const { clock, disk, entries } = engine(on)
  disk.text = snapshotText({ weakest: ['plan', 'example', 'context'] })
  await start($, clock)
  const DASHBOARD = 'build me a dashboard for the sales team'

  expect((await $.prompt.submit({ text: DASHBOARD, ...TYPED })).drop).toMatch(/held this prompt/)
  expect((await $.prompt.submit({ text: MIDDLING, ...TYPED })).drop).toBeUndefined()
  expect((await $.prompt.submit({ text: 'make a landing page !!', ...TYPED })).drop).toBeUndefined()

  // What the log holds is what the rules alone give: the missing points keep the
  // rubric's order, never the snapshot's.
  const log = entries().map(({ t, session, ...rest }) => rest)
  expect(log).toEqual([
    { event: 'hold', ...facts(decide(DASHBOARD)) },
    { event: 'sent_edited', verdict: 'nudge', ...facts(decide(MIDDLING)) },
    { event: 'tip', ...facts(decide(MIDDLING)) },
    { event: 'skip', ...facts(decide('make a landing page')) },
  ])
  expect(log[0]?.missing).toEqual(score(DASHBOARD).missing.slice(0, 3))
  expect(log[0]?.missing).not.toEqual(orderMissing(score(DASHBOARD), ['plan', 'example', 'context']).slice(0, 3))
})

test('the file is read once, then only when its time, size or version changes', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  await start($, clock)
  expect(disk.reads).toBe(1)

  // Turns end with the file unchanged: a stat each, no read.
  await turnEnds($, clock)
  await turnEnds($, clock)
  expect(disk.stats.length).toBe(3)
  expect(disk.reads).toBe(1)

  // An ingest rewrote it: read again, the new order shows.
  disk.text = snapshotText({ weakest: ['plan'] })
  disk.mtimeMs += 1
  await turnEnds($, clock)
  expect(disk.reads).toBe(2)
  await type($, clock, WEAK)
  expect(last()).toBe('1.2/10 · add: plan, where')

  // Deleted: back to today's order.
  disk.text = undefined
  await turnEnds($, clock)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(WEAK_LINE)
})

test('a size or version change alone means a new read', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  await start($, clock)
  expect(disk.reads).toBe(1)

  // Rewritten within one tick of a coarse clock: the same time, another size.
  disk.text = snapshotText({ weakest: ['plan'] })
  await turnEnds($, clock)
  expect(disk.reads).toBe(2)
  await type($, clock, WEAK)
  expect(last()).toBe('1.2/10 · add: plan, where')

  // The same time and size, a new version.
  disk.text = snapshotText({ weakest: ['done'] })
  disk.version = 2
  await turnEnds($, clock)
  expect(disk.reads).toBe(3)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(liveLine(decide(`${WEAK} now`), ['done']))
})

test('a file that is not JSON is read once, then again only when it changes', async ($, on) => {
  const { clock, disk, last } = engine(on)
  // Caught half written (Python never leaves one; another writer might).
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  disk.readAs = disk.text.slice(0, 50)
  await start($, clock)
  await turnEnds($, clock)
  await turnEnds($, clock)
  expect(disk.stats.length).toBe(3)
  expect(disk.reads).toBe(1)
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)

  for (const text of ['not json at all', '']) {
    disk.text = text
    disk.readAs = undefined
    disk.mtimeMs += 1
    const reads = disk.reads
    await turnEnds($, clock)
    await turnEnds($, clock)
    await turnEnds($, clock)
    expect(disk.reads).toBe(reads + 1)
    await type($, clock, WEAK)
    expect(last()).toBe(WEAK_LINE)
  }

  // Written in full: its stat changed, so it is read and used.
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  disk.mtimeMs += 1
  await turnEnds($, clock)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(USUAL_LINE)
})

test('a look asked for while one is under way runs once more after it', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  disk.statMs = 1000
  await start($, clock)
  // Claude ends a turn while the first stat is still out: no second stat yet.
  await turnEnds($, clock)
  expect(disk.stats.length).toBe(1)

  // The first look lands on the old file, then the second look starts.
  await clock.advance(1000)
  expect(disk.reads).toBe(1)
  expect(disk.stats.length).toBe(2)

  // An ingest rewrote the file meanwhile: the second look reads it.
  disk.text = snapshotText({ weakest: ['plan'] })
  disk.mtimeMs += 1
  await clock.advance(1000)
  expect(disk.reads).toBe(2)
  await type($, clock, WEAK)
  expect(last()).toBe('1.2/10 · add: plan, where')
})

test('a look that never ends is given up, so later looks still run', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  // A stat that does not answer for a very long time.
  disk.statMs = 1e9
  await start($, clock)
  await clock.advance(MAX_LOOK_MS)
  disk.statMs = 0

  // Given up: the next turn looks again and the snapshot is used.
  await turnEnds($, clock)
  expect(disk.stats.length).toBe(2)
  expect(disk.reads).toBe(1)
  await type($, clock, WEAK)
  expect(last()).toBe(USUAL_LINE)

  // The given-up look answering at last changes nothing (here: the file it would
  // find missing); the next look decides.
  disk.text = undefined
  await clock.advance(1e9)
  expect(disk.reads).toBe(1)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(USUAL_LINE)
  await turnEnds($, clock)
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)
})

test('a whole file that is not usable yet is not read again until it changes', async ($, on) => {
  const { clock, disk, last } = engine(on)

  for (const text of [snapshotText({ enough_data: false }), snapshotText({ snapshot_version: 2 })]) {
    disk.text = text
    disk.mtimeMs += 1
    const reads = disk.reads
    await turnEnds($, clock)
    await turnEnds($, clock)
    await turnEnds($, clock)
    expect(disk.reads).toBe(reads + 1)
    await type($, clock, WEAK)
    expect(last()).toBe(WEAK_LINE)
  }

  // Then the user reaches enough tasks: the rewritten file is read and used.
  disk.text = snapshotText({ weakest: ['context', 'example'] })
  disk.mtimeMs += 1
  await turnEnds($, clock)
  await type($, clock, `${WEAK} now`)
  expect(last()).toBe(USUAL_LINE)
})

test('a folder or a huge file means defaults and no read', async ($, on) => {
  const { clock, disk, last } = engine(on)
  disk.text = snapshotText()
  disk.kind = 'dir'
  await start($, clock)
  disk.kind = 'file'
  disk.text = snapshotText({ padding: 'x'.repeat(MAX_SNAPSHOT_BYTES) })
  disk.mtimeMs += 1
  await turnEnds($, clock)
  expect(disk.stats.length).toBe(2)
  expect(disk.reads).toBe(0)
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)
})

test('a read takes no more than the size limit, even if the file grew after its stat', async ($, on) => {
  const { clock, disk, last } = engine(on)
  // Small at the stat; swapped for a huge one before the read.
  disk.text = snapshotText()
  disk.readAs = snapshotText({ padding: 'x'.repeat(4 * MAX_SNAPSHOT_BYTES) })
  await start($, clock)
  expect(disk.readLengths).toEqual([MAX_SNAPSHOT_BYTES + 1])
  await type($, clock, WEAK)
  expect(last()).toBe(WEAK_LINE)
})

test('no HOME: USERPROFILE (Windows) is used, the way the hold log finds the folder', async ($, on) => {
  const { clock, disk, env } = engine(on)
  env.HOME = undefined
  // (An absolute path on the computer running the test; on Windows it is C:\\Users\\<you>.)
  env.USERPROFILE = '/profiles/sam/'
  await start($, clock)
  expect(disk.stats).toEqual(['/profiles/sam/.headroom/snapshot.json'])
})

// The mod looks in the folder Python writes to (ingest/reader.py data_dir()).
test('HEADROOM_DATA moves the folder, as it moves Python\'s', async ($, on) => {
  const { clock, disk, env } = engine(on)
  env.HEADROOM_DATA = '/data/headroom/'
  await start($, clock)
  expect(disk.stats).toEqual(['/data/headroom/snapshot.json'])
})

test('HEADROOM_DATA starting with ~ is under the home folder, as Python expands it', async ($, on) => {
  const { clock, disk, env } = engine(on)
  env.HEADROOM_DATA = '~/hr-test'
  await start($, clock)
  expect(disk.stats).toEqual(['/home/sam/hr-test/snapshot.json'])
})

test('an empty HEADROOM_DATA is ignored, as Python ignores it', async ($, on) => {
  const { clock, disk, env } = engine(on)
  env.HEADROOM_DATA = ''
  await start($, clock)
  expect(disk.stats).toEqual([FILE])
})

test('on a Mac: HOME, even when USERPROFILE is set', async ($, on) => {
  const { clock, disk, env } = engine(on)
  env.USERPROFILE = '/profiles/sam'
  await start($, clock)
  expect(disk.stats).toEqual([FILE])
})

test('on Windows: USERPROFILE, as Python\'s Path.home(), even when HOME is set (Git Bash)', async ($, on) => {
  const { clock, disk, env, sys } = engine(on)
  sys.platform = 'windows'
  env.HOME = '/c/Users/yoshi'
  env.USERPROFILE = '/profiles/yoshi/'
  await start($, clock)
  expect(disk.stats).toEqual(['/profiles/yoshi/.headroom/snapshot.json'])
})

test('on Windows with no USERPROFILE: HOME', async ($, on) => {
  const { clock, disk, sys } = engine(on)
  sys.platform = 'windows'
  await start($, clock)
  expect(disk.stats).toEqual([FILE])
})

test('an engine that cannot say its OS: HOME first, as before', async ($, on) => {
  const { clock, disk, env, sys } = engine(on)
  sys.platform = undefined
  env.USERPROFILE = '/profiles/sam'
  await start($, clock)
  expect(disk.stats).toEqual([FILE])
})

test('never looked at on a key, never waited for at Enter', async ($, on) => {
  const { clock, disk } = engine(on)
  disk.text = snapshotText()

  // Typing alone never touches the disk.
  await type($, clock, WEAK)
  await type($, clock, `${WEAK} for the`)
  await type($, clock, `${WEAK} for the menu`)
  expect(disk.stats).toEqual([])

  // A slow disk: the first Enter of a chat starts a look but does not wait for it.
  disk.statMs = 60_000
  const held = await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(held.drop).toMatch(/held this prompt.*checked in 0 ms/)
  expect(disk.stats.length).toBe(1)
  expect(disk.reads).toBe(0)

  // More Enters in the same chat start no new look.
  disk.statMs = 0
  await clock.settle()
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toBeUndefined()
  await $.prompt.submit({ text: MIDDLING, ...TYPED })
  await clock.settle()
  expect(disk.stats.length).toBe(1)
})
