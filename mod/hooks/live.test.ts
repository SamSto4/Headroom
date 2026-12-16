// The live score while typing: shown on the status line for a
// complex task, gone for anything else, never in the way of a keystroke.

import type { PromptChangeInput, PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { decide, liveLine } from './gate'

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
const HELD = 'held · Enter again to send'

type Message = { role: 'user' | 'assistant'; text: string; toolUses: [] }

// Stands for the engine: a clock that only the test moves, a chat whose messages the
// test sets, a status line that keeps every call, and the editor's own splice.
const engine = (on: Parameters<TestBody>[1]) => {
  const clock = mock.clock(on, { now: 1000 })
  const statuses: (string | undefined)[] = []
  const chat = { messages: [] as Message[], reads: 0, isBroken: false }
  on('session.messages', () => {
    chat.reads += 1

    if (chat.isBroken) {
      throw new Error('transcript unavailable')
    }

    return { value: chat.messages }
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
  on('ui.toast', () => ({ value: undefined }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)

    return { text, cursor: e.start + e.inputText.length }
  })
  on('prompt.change', (_, e) => ({ text: e.text }))
  on('turn.complete', (_, e) => ({ text: e.answer }))

  return { clock, statuses, chat, last: () => statuses.at(-1) }
}

type Engine = Parameters<TestBody>[0]

// The editor's own calls, as the engine raises them. They run in the kit, but its
// types list only what a plugin may call on `$.prompt`.
type Editor = {
  edit: (e: PromptEditInput) => Promise<PromptEditResult>
  change: (e: PromptChangeInput) => Promise<unknown>
}
const editor = ($: Engine): Editor => $.prompt as unknown as Editor

// Types `inputText` at the end of the draft `before`, then lets background work land.
const type = async ($: Engine, clock: { settle: () => Promise<void> }, before: string, inputText: string) => {
  const box = await editor($).edit({
    origin: { kind: 'composer' },
    text: before,
    cursor: before.length,
    start: before.length,
    end: before.length,
    inputText,
  })
  await clock.settle()

  return box
}

test('pure: the live line names the score and up to 2 missing points, for complex tasks only', async () => {
  expect(liveLine(decide(WEAK))).toBe(WEAK_LINE)
  expect(liveLine(decide('fix the crash in src/upload/handler.py'))).toBe(
    '2.4/10 · add: finished product, context',
  )
  // A small task, a reply and an empty box get no line.
  expect(liveLine(decide('rename getUser to fetchUser in src/api/user.ts'))).toBeUndefined()
  expect(liveLine(decide('yes', 'Want me to push this?'))).toBeUndefined()
  expect(liveLine(decide(''))).toBeUndefined()
})

test('a weak complex draft gets a live score; Claude is read once per draft, not per key', async ($, on) => {
  const { clock, statuses, chat, last } = engine(on)

  const box = await type($, clock, '', WEAK)
  // The keystroke lands as the editor made it.
  expect(box.text).toBe(WEAK)
  expect(box.cursor).toBe(WEAK.length)
  expect(last()).toBe(WEAK_LINE)

  await type($, clock, WEAK, ' and')
  await type($, clock, `${WEAK} and`, ' cafe')
  expect(last()).toBe(WEAK_LINE)
  expect(chat.reads).toBe(1)

  // Adding where and the finished product raises the score.
  await type($, clock, WEAK, ' in site/index.html, done when it shows the menu')
  expect(last()).toMatch(/^3\.7\/10 · add: /)
  expect(chat.reads).toBe(1)
  expect(statuses.every(s => s === undefined || /^\d+(\.\d)?\/10/.test(s))).toBe(true)
})

test('a reply, a small task, a slash command and an empty box clear the live score', async ($, on) => {
  const { clock, chat, last } = engine(on)

  await type($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)

  await type($, clock, '', 'rename getUser to fetchUser in src/api/user.ts')
  expect(last()).toBeUndefined()

  await type($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)
  await editor($).change({ text: '', cursor: 0, origin: { kind: 'clear' } })
  await clock.settle()
  expect(last()).toBeUndefined()

  await type($, clock, '', `/review ${WEAK}`)
  expect(last()).toBeUndefined()

  // Claude asked a question: a draft answering it is a reply, never scored.
  await $.prompt.submit({ text: 'rename getUser to fetchUser in src/api/user.ts', ...TYPED })
  chat.messages = [{ role: 'assistant', text: 'Done. Want me to make the web page too?', toolUses: [] }]
  await type($, clock, '', 'yes, make the web page for the bakery')
  expect(last()).toBeUndefined()
})

test('an unchanged draft is not scored again', async ($, on) => {
  const { clock, statuses } = engine(on)

  await type($, clock, '', WEAK)
  const count = statuses.length

  // A cursor move: the draft is the same.
  await editor($).edit({ origin: { kind: 'composer' }, text: WEAK, cursor: WEAK.length, start: 3, end: 3, inputText: '' })
  await clock.settle()
  expect(statuses.length).toBe(count)
})

test('while the panel is open it keeps the held status and its own score; a submit clears the live score', async ($, on) => {
  const { clock, chat, last } = engine(on)

  await type($, clock, '', WEAK)
  const held = await $.prompt.submit({ text: WEAK, ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)
  expect(last()).toBe(HELD)

  // Still weak: the panel follows the draft, the status stays the held one.
  await type($, clock, WEAK, ' with a menu')
  expect(last()).toBe(HELD)
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  // The whole prompt shows once the panel is opened (folded, it is the score and what to add).
  await ui.press({ key: 'held-toggle' })
  expect(await ui.find({ type: 'Text', text: /with a menu/ })).toBeDefined()
  await ui.unmount()

  // Good enough: the panel closes and the live score takes over, with no new read.
  const reads = chat.reads
  await type($, clock, WEAK, ' in site/index.html, done when it shows the menu')
  expect(last()).toMatch(/^3\.7\/10/)
  expect(chat.reads).toBe(reads)

  // Sent: the draft has left the box, and so has its score.
  await $.prompt.submit({ text: `${WEAK} in site/index.html, done when it shows the menu`, ...TYPED })
  expect(last()).toBeUndefined()
})

test('when Claude ends a turn the live score is taken down and Claude is read again', async ($, on) => {
  const { clock, chat, last } = engine(on)

  await type($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)

  chat.messages = [{ role: 'assistant', text: 'Should I use the bakery logo?', toolUses: [] }]
  await $.turn.complete({ answer: 'Should I use the bakery logo?', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  expect(last()).toBeUndefined()

  // The draft is now an answer to Claude's question: no score.
  await type($, clock, WEAK, ' and yes use the logo')
  expect(chat.reads).toBe(2)
  expect(last()).toBeUndefined()
})

test('an error while scoring never breaks typing', async ($, on) => {
  const { clock, chat, last } = engine(on)
  chat.isBroken = true

  const box = await type($, clock, '', WEAK)
  expect(box.text).toBe(WEAK)
  expect(last()).toBeUndefined()

  const next = await type($, clock, WEAK, '!')
  expect(next.text).toBe(`${WEAK}!`)
})

test('a status line that throws never breaks typing, and each key reaches the editor once', async ($, on) => {
  const clock = mock.clock(on, { now: 1000 })
  let edits = 0
  on('session.messages', () => ({ value: [] }))
  on('ui.status', () => {
    throw new Error('no status line here')
  })
  on('prompt.edit', (_, e) => {
    edits += 1

    return { text: e.text.slice(0, e.start) + e.inputText, cursor: e.start + e.inputText.length }
  })

  const box = await type($, clock, '', WEAK)
  expect(box.text).toBe(WEAK)
  const again = await type($, clock, WEAK, ' now')
  expect(again.text).toBe(`${WEAK} now`)
  // Each key reached the editor once (the score's error stays in its own timer).
  expect(edits).toBe(2)
})

test('the box comes back before the draft is scored; keys typed meanwhile are scored once', async ($, on) => {
  const { clock, statuses, chat, last } = engine(on)
  // Claude has been read once already, so only the score is left to do.
  await type($, clock, '', 'thanks')
  const reads = chat.reads
  const count = statuses.length

  const box = await editor($).edit({ origin: { kind: 'composer' }, text: '', cursor: 0, start: 0, end: 0, inputText: WEAK })
  expect(box.text).toBe(WEAK)
  // Nothing scored yet: the editor had the box first.
  expect(last()).toBeUndefined()

  // Two more keys before the timer fires: one score, for the newest draft.
  await editor($).edit({ origin: { kind: 'composer' }, text: WEAK, cursor: WEAK.length, start: WEAK.length, end: WEAK.length, inputText: ' and' })
  await editor($).change({ text: `${WEAK} and more`, cursor: 0, origin: { kind: 'history' } })
  expect(last()).toBeUndefined()
  await clock.settle()
  expect(last()).toBe(WEAK_LINE)
  expect(statuses.length).toBe(count + 1)
  expect(chat.reads).toBe(reads)
})

test('a key typed just before Enter is not scored after the prompt is sent', async ($, on) => {
  const { clock, last } = engine(on)

  await type($, clock, '', 'thanks')
  await editor($).edit({ origin: { kind: 'composer' }, text: '', cursor: 0, start: 0, end: 0, inputText: WEAK })
  await $.prompt.submit({ text: `${WEAK} !!`, ...TYPED })
  await clock.settle()
  expect(last()).toBeUndefined()
})

test('a very long draft gets no live score, so a big paste costs nothing per key', async ($, on) => {
  const { clock, last } = engine(on)

  await type($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)

  // A long unbroken token is the slow case for the rules; past the limit it is not scored.
  const pasted = `build a page from this ${'x.'.repeat(6000)}`
  const box = await type($, clock, '', pasted)
  expect(box.text).toBe(pasted)
  expect(last()).toBeUndefined()

  // Back under the limit, the score returns.
  await type($, clock, '', WEAK)
  expect(last()).toBe(WEAK_LINE)
})
