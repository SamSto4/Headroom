// The Score button on the idle line: a score for a prompt the coach would not score by
// itself (a question, a reply, a small task). It only shows the score: nothing is held,
// logged or remembered, and what is sent to Claude is what was typed.

import type { PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { asksScore, withoutAsk } from '../hooks/ask'
import { decide, liveLine, scoreAnyway } from '../hooks/gate'
import { NOTHING_TO_SCORE } from '../hooks/register'
import { textOf } from './test-draw'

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

// Not a build request: the coach lets each through unscored, so each keeps the idle line.
const QUESTION = 'what does the login page in src/app/login.tsx do today'
const SMALL = 'rename total to sum in src/cart.ts'

type Surface = 'terminal' | 'desktop' | 'vscode'
type Engine = Parameters<TestBody>[0]
type Editor = { edit: (e: PromptEditInput) => Promise<PromptEditResult> }

const idleOf = (surface: Surface) => (surface === 'terminal' ? '[Headroom][score ▸]' : '[Headroom][Score]')

// Stands for the engine: a clock only the test moves, an empty chat, a prompt box the app
// shares (its text follows every edit), a disk that keeps what is written, and the toasts.
const engine = (on: Parameters<TestBody>[1]) => {
  const clock = mock.clock(on, { now: 1000 })
  const state = { box: '', isShared: true }
  const toasts: string[] = []
  const sent: string[] = []
  const files = new Map<string, string>()
  on('session.messages', () => ({ value: [] }))
  on('session.id', () => ({ value: 'chat-1' }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? '/home/dev' : undefined }))
  on('fs.write', (_, e) => {
    files.set(e.path, e.text)

    return { value: undefined }
  })
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', (_, e) => {
    toasts.push(e.text)

    return { value: undefined }
  })
  on('prompt.submit', (_, e) => {
    sent.push(e.text)

    return { text: e.text }
  })
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)
    state.box = text

    return { text, cursor: e.start + e.inputText.length }
  })
  on('prompt.change', (_, e) => ({ text: e.text }))
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('prompt.read', () => {
    if (!state.isShared) {
      throw new Error('this app shares no draft')
    }

    return { value: { text: state.box, cursor: state.box.length } }
  })

  return { clock, state, toasts, sent, files }
}

// Replaces what is in the box with `draft` (select all, type).
const typeOver = async ($: Engine, clock: { settle: () => Promise<void> }, from: string, draft: string) => {
  await ($.prompt as unknown as Editor).edit({
    origin: { kind: 'composer' },
    text: from,
    cursor: from.length,
    start: 0,
    end: from.length,
    inputText: draft,
  })
  await clock.settle()
}

const band = async ($: Engine, surface: Surface) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  const tree = await ui.drawn()
  await ui.unmount()

  return textOf(tree)
}

const press = async ($: Engine, clock: { settle: () => Promise<void> }, surface: Surface, key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  await ui.press({ key })
  await ui.unmount()
  await clock.settle()
}

test('pure: a prompt scored on request is scored as a task, whatever it is; decide is unchanged', () => {
  for (const text of [QUESTION, SMALL, 'yes', 'thanks, that works']) {
    // The coach alone shows no score for these.
    expect(liveLine(decide(text))).toBeUndefined()
    const asked = scoreAnyway(text)
    expect(asked?.role).toBe('task')
    expect(asked?.score).toBeDefined()
    expect(liveLine(asked!)).toMatch(/^\d+(\.\d)?\/10/)
  }

  expect(scoreAnyway('')).toBeUndefined()
  expect(scoreAnyway('   ')).toBeUndefined()
  expect(scoreAnyway(QUESTION, 4)?.level).toBe(4)
})

