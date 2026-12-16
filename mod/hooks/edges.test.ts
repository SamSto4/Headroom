// Edge cases for the live score and the per-chat hold memory: keys and Enter in the
// same tick, a slow or failing transcript, chats that switch, and the size limits.

import type { PromptChangeInput, PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { decide, liveLine } from './gate'
import { GOLDEN } from './golden-cases'
import type { LogEntry } from './log'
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

const WEAK = "Let's make a web page for the bakery"
const WEAK_LINE = '1.2/10 · add: where, finished product'
const GOOD = `${WEAK} in site/index.html, done when it shows the menu`
const HELD = 'held · Enter again to send'
const QUESTION = 'Should I use the bakery logo?'

type Message = { role: 'user' | 'assistant'; text: string; toolUses: [] }
type Engine = Parameters<TestBody>[0]
type On = Parameters<TestBody>[1]

// Stands for the engine: a clock only the test moves, chats the test switches between
// (each with its own messages), a status line that keeps every call, a disk, and the
// editor's own splice.
const engine = (on: On) => {
  const clock = mock.clock(on, { now: Date.UTC(2026, 11, 4, 9, 0, 0) })
  const statuses: (string | undefined)[] = []
  const stateGuard = { isBroken: false }
  const chat = { id: 'chat-a', reads: 0, isBroken: false, slowMs: 0, slowIdMs: 0, deny: undefined as 'call' | 'answer' | undefined }
  const messages = new Map<string, Message[]>()
  const files = new Map<string, string>()
  const sent: string[] = []

  on('session.id', async () => {
    const id = chat.id

    if (chat.slowIdMs > 0) {
      await clock.sleep(chat.slowIdMs)
    }

    return { value: id }
  })
  on('session.messages', async () => {
    chat.reads += 1
    // What the chat holds when the read starts is what it answers.
    const answer = messages.get(chat.id) ?? []

    if (chat.slowMs > 0) {
      await clock.sleep(chat.slowMs)
    }

    if (chat.isBroken) {
      throw new Error('transcript unavailable')
    }

    // A hook above refuses the call, or the read answers with a deny.
    if (chat.deny === 'call') {
      return { deny: 'not now' }
    }

    return chat.deny === 'answer' ? { value: { deny: 'row cleared' } } : { value: answer }
  })
  on('ui.status', (_, e) => {
    statuses.push(e.text)

    return { value: undefined }
  })
  // The live score is drawn above the prompt: its line counts as a status.
  // `stateGuard.isBroken` refuses every state write (the panel and the live score).
  on('state.set', (_, e, next) => {
    if (stateGuard.isBroken) {
      return { deny: 'no state now' }
    }

    if (e.key === 'live') {
      statuses.push((e.value as { line?: string } | null)?.line)
    }

    return next(e)
  })
  on('ui.toast', () => ({ value: undefined }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? '/home/sam' : undefined }))
  on('fs.write', (_, e) => {
    files.set(posix(e.path), e.text)

    return { value: undefined }
  })
  on('fs.read', (_, e) => {
    const text = files.get(posix(e.path))

    return text === undefined ? { deny: 'no such file' } : { value: text }
  })
  on('prompt.submit', (_, e) => {
    sent.push(e.text)

    return { text: e.text }
  })
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)

    return { text, cursor: e.start + e.inputText.length }
  })
  on('prompt.change', (_, e) => ({ text: e.text }))
  on('turn.complete', (_, e) => ({ text: e.answer }))
  const ends = { count: 0 }
  on('session.end', (_, e) => {
    ends.count += 1

    return { sessionId: e.sessionId }
  })

  const claudeSays = (id: string, text: string) => messages.set(id, [{ role: 'assistant', text, toolUses: [] }])
  const entries = (id: string): LogEntry[] =>
    (files.get(`/home/sam/.headroom/mod-log/${id}.jsonl`) ?? '')
      .split('\n')
      .filter(Boolean)
      .map(line => JSON.parse(line) as LogEntry)

  return { clock, statuses, chat, claudeSays, entries, files, sent, ends, stateGuard, last: () => statuses.at(-1) }
}

