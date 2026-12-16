// The Enter check's time limit: it fails open (any error or timeout lets the prompt
// through) and stays under 300 ms. Each call the check waits for is made to never answer, in turn:
// the prompt must still go through, once, with no hold left on screen or in the chat's memory.
// The same holds when a call fails at once instead (`world.broken`), and the Enter check never
// starts a program or reaches the network.

import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { decide, HOLD_NOTE } from './gate'
import { MAX_LOG_BYTES } from './log'
import { ENTER_BUDGET_MS, LOG_READ_MS } from './register'
import { posix } from './test-paths'

const TYPED = { origin: { kind: 'composer' }, wait: false } as const
const HOME = '/home/sam'
const LOG_PATH = `${HOME}/.headroom/mod-log/chat-a.jsonl`
const CATALOG = JSON.stringify({
  version: 1,
  nudges: [
    {
      id: 'grill-me-before-build',
      skill: 'grill-me',
      when: { metric: 'complex_prompt_missing_plan', op: '==', value: true },
      cooldown_prompts: 1,
      max_per_session: 5,
      holdout: 0,
      message: 'use grill-me',
    },
  ],
})

// Held (under 3 points), held again as a different text, and sent with a tip (3-4 points).
const WEAK = "Let's make a web page for the bakery"
const WEAK_TOO = "Let's make an invoice tracker for the shop"
const TIPPED = 'Add a dark mode toggle to the settings page so users can switch themes, keep the current colours'

type Engine = Parameters<TestBody>[0]
type Stuck = 'session.id' | 'session.messages' | 'state.set' | 'fs.write' | 'fs.read' | 'session.usage' | 'ui.toast' | undefined