test('pure: "??" asks for a score only after a space, so an ordinary "what??" is left alone', () => {
  expect(asksScore(`${QUESTION} ??`)).toBe(true)
  expect(asksScore(`${QUESTION} ??  `)).toBe(true)
  expect(asksScore(`${QUESTION}\n??`)).toBe(true)
  // Nothing before it: nothing to score, so it is a prompt like any other.
  expect(asksScore('??')).toBe(false)
  expect(asksScore('  ??')).toBe(false)
  expect(asksScore('why does this fail??')).toBe(false)
  expect(asksScore('what?')).toBe(false)
  expect(asksScore(`${QUESTION} ?? and more`)).toBe(false)

  expect(withoutAsk(`${QUESTION} ??`)).toBe(QUESTION)
  expect(withoutAsk('??')).toBe('??')
  expect(withoutAsk('why does this fail??')).toBe('why does this fail??')
  expect(withoutAsk(QUESTION)).toBe(QUESTION)
})

test('Score shows a score for a prompt the coach leaves alone, on every surface', async ($, on) => {
  const { clock, toasts } = engine(on)
  let last = ''

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    for (const draft of [QUESTION, SMALL]) {
      // A new draft in an emptied box: the one before was asked for, this one is not yet.
      await typeOver($, clock, last, '')
      await typeOver($, clock, '', draft)
      last = draft
      // Not a build request: the idle line, with its Score button.
      expect(await band($, surface)).toBe(idleOf(surface))

      await press($, clock, surface, 'score-prompt')
      // The strip, with the score and its fold button, as for a task.
      const strip = await band($, surface)
      expect(strip).toMatch(/\d+(\.\d)?\/10/)
      expect(strip).toMatch(surface === 'terminal' ? /\[more ▸\]/ : /\[More\]/)
      expect(strip).not.toContain('core ▸')
    }
  }

  expect(toasts).toEqual([])
})

test('the score follows the draft once asked for, and goes when the box is emptied', async ($, on) => {
  const { clock } = engine(on)
  await typeOver($, clock, '', QUESTION)
  await press($, clock, 'terminal', 'score-prompt')
  const before = await band($, 'terminal')
  expect(before).toMatch(/\/10/)

  // More is typed: still scored, and the score moves with it.
  const more = `${QUESTION}, done when I have a list of what it checks, do not change any file`
  await typeOver($, clock, QUESTION, more)
  const after = await band($, 'terminal')
  expect(after).toMatch(/\/10/)
  expect(after).not.toBe(before)

  // The box emptied: the idle line, and the next question is not scored unasked.
  await typeOver($, clock, more, '')
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))
  await typeOver($, clock, '', QUESTION)
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))
})

test('Claude ending a turn does not leave the next draft scored unasked', async ($, on) => {
  const { clock } = engine(on)
  // A draft typed while Claude works, scored on request.
  await typeOver($, clock, '', QUESTION)
  await press($, clock, 'terminal', 'score-prompt')
  expect(await band($, 'terminal')).toMatch(/\/10/)

  await $.turn.complete({ answer: 'Done.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  await clock.settle()

  // The same draft is still asked for: the next key brings its score back.
  await typeOver($, clock, QUESTION, `${QUESTION} now`)
  expect(await band($, 'terminal')).toMatch(/\/10/)

  // Another turn ends, the box is emptied, and a new question is typed: not scored unasked.
  await $.turn.complete({ answer: 'Done.', durationMs: 10, isAborted: false, turnId: 't2', reason: 'answer' })
  await clock.settle()
  await typeOver($, clock, `${QUESTION} now`, '')
  await typeOver($, clock, '', SMALL)
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))
})

test('with nothing to score, Score says so and the idle line stays', async ($, on) => {
  const { clock, state, toasts } = engine(on)

  // An empty box.
  await press($, clock, 'terminal', 'score-prompt')
  expect(toasts).toEqual([NOTHING_TO_SCORE])
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))

  // An app that shares no draft with mods.
  state.isShared = false
  await press($, clock, 'desktop', 'score-prompt')
  expect(toasts).toEqual([NOTHING_TO_SCORE, NOTHING_TO_SCORE])
  expect(await band($, 'desktop')).toBe(idleOf('desktop'))

  // A slash command is never scored; and what is typed over it is not scored unasked.
  state.isShared = true
  await typeOver($, clock, '', '/help')
  await press($, clock, 'terminal', 'score-prompt')
  expect(toasts.length).toBe(3)
  await typeOver($, clock, '/help', QUESTION)
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))
})