type Editor = {
  edit: (e: PromptEditInput) => Promise<PromptEditResult>
  change: (e: PromptChangeInput) => Promise<unknown>
}
const editor = ($: Engine): Editor => $.prompt as unknown as Editor

// One edit that turns the box into `text` (a paste over everything), not yet scored.
const paste = ($: Engine, before: string, text: string) =>
  editor($).edit({ origin: { kind: 'composer' }, text: before, cursor: before.length, start: 0, end: before.length, inputText: text })

// The same, then lets the timer fire and background work land.
const typed = async ($: Engine, clock: { settle: () => Promise<void> }, before: string, text: string) => {
  const box = await paste($, before, text)
  await clock.settle()

  return box
}

const panelText = async ($: Engine, pattern: RegExp) => {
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

test('a key and Enter in the same tick: a held prompt keeps the held status, not a live score', async ($, on) => {
  const { clock, last } = engine(on)

  await typed($, clock, '', 'thanks')
  // The key lands, Enter comes before the timer fires.
  await paste($, 'thanks', WEAK)
  const held = await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)
  await clock.settle()
  expect(last()).toBe(HELD)

  // Claude Code puts the dropped prompt back in the box: the panel and status stay.
  await editor($).change({ text: WEAK, cursor: WEAK.length, origin: { kind: 'history' } })
  await clock.settle()
  expect(last()).toBe(HELD)
  expect(await panelText($, /1\.2/)).toBeDefined()
})

test('with the panel open: a cleared box keeps it, a small task closes it with no live line', async ($, on) => {
  const { clock, last } = engine(on)

  await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(last()).toBe(HELD)

  await typed($, clock, WEAK, '')
  expect(last()).toBe(HELD)
  expect(await panelText($, /1\.2/)).toBeDefined()

  await typed($, clock, '', 'rename getUser to fetchUser in src/api/user.ts')
  expect(last()).toBeUndefined()
  expect(await panelText($, /held/i)).toBeUndefined()

  // Back to a weak task: the live score returns on the status line, not the panel.
  await typed($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)
  expect(await panelText($, /held/i)).toBeUndefined()
})

test('with the panel open the size limit is 10,000 characters too', async ($, on) => {
  const { clock, last } = engine(on)
  const pad = (n: number) => `${WEAK} ${'y'.repeat(n - WEAK.length - 1)}`

  await $.prompt.submit({ text: WEAK, ...TYPED })

  // 10,001: not re-scored, the panel keeps its last draft.
  await typed($, clock, WEAK, pad(10_001))
  expect(await panelText($, /y{20}/)).toBeUndefined()
  expect(last()).toBe(HELD)

  // Exactly 10,000: re-scored.
  await typed($, clock, pad(10_001), pad(10_000))
  expect(await panelText($, /y{20}/)).toBeDefined()
  expect(last()).toBe(HELD)
})

test('the live score stops at exactly 10,000 characters, "!!" not counted', async ($, on) => {
  const { clock, last } = engine(on)
  const pad = (n: number) => `${WEAK} ${'y'.repeat(n - WEAK.length - 1)}`
  const at10k = pad(10_000)
  const line = liveLine(decide(at10k))
  expect(at10k.length).toBe(10_000)
  expect(line).toMatch(/^\d+(\.\d)?\/10/)

  await typed($, clock, '', at10k)
  expect(last()).toBe(line)

  await typed($, clock, at10k, pad(10_001))
  expect(last()).toBeUndefined()

  // The skip marker is not part of the draft that is scored.
  await typed($, clock, pad(10_001), `${at10k}!!`)
  expect(last()).toBe(line)
  await typed($, clock, `${at10k}!!`, `${pad(10_001)}!!`)
  expect(last()).toBeUndefined()
})