const engine = (on: On) => {
  // A refused Enter timer or sleep: the engine refuses the dispatch, so a timer's callback never
  // runs and a sleep rejects. Registered before the mock clock, which answers every wait itself.
  on('clock.after', { ms: ENTER_BUDGET_MS }, (_, e, next) => (world.isAfterRefused ? { deny: 'clock.after refused' } : next(e)))
  on('clock.sleep', { ms: ENTER_BUDGET_MS }, (_, e, next) => (world.isSleepRefused ? { deny: 'clock.sleep refused' } : next(e)))
  const clock = mock.clock(on, { now: Date.UTC(2026, 11, 6, 9, 0, 0) })
  const files = new Map<string, string>([[`${HOME}/.headroom/nudges.json`, CATALOG]])
  const sent: string[] = []
  const state = new Map<string, unknown>()
  const statuses: (string | undefined)[] = []
  // The call that does not answer (until `release`), or undefined for a healthy engine.
  const waiting: (() => void)[] = []
  const world = {
    stuck: undefined as Stuck,
    /** Only a state.set of this key, or an fs.read of this path, is stuck (all of them when undefined). */
    stuckKey: undefined as string | undefined,
    /** Only the first matching call is stuck; later ones answer. */
    stuckOnce: false,
    /** The call that fails at once (refused), the next time it is made; then it answers again. */
    broken: undefined as Stuck,
    /** Only a state.set of this key with a value (not a clear) fails (any when undefined). */
    brokenKey: undefined as string | undefined,
    /** The Enter check's `$.clock.after` is refused: its callback never runs. */
    isAfterRefused: false,
    /** The Enter check's `$.clock.sleep` is refused: it rejects at once. */
    isSleepRefused: false,
    /** Claude's last message, or none. */
    claudeLast: undefined as string | undefined,
    /** The chat the next prompt is typed in. */
    chatId: 'chat-a',
    /** The stuck call answers at last, as a slow disk or a slow engine would. */
    release: () => {
      world.stuck = undefined
      waiting.splice(0).forEach(go => go())
    },
  }
  // Every program started and every address fetched: the Enter check must start and fetch none.
  const runs: unknown[] = []
  const fetches: unknown[] = []
  on('process.run', (_, e) => {
    runs.push(e)

    return { value: { exitCode: 0, stdout: '', stderr: '' } as never }
  })
  on('http.fetch', (_, e) => {
    fetches.push(e)
    throw new Error('no network in tests')
  })
  const or = <T>(name: Stuck, answer: () => T | Promise<T>, key?: string, hasValue = true): T | Promise<T> => {
    if (world.broken === name && hasValue && (world.brokenKey === undefined || world.brokenKey === key)) {
      world.broken = undefined

      // The engine refuses the call: the mod's await rejects, as for a refused panel write.
      return { deny: `${name} refused` } as T
    }

    if (world.stuck !== name || (world.stuckKey !== undefined && world.stuckKey !== key)) {
      return answer()
    }

    if (world.stuckOnce) {
      world.stuck = undefined
    }

    return new Promise<T>(resolve => waiting.push(() => resolve(answer())))
  }

  on('session.id', () => or('session.id', () => ({ value: world.chatId })))
  on('session.cwd', () => ({ value: '/Users/sam/app' }))
  on('session.messages', () =>
    or('session.messages', () => ({
      value: world.claudeLast === undefined ? [] : [{ role: 'assistant', text: world.claudeLast, toolUses: [] }],
    })),
  )
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.usage', () =>
    or('session.usage', () => ({
      value: { startedAt: 0, context: { window: 200000, percent: 30 }, rateLimits: [{ kind: 'five_hour', percentUsed: 10 }] },
    })),
  )
  on('command.list', () => ({ value: [{ name: 'grill-me', description: '', source: 'user' }] }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? HOME : undefined }))
  on('fs.stat', (_, e) => {
    throw new Error(`stat ${posix(e.path)} failed: ENOENT`)
  })
  // How many times each file was read (a read that hangs counts once, when it starts).
  const reads = new Map<string, number>()
  on('fs.read', (_, e) => {
    reads.set(posix(e.path), (reads.get(posix(e.path)) ?? 0) + 1)

    return or(
      'fs.read',
      () => {
        const text = files.get(posix(e.path))

        if (text === undefined) {
          throw new Error(`read ${posix(e.path)} failed: ENOENT`)
        }

        // Cut to the range asked for, as the host does (the test files are plain ASCII).
        const start = e.offset ?? 0

        return { value: text.slice(start, e.length === undefined ? undefined : start + e.length) }
      },
      posix(e.path),
    )
  })
  on('fs.write', (_, e) =>
    or('fs.write', () => {
      files.set(posix(e.path), e.text)

      return { value: undefined }
    }),
  )
  on('ui.status', (_, e) => {
    statuses.push((e as { text?: string }).text)

    return { value: undefined }
  })
  on('ui.toast', () => or('ui.toast', () => ({ value: undefined })))
  on('state.set', (_, e, next) =>
    or(
      'state.set',
      () => {
        state.set(e.key, e.value)

        return next(e)
      },
      e.key,
      e.value !== null && e.value !== undefined,
    ),
  )
  on('prompt.submit', (_, e) => {
    sent.push(e.text)

    return { text: e.text }
  })
  on('prompt.edit', (_, e) => ({ text: e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end), cursor: e.start + e.inputText.length }))
  on('turn.complete', (_, e) => ({ text: e.answer }))

  const nudges = () =>
    (files.get(LOG_PATH) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(l => JSON.parse(l) as { event: string })
      .filter(l => l.event.startsWith('nudge'))
  const log = () =>
    (files.get(LOG_PATH) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(l => JSON.parse(l) as { event: string; via?: string; recalled?: string[] })
      .filter(l => !l.event.startsWith('nudge'))

  const logOf = (id: string) =>
    (files.get(`${HOME}/.headroom/mod-log/${id}.jsonl`) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(l => JSON.parse(l) as { event: string; via?: string })
      .filter(l => !l.event.startsWith('nudge'))

  const readsOf = (path: string) => reads.get(path) ?? 0

  return { clock, files, sent, state, statuses, world, log, logOf, nudges, readsOf, runs, fetches }
}

const submit = ($: Engine, text: string) => $.prompt.submit({ text, ...TYPED })

test('the test prompts are what the tests say they are, and the limit is under 300 ms', () => {
  expect(decide(WEAK).verdict).toBe('hold')
  expect(decide(WEAK_TOO).verdict).toBe('hold')
  expect(decide(TIPPED).verdict).toBe('nudge')
  expect(ENTER_BUDGET_MS).toBeGreaterThan(0)
  expect(ENTER_BUDGET_MS).toBeLessThan(300)
  // The hold waits for the log's first read: its bound plus a slow normal check (35 ms) fits.
  expect(LOG_READ_MS + 35).toBeLessThan(ENTER_BUDGET_MS)
})

test('a healthy check is not changed by the limit: held, and time passing afterwards does nothing', async ($, on) => {
  const { clock, sent, state } = engine(on)
  const held = await submit($, WEAK)
  await clock.settle()
  expect(held.drop).toContain(HOLD_NOTE)
  expect(sent).toEqual([])
  await clock.advance(10 * ENTER_BUDGET_MS)
  expect(sent).toEqual([])
  expect(state.get('held')).not.toBeNull()
  // Enter again sends it, once.
  expect((await submit($, WEAK)).drop).toBeUndefined()
  await clock.advance(10 * ENTER_BUDGET_MS)
  expect(sent).toEqual([WEAK])
})

for (const stuck of ['session.id', 'session.messages', 'state.set', 'fs.write', 'session.usage'] as const) {
  for (const text of [WEAK, TIPPED, `${WEAK}!!`]) {
    // Not every call is on every path (a "!!" prompt never reads usage): such a case answers
    // early, and must still answer the way a healthy check would.
    test(`${stuck} does not answer: "${text.slice(0, 24)}..." is never held and goes through once`, async ($, on) => {
      const { clock, sent, world } = engine(on)
      world.stuck = stuck
      let result: { drop?: string } | undefined
      const waiting = submit($, text).then(r => {
        result = r
      })
      await clock.advance(ENTER_BUDGET_MS - 1)
      const early = result
      await clock.advance(1)
      await waiting
      // A healthy path may answer before the limit (the stuck call is not on every path), but a
      // prompt is never held by a check that could not finish, and never sent twice.
      expect(result?.drop).toBeUndefined()
      expect(sent).toEqual([text.replace(/!!$/, '')])
      await clock.advance(10 * ENTER_BUDGET_MS)
      expect(sent.length).toBe(1)

      if (early !== undefined) {
        expect(early.drop).toBeUndefined()
      }
    })
  }
}

// Every read never answers (the hold log and the nudge catalog): the log read gives up well inside
// the limit, so the check still ends in time and decides as a healthy one would.
for (const text of [WEAK, TIPPED, `${WEAK}!!`]) {
  test(`fs.read does not answer: "${text.slice(0, 24)}..." is decided in time, as a healthy check would`, async ($, on) => {
    const { clock, sent, world } = engine(on)
    world.stuck = 'fs.read'
    let result: { drop?: string } | undefined
    const waiting = submit($, text).then(r => {
      result = r
    })
    await clock.advance(ENTER_BUDGET_MS - 1)
    // Decided before the limit (checked before waiting, so a check that hangs fails here).
    expect(sent).toEqual(text === WEAK ? [] : [text.replace(/!!$/, '')])
    expect(result).not.toBeUndefined()
    await waiting
    expect(result?.drop === undefined ? 'sent' : result.drop).toContain(text === WEAK ? HOLD_NOTE : 'sent')
    await clock.advance(10 * ENTER_BUDGET_MS)
    expect(sent.length).toBe(text === WEAK ? 0 : 1)
  })
}

test('nothing is sent before the time is up, and the prompt goes at the limit', async ($, on) => {
  const { clock, sent, world } = engine(on)
  // Claude's last message is read on every path for a typed task.
  world.stuck = 'session.messages'
  let result: { drop?: string } | undefined
  const waiting = submit($, WEAK).then(r => {
    result = r
  })
  await clock.advance(ENTER_BUDGET_MS - 1)
  expect(result).toBeUndefined()
  expect(sent).toEqual([])
  await clock.advance(1)
  await waiting
  expect(result?.drop).toBeUndefined()
  expect(sent).toEqual([WEAK])
})

for (const stuck of ['session.messages', 'state.set', 'fs.write', 'session.usage'] as const) {
  test(`${stuck} answers after the time ran out: the late check changes nothing`, async ($, on) => {
    const { clock, sent, state, statuses, world, nudges } = engine(on)
    world.stuck = stuck
    const waiting = submit($, WEAK)
    await clock.advance(ENTER_BUDGET_MS)
    expect((await waiting).drop).toBeUndefined()
    await clock.settle()
    const before = nudges().length
    world.release()
    await clock.settle()
    await clock.advance(10 * ENTER_BUDGET_MS)
    // Sent once; no panel or status came back; no nudge was decided or counted late.
    expect(sent).toEqual([WEAK])
    expect(state.get('held') ?? null).toBeNull()
    expect(statuses.at(-1)).toBeUndefined()
    expect(nudges().length).toBe(before)
    // The next weak prompt is held as normal, with its nudge.
    expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
    await clock.settle()
    expect(state.get('held')).not.toBeNull()
  })
}

test('a panel left by an earlier Enter closes when the Enter that sends the prompt runs out of time', async ($, on) => {
  const { clock, sent, state, statuses, world, log } = engine(on)
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect(state.get('held')).not.toBeNull()
  // Enter again, and this time Claude's last message cannot be read in time.
  world.stuck = 'session.messages'
  const waiting = submit($, WEAK)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  await clock.settle()
  expect(sent).toEqual([WEAK])
  expect(state.get('held') ?? null).toBeNull()
  expect(statuses.at(-1)).toBeUndefined()
  // The next prompt is not taken as an edit of the held one.
  world.release()
  await clock.settle()
  expect((await submit($, TIPPED)).drop).toBeUndefined()
  await clock.settle()
  expect(log().map(l => l.event)).not.toContain('sent_edited')
})

test('a hold that was half made when the time ran out is taken back: no panel, no status, held next time', async ($, on) => {
  const { clock, sent, state, statuses, world, log } = engine(on)
  // The log write hangs: by then the panel is open and the chat remembers the hold.
  world.stuck = 'fs.write'
  const waiting = submit($, WEAK)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  expect(sent).toEqual([WEAK])
  await clock.settle()
  expect(state.get('held') ?? null).toBeNull()
  expect(statuses.at(-1)).toBeUndefined()

  // The engine is healthy again: the same weak prompt is held as if for the first time, and
  // another weak prompt is held too. In the log the timed-out hold is answered, not left open.
  world.stuck = undefined
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect((await submit($, WEAK)).drop).toBeUndefined()
  await clock.settle()
  expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect(sent).toEqual([WEAK, WEAK])
  expect(log().map(l => [l.event, l.via])).toEqual([
    ['hold', undefined],
    ['sent_same', 'timeout'],
    ['hold', undefined],
    ['sent_same', 'enter'],
    ['hold', undefined],
  ])
})

test('usage never answers on a held prompt: the hold is taken back and the log says it was sent', async ($, on) => {
  const { clock, sent, state, world, log } = engine(on)
  // The nudge reads usage after the hold was drawn and logged.
  world.stuck = 'session.usage'
  const waiting = submit($, WEAK)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  await clock.settle()
  expect(sent).toEqual([WEAK])
  expect(state.get('held') ?? null).toBeNull()
  expect(log().map(l => [l.event, l.via])).toEqual([
    ['hold', undefined],
    ['sent_same', 'timeout'],
  ])
})

test('a slash command is passed on untouched when its bookkeeping never answers', async ($, on) => {
  const { clock, sent, world } = engine(on)
  world.stuck = 'session.id'
  const waiting = $.prompt.submit({ text: '/echo wow!!', command: { name: 'echo', args: 'wow!!' }, ...TYPED } as never)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  expect(sent).toEqual(['/echo wow!!'])
})

// A weak prompt that names its place, and a follow-up on the same subject that does not: the
// follow-up's tip names Where as given earlier only if the first prompt reached the chat's memory.
const PLACED = 'build the invoice tracker in src/app/invoices/page.tsx'
const FOLLOW_UP = 'Add sorting by date to the invoice tracker, keep the current colours, done when the newest invoice is first'

for (const stuck of ['state.set', 'session.messages'] as const) {
  test(`a prompt sent because ${stuck} ran out of time is remembered for the chat, like any sent prompt`, async ($, on) => {
    const { clock, sent, world, log } = engine(on)
    expect(decide(PLACED).verdict).toBe('hold')
    expect(decide(FOLLOW_UP).verdict).toBe('nudge')
    world.stuck = stuck
    const waiting = submit($, PLACED)
    await clock.advance(ENTER_BUDGET_MS)
    expect((await waiting).drop).toBeUndefined()
    world.release()
    await clock.settle()
    expect(sent).toEqual([PLACED])
    expect((await submit($, FOLLOW_UP)).drop).toBeUndefined()
    await clock.settle()
    expect(log().find(l => l.event === 'tip')?.recalled).toEqual(['where'])
  })
}

test('an earlier hold is answered in the log when the next Enter runs out of time', async ($, on) => {
  const { clock, world, log } = engine(on)
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  // A different prompt reads Claude's last message, which never answers.
  world.stuck = 'session.messages'
  const waiting = submit($, WEAK_TOO)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  world.release()
  await clock.settle()
  expect(log().map(l => [l.event, l.via])).toEqual([
    ['hold', undefined],
    ['sent_edited', 'timeout'],
  ])
})

test('an earlier hold whose panel an edit closed is still answered when the next Enter runs out of time', async ($, on) => {
  const { clock, state, world, log } = engine(on)
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  // Claude Code put the held prompt back in the box; the edit makes it good enough, so the panel closes.
  const added = ' in site/index.html, done when it shows the menu, keep it plain'
  await ($.prompt as unknown as { edit: (e: unknown) => Promise<unknown> }).edit({
    origin: { kind: 'composer' },
    text: WEAK,
    cursor: WEAK.length,
    start: WEAK.length,
    end: WEAK.length,
    inputText: added,
  })
  await clock.advance(1000)
  await clock.settle()
  expect(state.get('held') ?? null).toBeNull()
  world.stuck = 'session.messages'
  const waiting = submit($, WEAK + added)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  world.release()
  await clock.settle()
  expect(log().map(l => [l.event, l.via]).at(-1)).toEqual(['sent_edited', 'timeout'])
})

test('resending the held text when its log write runs out of time leaves one follow-up, not two', async ($, on) => {
  const { clock, world, log } = engine(on)
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  // The held-key path writes sent_same itself; that write is what never answers.
  world.stuck = 'fs.write'
  const waiting = submit($, WEAK)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  world.release()
  await clock.settle()
  expect(log().map(l => [l.event, l.via])).toEqual([
    ['hold', undefined],
    ['sent_same', 'enter'],
  ])
})

// A late Enter only undoes its own hold and panel; the rejection rollback.
const THIRD = "Let's make a recipe page for the cafe"
const STATUS = 'held · Enter again to send'

test('a newer prompt\'s panel stays when an older Enter runs out of time', async ($, on) => {
  const { clock, state, statuses, world, log } = engine(on)
  expect(decide(THIRD).verdict).toBe('hold')
  // Only the older check's read of Claude's last message is stuck; the newer check is healthy and held.
  world.stuck = 'session.messages'
  world.stuckOnce = true
  const older = submit($, WEAK)
  await clock.settle()
  expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  await clock.advance(ENTER_BUDGET_MS)
  expect((await older).drop).toBeUndefined()
  world.release()
  await clock.settle()
  expect((state.get('held') as { fullPrompt?: string } | null)?.fullPrompt).toBe(WEAK_TOO)
  expect(statuses.at(-1)).toBe(STATUS)
  expect((await submit($, WEAK_TOO)).drop).toBeUndefined()
  await clock.settle()
  expect(log().map(l => [l.event, l.via])).toEqual([
    ['hold', undefined],
    ['sent_same', 'enter'],
  ])
})

test('an older Enter that times out does not answer a newer hold', async ($, on) => {
  const { clock, world, log } = engine(on)
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  world.stuck = 'session.messages'
  world.stuckOnce = true
  const older = submit($, WEAK_TOO)
  await clock.settle()
  expect((await submit($, THIRD)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  await clock.advance(ENTER_BUDGET_MS)
  expect((await older).drop).toBeUndefined()
  world.release()
  await clock.settle()
  // THIRD's hold is still the one waiting: Enter again answers it.
  expect((await submit($, THIRD)).drop).toBeUndefined()
  await clock.settle()
  expect(log().map(l => [l.event, l.via])).toEqual([
    ['hold', undefined],
    ['hold', undefined],
    ['sent_same', 'enter'],
  ])
})

test('a late panel draw does not cover a newer panel', async ($, on) => {
  const { clock, state, world } = engine(on)
  // Only the older check's panel draw is stuck.
  world.stuck = 'state.set'
  world.stuckKey = 'held'
  world.stuckOnce = true
  const older = submit($, WEAK)
  await clock.settle()
  expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  await clock.advance(ENTER_BUDGET_MS)
  expect((await older).drop).toBeUndefined()
  world.release()
  await clock.settle()
  expect((state.get('held') as { fullPrompt?: string } | null)?.fullPrompt).toBe(WEAK_TOO)
})

for (const next of ['try again', 'no, not like that']) {
  test(`a held vague rejection is taken back when the time runs out: "${next}" is held next`, async ($, on) => {
    const { clock, sent, world } = engine(on)
    world.claudeLast = 'Done. All 42 tests pass.'
    expect(decide('no, not like that', world.claudeLast).role).toBe('vague_rejection')
    world.stuck = 'state.set'
    world.stuckKey = 'held'
    const waiting = submit($, 'no, not like that')
    await clock.advance(ENTER_BUDGET_MS)
    expect((await waiting).drop).toBeUndefined()
    world.release()
    await clock.settle()
    expect(sent).toEqual(['no, not like that'])
    // The chat holds a rejection once: the timed-out one did not use that up, nor its key.
    expect((await submit($, next)).drop).toMatch(/what should change\?/)
  })
}

// The earlier hold and the rollback are per chat, not global.
test('a timed-out prompt in another chat does not answer this chat\'s hold', async ($, on) => {
  const { clock, world, logOf } = engine(on)
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  world.chatId = 'chat-b'
  world.stuck = 'session.messages'
  const waiting = submit($, TIPPED)
  await clock.advance(ENTER_BUDGET_MS)
  expect((await waiting).drop).toBeUndefined()
  world.release()
  await clock.settle()
  expect(logOf('chat-a').map(l => l.event)).toEqual(['hold'])
})

test('an older hold rolled back in one chat leaves no orphan follow-up when another chat holds meanwhile', async ($, on) => {
  const { clock, world, logOf } = engine(on)
  world.stuck = 'state.set'
  world.stuckKey = 'held'
  world.stuckOnce = true
  const older = submit($, WEAK)
  await clock.settle()
  world.chatId = 'chat-b'
  expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  await clock.advance(ENTER_BUDGET_MS)
  expect((await older).drop).toBeUndefined()
  world.release()
  await clock.settle()
  world.chatId = 'chat-a'
  expect((await submit($, TIPPED)).drop).toBeUndefined()
  await clock.settle()
  expect(logOf('chat-a').map(l => l.event)).not.toContain('sent_edited')
})

// ---------- a call that fails at once (any error lets the prompt through) ----------

test('the held panel cannot be drawn at Enter: the prompt goes through once and no half-made hold is left', async ($, on) => {
  const { clock, sent, state, world, log } = engine(on)
  world.broken = 'state.set'
  world.brokenKey = 'held'
  expect((await submit($, WEAK)).drop).toBeUndefined()
  await clock.settle()
  expect(sent).toEqual([WEAK])
  expect(state.get('held') ?? null).toBeNull()
  // The next weak prompt is held as the first hold of the chat: nothing was left over from the
  // failed one (no answer logged for a hold that never showed).
  expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect(log().map(l => l.event)).toEqual(['hold'])
  // Enter again sends it, once.
  expect((await submit($, WEAK_TOO)).drop).toBeUndefined()
  await clock.settle()
  expect(sent).toEqual([WEAK, WEAK_TOO])
})

test('a refused tip toast never blocks the prompt: sent once', async ($, on) => {
  const { clock, sent, world } = engine(on)
  world.broken = 'ui.toast'
  expect((await submit($, TIPPED)).drop).toBeUndefined()
  await clock.settle()
  expect(sent).toEqual([TIPPED])
})

// ---------- the bounds of docs/privacy-checklist.md, open item 5 ----------

test('a refused timer and a call that never answers: the prompt still goes through at the limit', async ($, on) => {
  const { clock, sent, state, world } = engine(on)
  world.isAfterRefused = true
  world.stuck = 'session.messages'
  let result: { drop?: string } | undefined
  const waiting = submit($, WEAK).then(r => {
    result = r
  })
  await clock.advance(ENTER_BUDGET_MS - 1)
  expect(result).toBeUndefined()
  expect(sent).toEqual([])
  await clock.advance(1)
  // Checked before waiting, so a check with no bound fails here instead of hanging the test.
  expect(sent).toEqual([WEAK])
  await waiting
  expect(result?.drop).toBeUndefined()
  world.release()
  await clock.settle()
  await clock.advance(10 * ENTER_BUDGET_MS)
  expect(sent).toEqual([WEAK])
  expect(state.get('held') ?? null).toBeNull()
})

test('a refused timer does not change a healthy check: held, and time passing afterwards does nothing', async ($, on) => {
  const { clock, sent, state, world } = engine(on)
  world.isAfterRefused = true
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.advance(10 * ENTER_BUDGET_MS)
  expect(sent).toEqual([])
  expect(state.get('held')).not.toBeNull()
  expect((await submit($, WEAK)).drop).toBeUndefined()
  await clock.advance(10 * ENTER_BUDGET_MS)
  expect(sent).toEqual([WEAK])
})

test('a refused sleep does not change the check: held when healthy, and the timer still bounds a stuck one', async ($, on) => {
  const { clock, sent, state, world } = engine(on)
  world.isSleepRefused = true
  // A sleep that rejects at once is not taken for the time running out.
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect(state.get('held')).not.toBeNull()
  expect(sent).toEqual([])
  world.stuck = 'session.messages'
  const waiting = submit($, WEAK_TOO)
  await clock.advance(ENTER_BUDGET_MS)
  expect(sent).toEqual([WEAK_TOO])
  expect((await waiting).drop).toBeUndefined()
})

const OLD_ENTRY = `${JSON.stringify({ t: '2026-12-05T09:00:00.000Z', session: 'chat-a', event: 'tip', kind: 'task', score10: 4.1, met: 3 })}\n`

test('the hold log read hangs: a weak prompt is still held, Enter again sends it once, and logging starts once it answers', async ($, on) => {
  const { clock, files, log, readsOf, sent, state, world } = engine(on)
  // A chat resumed after a restart: its log already holds an entry.
  files.set(LOG_PATH, OLD_ENTRY)
  world.stuck = 'fs.read'
  world.stuckKey = LOG_PATH
  let result: { drop?: string } | undefined
  const waiting = submit($, WEAK).then(r => {
    result = r
  })
  await clock.advance(ENTER_BUDGET_MS - 1)
  expect(result?.drop).toContain(HOLD_NOTE)
  await waiting
  expect(sent).toEqual([])
  expect(state.get('held')).not.toBeNull()
  // Enter again sends it, once.
  expect((await submit($, WEAK)).drop).toBeUndefined()
  await clock.advance(10 * ENTER_BUDGET_MS)
  expect(sent).toEqual([WEAK])
  // While the read hangs no second one is started, and nothing was written.
  expect(readsOf(LOG_PATH)).toBe(1)
  expect(files.get(LOG_PATH)).toBe(OLD_ENTRY)
  // The read answers at last, too late for its look: the next record looks again, in time, and the
  // next hold is logged after the file's old entry.
  world.release()
  await clock.settle()
  expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect(log().map(l => l.event)).toEqual(['tip', 'hold'])
})

test('a first log read slower than the limit: the next record reads again and the chat logs from then on, old entries kept', async ($, on) => {
  const { clock, files, log, sent, world } = engine(on)
  files.set(LOG_PATH, OLD_ENTRY)
  // Only the first read is slow; it answers after its look ran out of time.
  world.stuck = 'fs.read'
  world.stuckKey = LOG_PATH
  world.stuckOnce = true
  const first = submit($, WEAK)
  await clock.advance(LOG_READ_MS)
  expect((await first).drop).toContain(HOLD_NOTE)
  expect(files.get(LOG_PATH)).toBe(OLD_ENTRY)
  world.release()
  await clock.settle()
  // Enter again: its sent_same is the first entry logged, after the old one.
  expect((await submit($, WEAK)).drop).toBeUndefined()
  await clock.settle()
  expect((await submit($, WEAK_TOO)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect(sent).toEqual([WEAK])
  expect(log().map(l => l.event)).toEqual(['tip', 'sent_same', 'hold'])
})

test('a hold log bigger than the cap: holds still work, nothing throws, the file is left as it was and read once', async ($, on) => {
  const { clock, files, readsOf, sent, state } = engine(on)
  const big = OLD_ENTRY.repeat(Math.ceil((MAX_LOG_BYTES + 1) / OLD_ENTRY.length))
  files.set(LOG_PATH, big)
  expect((await submit($, WEAK)).drop).toContain(HOLD_NOTE)
  await clock.settle()
  expect(state.get('held')).not.toBeNull()
  expect((await submit($, WEAK)).drop).toBeUndefined()
  await clock.settle()
  expect((await submit($, TIPPED)).drop).toBeUndefined()
  await clock.settle()
  expect(sent).toEqual([WEAK, TIPPED])
  // Compared by length and start, so a failure does not print a megabyte.
  expect(files.get(LOG_PATH)?.length).toBe(big.length)
  expect(files.get(LOG_PATH)?.startsWith(OLD_ENTRY.repeat(3))).toBe(true)
  // Not looked at again for each entry: too big stays too big.
  expect(readsOf(LOG_PATH)).toBe(1)
})

// ---------- no program, no network (the check stays under 300 ms with no network or AI model) ----------

test('the Enter check starts no program and fetches nothing, on any path', async ($, on) => {
  const { clock, world, runs, fetches } = engine(on)

  for (const text of [WEAK, WEAK, TIPPED, `${WEAK_TOO}!!`, 'yes', 'rename getUser to fetchUser in src/api/user.ts']) {
    await submit($, text)
    await clock.settle()
  }

  world.claudeLast = 'Here is the plan. Shall I go ahead?'
  await submit($, 'no, that is wrong')
  await clock.settle()
  await $.prompt.submit({ text: '/compact', command: { name: 'compact', args: '' }, ...TYPED } as never)
  await clock.settle()
  expect(runs).toEqual([])
  expect(fetches).toEqual([])
})