test('where the app will not give the box, Score uses the draft the app last reported', async ($, on) => {
  const { clock, state, toasts } = engine(on)
  state.isShared = false

  for (const surface of ['desktop', 'terminal'] as const) {
    await typeOver($, clock, '', QUESTION)
    await press($, clock, surface, 'score-prompt')
    expect(await band($, surface)).toMatch(/\d+(\.\d)?\/10/)
    await typeOver($, clock, QUESTION, '')
    expect(await band($, surface)).toBe(idleOf(surface))
  }

  expect(toasts).toEqual([])

  // Sent: the draft is gone, so there is nothing left to score.
  await typeOver($, clock, '', QUESTION)
  await $.prompt.submit({ text: QUESTION, ...TYPED })
  await clock.settle()
  await press($, clock, 'desktop', 'score-prompt')
  expect(toasts).toEqual([NOTHING_TO_SCORE])
})

test('a scored prompt is sent as typed: not held, not logged, and the next draft is not scored unasked', async ($, on) => {
  const { clock, sent, files, toasts } = engine(on)
  await typeOver($, clock, '', QUESTION)
  await press($, clock, 'terminal', 'score-prompt')
  expect(await band($, 'terminal')).toMatch(/\/10/)

  await $.prompt.submit({ text: QUESTION, ...TYPED })
  await clock.settle()

  expect(sent).toEqual([QUESTION])
  expect(toasts).toEqual([])
  // No hold log entry: a score that was asked for stays out of the numbers.
  expect([...files.keys()].filter(path => path.includes('mod-log'))).toEqual([])
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))

  await typeOver($, clock, '', QUESTION)
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))
})

// A build request the coach holds (under 3 of the 7 points).
const WEAK = "Let's make a web page for the bakery"

test('"??" at Enter shows the score as a toast and sends the prompt without it: never held, never logged', async ($, on) => {
  const { clock, sent, toasts, files } = engine(on)

  for (const text of [QUESTION, SMALL]) {
    await $.prompt.submit({ text: `${text} ??`, ...TYPED })
    await clock.settle()
  }

  expect(sent).toEqual([QUESTION, SMALL])
  expect(toasts.length).toBe(2)

  for (const toast of toasts) {
    expect(toast).toMatch(/^\d+(\.\d)?\/10\./)
  }

  expect([...files.keys()].filter(path => path.includes('mod-log'))).toEqual([])
})

test('an ordinary "what??" is sent as typed, with no score', async ($, on) => {
  const { clock, sent, toasts } = engine(on)
  const natural = 'why does the login page fail??'
  await $.prompt.submit({ text: natural, ...TYPED })
  await $.prompt.submit({ text: '??', ...TYPED })
  await clock.settle()

  expect(sent).toEqual([natural, '??'])
  expect(toasts).toEqual([])
})

test('"??" never weakens the coach: a weak build request is still held, and Enter again sends it without the marker', async ($, on) => {
  const { clock, sent } = engine(on)
  // The band is drawn in this chat, so a hold can be seen.
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))

  const first = await $.prompt.submit({ text: `${WEAK} ??`, ...TYPED })
  await clock.settle()
  expect(first.drop).toBeDefined()
  expect(sent).toEqual([])
  // The panel, not a toast: the held prompt's score.
  expect(await band($, 'terminal')).toMatch(/\/10/)

  await $.prompt.submit({ text: `${WEAK} ??`, ...TYPED })
  await clock.settle()
  expect(sent).toEqual([WEAK])
})

test('while typing, a draft that ends with "??" gets the live score at once', async ($, on) => {
  const { clock } = engine(on)
  await typeOver($, clock, '', QUESTION)
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))

  await typeOver($, clock, QUESTION, `${QUESTION} ??`)
  const asked = await band($, 'terminal')
  expect(asked).toMatch(/\d+(\.\d)?\/10/)

  // The marker deleted again: the coach leaves a question alone.
  await typeOver($, clock, `${QUESTION} ??`, QUESTION)
  expect(await band($, 'terminal')).toBe(idleOf('terminal'))
})