test('"!!" at the end is left out of the live score; in the middle it is part of the draft', async ($, on) => {
  const { clock, last, sent } = engine(on)

  await typed($, clock, '', `${WEAK} !!`)
  expect(last()).toBe(WEAK_LINE)
  await typed($, clock, `${WEAK} !!`, `${WEAK} !!   `)
  expect(last()).toBe(WEAK_LINE)
  await typed($, clock, '', '!!')
  expect(last()).toBeUndefined()
  await typed($, clock, '', `${WEAK} !! now`)
  expect(last()).toMatch(/^\d+(\.\d)?\/10/)

  // Sent with the marker: no hold, the marker is dropped, the live score goes.
  const out = await $.prompt.submit({ text: `${WEAK} !!`, ...TYPED })
  expect(out.drop).toBeUndefined()
  expect(sent.at(-1)).toBe(WEAK)
  await clock.settle()
  expect(last()).toBeUndefined()
})

test('slash commands and bash mode get no live score; a draft that starts with a path does', async ($, on) => {
  const { clock, last } = engine(on)

  for (const draft of [`/review ${WEAK}`, `/review\n${WEAK}`, `/plugin:do-it ${WEAK}`, `!ls ${WEAK}`]) {
    await typed($, clock, '', WEAK)
    expect(last()).toBe(WEAK_LINE)
    await typed($, clock, WEAK, draft)
    expect(last()).toBeUndefined()
  }

  // A path is not a command: still a task.
  await typed($, clock, '', `/srv/site/index.html: ${WEAK}`)
  expect(last()).toMatch(/^\d+(\.\d)?\/10/)
})

