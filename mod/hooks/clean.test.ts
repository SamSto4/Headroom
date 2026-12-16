import { expect, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { userText } from './clean'
import { decide, isComplex } from './gate'
import { score } from './rubric'

const TYPED = { origin: { kind: 'composer' }, wait: false } as const

const clock = (on: Parameters<TestBody>[1]) => {
  let now = 1000
  on('clock.now', () => ({ value: (now += 3) }))
}

// Synthetic, shaped like the block the desktop app puts in front of every prompt in a
// side chat: long, with "only" in it, so scored with the prompt it made
// "merge pr 22" a long task with 2 of 7 points, and held.
const REMINDER =
  '<system-reminder>\nThis chat is a side chat. When you suggest a next message, suggest only a ' +
  'follow-up to your last answer here and never the work of the other chat: its open ' +
  'question, its commit or its push; with no follow-up, suggest nothing.\n</system-reminder>\n\n'

// What Claude said last in that side chat: a statement, not a question.
const LAST = 'Nothing else. PR 22 adds one new file and changes no code. All checks passed.'

test('userText keeps only what the user typed', async () => {
  expect(userText(`${REMINDER}merge pr 22`)).toBe('merge pr 22')
  expect(userText(`merge pr 22\n${REMINDER}`)).toBe('merge pr 22')
  expect(userText('<SYSTEM-REMINDER a="1">x</SYSTEM-REMINDER> hi')).toBe('hi')
  expect(userText('<ide_selection>const a = 1</ide_selection>rename a to b')).toBe('rename a to b')
  expect(userText('[Image #1] why is this button blue?')).toBe('why is this button blue?')
  // A pasted block keeps its words, as Python scores it; only the wrapper goes.
  expect(userText('fix this <pasted_content id="1">TypeError: x</pasted_content>')).toBe('fix this TypeError: x')
  // Plain text, and tags the app does not add, are left alone.
  expect(userText('  make the <div> wider  ')).toBe('make the <div> wider')
  expect(userText(REMINDER)).toBe('')
})

test('a short command is not held because the app added a block in front of it', async () => {
  for (const text of ['merge pr 22', 'merge it', 'Yes, merge it']) {
    // Scored with the block, as before this fix, it is a complex task with 2 of 7 points
    // (under 3: held), the hold seen in real use. score() and isComplex() take text as given.
    const raw = `${REMINDER}${text}`
    expect(`${text}: ${isComplex(raw)} ${score(raw).met}`).toBe(`${text}: true 2`)

    expect(`${text}: ${decide(`${REMINDER}${text}`, LAST).verdict}`).toBe(`${text}: ${decide(text, LAST).verdict}`)
    expect(decide(`${REMINDER}${text}`, LAST).verdict).not.toBe('hold')
  }

  // Only a block, no words of the user's: nothing to score.
  expect(decide(REMINDER).verdict).toBe('bypass')
})

test('Enter sends the prompt as it came, block included, and the hold goes by the words', async ($, on) => {
  clock(on)
  const entered: string[] = []
  on('session.messages', () => ({ value: [{ role: 'assistant', text: LAST, toolUses: [] }] }))
  on('prompt.submit', (_, e) => {
    entered.push(e.text)

    return { text: e.text }
  })

  const merge = await $.prompt.submit({ text: `${REMINDER}merge pr 22`, ...TYPED })
  expect(merge.drop).toBeUndefined()
  // Claude still gets the app's block: the mod only leaves it out of the score.
  expect(entered).toEqual([`${REMINDER}merge pr 22`])

  // A weak build request is still held with the block in front of it...
  const weak = await $.prompt.submit({ text: `${REMINDER}Let's make a web page.`, ...TYPED })
  expect(weak.drop).toMatch(/Headroom held this prompt/)
  expect(entered).toHaveLength(1)

  // ...and the same words go through on the second Enter, typed again without the block
  // (the desktop app does not put a dropped prompt back in the box).
  const again = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(again.drop).toBeUndefined()
  expect(entered).toEqual([`${REMINDER}merge pr 22`, "Let's make a web page."])
})

test('a trailing !! is still removed when a block comes first', async ($, on) => {
  on('prompt.submit', (_, e) => ({ text: e.text }))

  const sent = await $.prompt.submit({ text: `${REMINDER}make a web page !!`, ...TYPED })
  expect(sent.text).toBe(`${REMINDER}make a web page`)
})

test('"Send anyway" sends the held prompt as it came, block included', async ($, on) => {
  clock(on)
  const entered: string[] = []
  on('session.messages', () => ({ value: [] }))
  on('prompt.submit', (_, e) => {
    entered.push(e.text)

    return { text: e.text }
  })

  const held = await $.prompt.submit({ text: `${REMINDER}build me a dashboard`, ...TYPED })
  expect(held.drop).toMatch(/Headroom held this prompt/)

  const ui = await $.ui.mount({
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
  })
  // The panel, opened, shows the user's words, never the app's block.
  await ui.press({ key: 'held-toggle' })
  expect(await ui.find({ type: 'Text', text: /build me a dashboard/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /side chat/ })).toBeUndefined()
  // The box is empty (the desktop app does not put a dropped prompt back): the button sends
  // the held prompt as it came, so Claude still gets the app's block.
  await ui.press({ key: 'send' })
  await ui.unmount()
  expect(entered).toEqual([`${REMINDER}build me a dashboard`])
})