test('Claude ends a turn with a question while the transcript is being read: the old answer is dropped', async ($, on) => {
  const { clock, chat, claudeSays, statuses } = engine(on)
  chat.slowMs = 100

  // The first read starts while Claude has asked nothing.
  await paste($, '', WEAK)
  await clock.settle()
  expect(chat.reads).toBe(1)

  // Claude asks a question, and a key lands while the first read is still out.
  claudeSays('chat-a', QUESTION)
  await $.turn.complete({ answer: QUESTION, durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  const count = statuses.length
  await paste($, WEAK, `${WEAK} with the logo`)
  await clock.settle()

  // The old read lands (no question): it is not used and the transcript is read
  // again, so the draft, now a reply, never gets a score.
  await clock.advance(100)
  expect(chat.reads).toBe(2)
  await clock.advance(100)
  expect(statuses.slice(count).filter(s => s !== undefined)).toEqual([])
})

test('a key typed before Claude ends a turn is scored against the new last message', async ($, on) => {
  const { clock, claudeSays, last } = engine(on)

  await typed($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)

  // A key lands; the turn ends before the timer fires.
  await paste($, WEAK, `${WEAK} and`)
  claudeSays('chat-a', QUESTION)
  await $.turn.complete({ answer: QUESTION, durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  await clock.settle()
  expect(last()).toBeUndefined()
})

test("a subagent's turn leaves the live score alone; Claude's turn with the panel open keeps the held status", async ($, on) => {
  const { clock, chat, last } = engine(on)

  await typed($, clock, '', WEAK)
  const reads = chat.reads
  await $.turn.complete({ answer: 'done', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer', agentId: 'agent-1' })
  expect(last()).toBe(WEAK_LINE)
  await typed($, clock, WEAK, `${WEAK} and`)
  expect(chat.reads).toBe(reads)

  await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(last()).toBe(HELD)
  await $.turn.complete({ answer: 'done', durationMs: 10, isAborted: false, turnId: 't2', reason: 'answer' })
  expect(last()).toBe(HELD)
})

test('a transcript that fails once leaves the score off until the next read, then it returns', async ($, on) => {
  const { clock, chat, last } = engine(on)
  chat.isBroken = true

  await typed($, clock, '', WEAK)
  expect(last()).toBeUndefined()
  await typed($, clock, WEAK, `${WEAK} and`)
  expect(last()).toBeUndefined()

  // Claude answers a sent prompt: the next draft reads the transcript again.
  chat.isBroken = false
  await $.prompt.submit({ text: 'rename getUser to fetchUser in src/api/user.ts', ...TYPED })
  await $.turn.complete({ answer: 'Renamed.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  await typed($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)
})

test('a transcript read that is refused: the live score and Enter agree', async ($, on) => {
  const { clock, chat, last, sent } = engine(on)

  // Read, but the answer is a deny: no Claude message, so a task as at Enter.
  chat.deny = 'answer'
  await typed($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)

  // The read itself refused: no live score, and Enter lets the prompt through.
  chat.deny = 'call'
  await $.session.end({ reason: 'clear', sessionId: 'chat-a', resume: { id: 'chat-a' } })
  await typed($, clock, '', `${WEAK} today`)
  expect(last()).toBeUndefined()
  expect((await $.prompt.submit({ text: `${WEAK} today`, ...TYPED })).drop).toBeUndefined()
  expect(sent).toEqual([`${WEAK} today`])
})

test('a chat that ends with a key still waiting for its timer shows nothing afterwards', async ($, on) => {
  const { clock, last } = engine(on)

  await typed($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)
  await paste($, WEAK, `${WEAK} and`)
  await $.session.end({ reason: 'clear', sessionId: 'chat-a', resume: { id: 'chat-a' } })
  await clock.settle()
  expect(last()).toBeUndefined()
})

test('two chats with holds of their own each log hold, sent_same, under their own id', async ($, on) => {
  const { chat, entries, sent } = engine(on)

  chat.id = 'chat-a'
  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toMatch(/held/)
  chat.id = 'chat-b'
  expect((await $.prompt.submit({ text: 'make a web page', ...TYPED })).drop).toMatch(/held/)
  chat.id = 'chat-a'
  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toBeUndefined()
  chat.id = 'chat-b'
  expect((await $.prompt.submit({ text: 'make a web page', ...TYPED })).drop).toBeUndefined()

  expect(sent).toEqual(['build me a dashboard', 'make a web page'])
  for (const id of ['chat-a', 'chat-b']) {
    expect(entries(id).map(e => e.event)).toEqual(['hold', 'sent_same'])
    expect(entries(id).every(e => e.session === id)).toBe(true)
  }
})

test("a prompt held in another chat is sent at once and closes that chat's open panel", async ($, on) => {
  const { chat, entries, last, sent } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  expect(last()).toBe(HELD)

  chat.id = 'chat-b'
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toBeUndefined()
  expect(sent).toEqual([WEAK])
  expect(last()).toBeUndefined()
  expect(await panelText($, /held/i)).toBeUndefined()

  // Chat A's next prompt is still its follow-up to the hold; chat B logged nothing.
  chat.id = 'chat-a'
  await $.prompt.submit({ text: GOOD, ...TYPED })
  expect(entries('chat-a').map(e => e.event)).toEqual(['hold', 'sent_edited', 'tip'])
  expect(entries('chat-b')).toEqual([])
})

test('a vague rejection held in one chat is held again in another, and logged in each', async ($, on) => {
  const { chat, claudeSays, entries } = engine(on)
  claudeSays('chat-a', 'Done. All 42 tests pass.')
  claudeSays('chat-b', 'Done. All 42 tests pass.')

  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toMatch(/what should change\?/)
  chat.id = 'chat-b'
  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toMatch(/what should change\?/)
  chat.id = 'chat-a'
  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toBeUndefined()

  expect(entries('chat-a').map(e => [e.event, e.kind])).toEqual([['hold', 'rejection'], ['sent_same', undefined]])
  expect(entries('chat-b').map(e => [e.event, e.kind])).toEqual([['hold', 'rejection']])
})

test('the status line and the log never carry the words of a draft', async ($, on) => {
  const { clock, statuses, files } = engine(on)

  await typed($, clock, '', WEAK)
  await $.prompt.submit({ text: WEAK, ...TYPED })
  await typed($, clock, WEAK, GOOD)
  await $.prompt.submit({ text: GOOD, ...TYPED })

  const written = [...statuses.filter(s => s !== undefined), ...files.values()].join('\n')
  expect(written).not.toMatch(/bakery|index\.html|menu/)
})

test('the live score agrees with Enter on every labelled example', async ($, on) => {
  const { clock, chat, claudeSays, entries, last } = engine(on)
  const seen = { lines: 0, taskHolds: 0, rejectionHolds: 0 }

  for (const c of GOLDEN) {
    await $.session.end({ reason: 'clear', sessionId: chat.id, resume: { id: chat.id } })
    chat.id = c.id

    if (c.claudeLast !== null) {
      claudeSays(c.id, c.claudeLast)
    }

    await typed($, clock, '', c.prompt)
    const line = last()
    expect(line).toBe(liveLine(decide(c.prompt, c.claudeLast ?? undefined)))

    const out = await $.prompt.submit({ text: c.prompt, ...TYPED })
    const hold = entries(c.id).find(e => e.event === 'hold')

    if (out.drop !== undefined && hold?.kind === 'task') {
      // A held task had a live score, the same score as the panel's.
      expect(line?.startsWith(`${hold.score10}/10`)).toBe(true)
      seen.taskHolds += 1
    }

    if (line === undefined) {
      // No live score: Enter holds nothing but a vague rejection.
      expect(out.drop === undefined || hold?.kind === 'rejection').toBe(true)
      seen.rejectionHolds += out.drop === undefined ? 0 : 1
    } else {
      seen.lines += 1
    }
  }

  // The examples cover every case above.
  expect(seen.lines).toBeGreaterThan(0)
  expect(seen.taskHolds).toBeGreaterThan(0)
  expect(seen.rejectionHolds).toBeGreaterThan(0)
})

// Lets background work (a timer the test's own clock.after hook answered) land.
const flush = async () => {
  for (let i = 0; i < 50; i += 1) {
    await Promise.resolve()
  }
}

test('a slash command pasted and sent in the same tick closes the held panel', async ($, on) => {
  const { last } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  expect(last()).toBe(HELD)
  await paste($, WEAK, '/compact')
  await $.prompt.submit({ text: '/compact', command: { name: 'compact', args: '' }, ...TYPED } as never)
  expect(last()).toBeUndefined()
  expect(await panelText($, /held/i)).toBeUndefined()
})

test('a slash command sent with the panel open and no edit closes the panel too', async ($, on) => {
  const { last, sent } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  await $.prompt.submit({ text: '/compact', command: { name: 'compact', args: '' }, ...TYPED } as never)
  expect(sent).toEqual(['/compact'])
  expect(last()).toBeUndefined()
  expect(await panelText($, /held/i)).toBeUndefined()
})

test('a held draft turned into bash mode or a slash command closes the panel while typing', async ($, on) => {
  const { clock, last } = engine(on)

  for (const draft of [`!ls ${WEAK}`, `/review ${WEAK}`]) {
    await $.session.end({ reason: 'clear', sessionId: 'chat-a', resume: { id: 'chat-a' } })
    expect((await $.prompt.submit({ text: `${WEAK} ${draft.length}`, ...TYPED })).drop).toMatch(/held/)
    expect(last()).toBe(HELD)
    // Bash mode never reaches prompt.submit, so the edit closes the panel.
    await typed($, clock, `${WEAK} ${draft.length}`, draft)
    expect(last()).toBeUndefined()
    expect(await panelText($, /held/i)).toBeUndefined()
  }
})

test('a draft still waiting on its chat id when Enter sends it never shows a score afterwards', async ($, on) => {
  const { clock, chat, last, sent } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  chat.slowIdMs = 50

  // The timer fires and the draft waits on the chat id; Enter sends it meanwhile.
  await paste($, WEAK, GOOD)
  await clock.settle()
  const out = $.prompt.submit({ text: GOOD, ...TYPED })
  await clock.advance(50)
  expect((await out).drop).toBeUndefined()
  await clock.advance(100)
  expect(sent).toEqual([GOOD])
  expect(last()).toBeUndefined()
  expect(await panelText($, /held/i)).toBeUndefined()
})

test('one refused timer does not turn the live score off', async ($, on) => {
  const statuses: (string | undefined)[] = []
  const stateGuard = { isBroken: false }
  let afters = 0
  on('clock.now', () => ({ value: 1000 }))
  on('clock.after', () => {
    afters += 1

    return afters === 1 ? { deny: 'no timers now' } : { value: undefined }
  })
  on('session.messages', () => ({ value: [] }))
  on('ui.status', (_, e) => {
    statuses.push(e.text)

    return { value: undefined }
  })
  // The live score is drawn above the prompt: its line counts as a status.
  // `stateGuard.isBroken` refuses every state write (the panel and the live score).
  on('state.set', (_, e, next) => {
    if (stateGuard.isBroken) {
      return { deny: 'no state now' }
    }

    if (e.key === 'live') {
      statuses.push((e.value as { line?: string } | null)?.line)
    }

    return next(e)
  })
  on('prompt.edit', (_, e) => ({ text: e.text.slice(0, e.start) + e.inputText, cursor: e.start + e.inputText.length }))

  await paste($, '', WEAK)
  await flush()
  await paste($, WEAK, `${WEAK} and`)
  await flush()
  await paste($, `${WEAK} and`, `${WEAK} and a cafe`)
  await flush()
  expect(afters).toBeGreaterThan(1)
  expect(statuses.at(-1)).toBe(liveLine(decide(`${WEAK} and a cafe`)))
  expect(statuses.at(-1)).toMatch(/^\d+(\.\d)?\/10/)
})

test("51 chats later, the first chat's log keeps its earlier entries", async ($, on) => {
  const { chat, entries } = engine(on)

  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toMatch(/held/)
  for (let i = 0; i < 50; i += 1) {
    chat.id = `other-${i}`
    await $.prompt.submit({ text: 'thanks', ...TYPED })
  }

  chat.id = 'chat-a'
  await $.prompt.submit({ text: 'make a web page', ...TYPED })
  expect(entries('chat-a').map(e => e.event)).toEqual(['hold', 'hold'])
})

test('a chat resumed after a restart adds to its log file', async ($, on) => {
  const { entries, files } = engine(on)
  const old = [0, 1].map(i => JSON.stringify({ t: String(i), session: 'chat-a', event: 'tip' }))

  // A file from before the restart, with a line that is not JSON: left out, nothing breaks.
  files.set('/home/sam/.headroom/mod-log/chat-a.jsonl', `${old.join('\n')}\nnot json\n`)
  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toMatch(/held/)
  expect(entries('chat-a').map(e => e.event)).toEqual(['tip', 'tip', 'hold'])
})

test('a resumed log already at the cap keeps the newest 500', async ($, on) => {
  const { entries, files } = engine(on)
  const lines = Array.from({ length: 500 }, (_, i) => JSON.stringify({ t: String(i), session: 'chat-a', event: 'tip' }))
  files.set('/home/sam/.headroom/mod-log/chat-a.jsonl', `${lines.join('\n')}\n`)

  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toMatch(/held/)
  const kept = entries('chat-a')
  expect(kept.length).toBe(500)
  expect(kept[0]?.t).toBe('1')
  expect(kept.at(-1)?.event).toBe('hold')
})

test("chat switch: the live score uses that chat's Claude message", async ($, on) => {
  const { clock, chat, claudeSays, last } = engine(on)
  claudeSays('chat-b', QUESTION)

  await typed($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)
  chat.id = 'chat-b'
  await typed($, clock, WEAK, `${WEAK} with the logo`)
  expect(last()).toBeUndefined()

  // Back in chat A, where Claude asked nothing: a task again.
  chat.id = 'chat-a'
  await typed($, clock, `${WEAK} with the logo`, WEAK)
  expect(last()).toBe(WEAK_LINE)
})

test('chat switch with the panel open: typing in the other chat takes the panel down', async ($, on) => {
  const { clock, chat, last } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  chat.id = 'chat-b'
  await typed($, clock, '', `${WEAK} today`)
  expect(await panelText($, /held/i)).toBeUndefined()
  // Chat B has its own live score instead.
  expect(last()).toMatch(/^\d+(\.\d)?\/10/)
})

test('panel open, Claude ends a turn with a question, then an edit: the panel goes', async ($, on) => {
  const { clock, claudeSays, last } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  claudeSays('chat-a', QUESTION)
  await $.turn.complete({ answer: QUESTION, durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  await typed($, clock, WEAK, `${WEAK}, yes use the logo`)
  expect(await panelText($, /held/i)).toBeUndefined()
  // The draft is a reply to Claude's question: no live score either.
  expect(last()).toBeUndefined()
})

test('panel open, a turn ends, Enter sends while the edit re-reads Claude: the panel stays closed', async ($, on) => {
  const { clock, chat, last, sent } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  await $.turn.complete({ answer: 'Done.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  chat.slowMs = 50
  await paste($, WEAK, `${WEAK} and a cafe`)
  await clock.settle()
  // Enter again on the held prompt while the transcript read is out.
  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toBeUndefined()
  await clock.advance(50)
  expect(sent).toEqual([WEAK])
  expect(await panelText($, /held/i)).toBeUndefined()
  expect(last()).toBeUndefined()
})

test('panel open, a turn ends and the transcript cannot be read: the panel keeps its score (fail open)', async ($, on) => {
  const { clock, chat } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  await $.turn.complete({ answer: 'Done.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  chat.isBroken = true
  const box = await typed($, clock, WEAK, `${WEAK} and a cafe`)
  expect(box.text).toBe(`${WEAK} and a cafe`)
  expect(await panelText($, /1\.2/)).toBeDefined()
})

// Fail-open guards: a mod error never blocks typing, a prompt or the end of a chat.

test('the panel cannot be redrawn while typing: the error stays in its timer, typing goes on', async ($, on) => {
  const { clock, stateGuard: state } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  state.isBroken = true
  const box = await typed($, clock, WEAK, `${WEAK} and a cafe`)
  expect(box.text).toBe(`${WEAK} and a cafe`)

  // Once the state can be written again, the panel follows the draft.
  state.isBroken = false
  await typed($, clock, `${WEAK} and a cafe`, 'rename getUser to fetchUser in src/api/user.ts')
  expect(await panelText($, /held/i)).toBeUndefined()
})

test('a panel that cannot close at the end of a chat: the chat still ends, no score shows after it', async ($, on) => {
  const { clock, ends, last, stateGuard: state } = engine(on)

  expect((await $.prompt.submit({ text: WEAK, ...TYPED })).drop).toMatch(/held/)
  state.isBroken = true
  // A key still waiting for its timer when the chat ends.
  await paste($, WEAK, `${WEAK} and a cafe`)
  const out = await $.session.end({ reason: 'clear', sessionId: 'chat-a', resume: { id: 'chat-a' } })
  expect(out).toEqual({ sessionId: 'chat-a' })
  expect(ends.count).toBe(1)
  await clock.settle()
  expect(last()).toBeUndefined()
})

// Behaviour only: $.ui.status returns nothing and a refused status line does not throw
// into the mod, so this does not reach the try around the background score.
test('a status line that refuses while the transcript is read in the background never breaks typing', async ($, on) => {
  const clock = mock.clock(on, { now: 1000 })
  on('session.messages', async () => {
    await clock.sleep(50)

    return { value: [] }
  })
  on('ui.status', () => ({ deny: 'no status line here' }))
  on('prompt.edit', (_, e) => ({ text: e.text.slice(0, e.start) + e.inputText, cursor: e.start + e.inputText.length }))

  const box = await paste($, '', WEAK)
  expect(box.text).toBe(WEAK)
  await clock.settle()
  await clock.advance(50)
  const again = await typed($, clock, WEAK, `${WEAK} and`)
  expect(again.text).toBe(`${WEAK} and`)
})

// Behaviour only: a refused $.clock.after does not throw, so this does not reach the
// try in prompt.change.
test('a box change while timers are refused still reaches the editor', async ($, on) => {
  let changes = 0
  on('clock.after', () => ({ deny: 'no timers now' }))
  on('prompt.change', (_, e) => {
    changes += 1

    return { text: e.text }
  })

  const out = (await editor($).change({ text: WEAK, cursor: WEAK.length, origin: { kind: 'history' } })) as { text: string }
  expect(out.text).toBe(WEAK)
  expect(changes).toBe(1)
})
