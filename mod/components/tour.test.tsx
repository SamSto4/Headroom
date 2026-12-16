// The first-run tour: the first time the mod is used, a demo panel shows above
// the prompt box and small callouts point at each part in turn. Enter (or the Next button)
// moves on, Escape (or Skip) ends it. It shows once: a "seen" file in Headroom's data folder
// says so. /headroom-tour shows it again.
//
// Its first step is one question: how long the person has used A.I. and at what
// level, one pick from four. A button or, in the terminal, a digit 1 to 4 picks; the pick is
// saved in `profile.json` in the data folder. Moving on without a pick saves nothing.

import type { PromptEditInput, PromptEditResult } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import type { EngineInterface } from 'claude-code'

import { parseLevel, readLevel, writeLevel } from '../hooks/profile'
import type { Level } from '../hooks/profile'
import { tourKey } from '../hooks/tour'
import type { PromptKey } from '../hooks/tour'
import { afterKey, isQuestion, LEVELS, nextStep, stepLabel, TOUR_DEMO, TOUR_STEPS, wrapWords } from './tour'
import type { TourTarget } from './tour'
import { lines, textOf, walk } from './test-draw'
import { calloutBox, COMPACT_ROWS, FULL_ROWS, questionRows } from './tour-terminal'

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
const SURFACES = ['terminal', 'desktop', 'vscode'] as const
const SEEN = '/home/sam/.headroom/tour-seen'
const PROFILE = '/home/sam/.headroom/profile.json'
// The steps after the question: each has a callout that points at a part of the demo panel.
const POINTING: readonly TourTarget[] = TOUR_STEPS.flatMap(s => (s.target === 'question' ? [] : [s.target]))
const QUESTION = TOUR_STEPS[0]?.lines ?? ['no question']
const START = { cwd: '/', surface: 'terminal', isInteractive: true } as const
// /headroom-tour, as typed at the prompt.
const RUN_TOUR = {
  command: 'headroom-tour',
  args: '',
  origin: { kind: 'composer' },
  presentation: { isFullscreen: false, columns: 80 },
} as const

type Engine = Parameters<TestBody>[0]
type Surface = (typeof SURFACES)[number]

const posix = (path: string): string => path.replace(/^[A-Za-z]:/, '').split(String.fromCharCode(92)).join('/')

// Stands for the engine: a home folder, a disk kept in memory, the prompt box, and the list
// of slash commands registered.
const engine = (on: Parameters<TestBody>[1], seen = false, now = 1000) => {
  const files = new Map<string, string>(seen ? [[SEEN, 'seen\n']] : [])
  const commands: string[] = []
  const box = { text: '' }
  // isTaken: another chat creates the seen file between this one's look and its write.
  const disk = { isBroken: false, isTaken: false, home: '/home/sam' as string | undefined }
  const clock = mock.clock(on, { now })
  on('session.messages', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? disk.home : undefined }))
  on('fs.read', (_, e) => {
    const text = files.get(posix(e.path))

    // As the engine does: a missing file rejects.
    if (disk.isBroken || text === undefined) {
      throw new Error('ENOENT')
    }

    return { value: text }
  })
  on('fs.exists', (_, e) => {
    if (disk.isBroken) {
      throw new Error('disk gone')
    }

    return { value: files.has(posix(e.path)) }
  })
  on('fs.write', (_, e) => {
    if (disk.isBroken) {
      throw new Error('disk gone')
    }

    // As the engine does: with `ifVersion: 0` the write lands only while the file is absent.
    if (e.ifVersion === 0 && (files.has(posix(e.path)) || disk.isTaken)) {
      return { value: { isSet: false, version: 1 } }
    }

    files.set(posix(e.path), e.text)

    return { value: e.ifVersion === undefined ? undefined : { isSet: true, version: 1 } }
  })
  on('command.register', (_, e) => {
    commands.push(e.name)

    return { value: { command: e.name } }
  })
  on('prompt.read', () => ({ value: { text: box.text, cursor: box.text.length } }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', () => ({ value: undefined }))
  on('session.attach', (_, e) => ({ clientId: e.clientId }))
  on('session.surfaces', () => ({ value: [] }))
  on('prompt.edit', (_, e) => {
    const text = e.text.slice(0, e.start) + e.inputText + e.text.slice(e.end)

    return { text, cursor: e.start + e.inputText.length }
  })
  on('prompt.change', (_, e) => ({ text: e.text }))

  // A chat starts, and what the mod does in the background for it has finished. `surface`:
  // where it draws from the start; null for a script (claude -p) or an app yet to attach.
  const start = async ($: Engine, surface: 'terminal' | null = 'terminal') => {
    await $.session.start({ ...START, surface, isInteractive: surface !== null })
    await clock.settle()
  }

  return { files, commands, box, disk, clock, start }
}

type Size = { bodyColumns?: number; maxRows?: number; hasSurvey?: boolean }

const drawn = async ($: Engine, surface: Surface, size: Size = {}) => {
  const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, ...size }, surface })
  const tree = await ui.drawn()
  await ui.unmount()

  return tree
}

const press = async ($: Engine, surface: Surface, key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  await ui.press({ key })
  await ui.unmount()
}

// Keys at the terminal's prompt. The terminal raises each as `ui.key`, which the kit cannot
// raise, so these tests call what the mod's `ui.key` hook calls (`tourKey`), with a tour and
// a prompt box of their own. `press` answers whether the tour took the key (true) or left it
// to the prompt (false).
const atPrompt = (first: number | null = 0) => {
  const tour = { step: first, box: '', isBoxBroken: false, level: undefined as Level | undefined }
  // A plain key, as the terminal hands it: Enter is bound to sending unless the test says otherwise.
  const press = (key: string, more: Partial<PromptKey> = {}): Promise<boolean> =>
    tourKey(
      { key, ...(key === 'return' ? { action: 'chat:submit' } : {}), ...more },
      tour.step,
      async () => {
        if (tour.isBoxBroken) {
          throw new Error('no box')
        }

        return tour.box
      },
      (step, level) => {
        tour.step = step
        tour.level = level ?? tour.level
      },
    )

  return { tour, press }
}

/** The callout floating over the demo panel: its words, or undefined when none is drawn. */
const callout = (tree: unknown): string | undefined => {
  const floats = walk(tree).filter(n => n.type === 'Box' && n.props?.position === 'absolute')

  expect(floats.length).toBeLessThanOrEqual(1)

  return floats[0] === undefined ? undefined : textOf(floats[0])
}

/** Which step the tour is on, read off the screen; undefined when no tour shows. */
const stepShown = async ($: Engine, surface: Surface = 'terminal'): Promise<number | undefined> => {
  const found = /step (\d) of (\d)/.exec(textOf(await drawn($, surface)))

  return found === null ? undefined : Number(found[1])
}

/** The tour from its start, past the question (Next: nothing is picked), on the first demo step. */
const toDemo = async ($: Engine) => {
  await $.command.run(RUN_TOUR)
  await press($, 'terminal', 'tour-next')
}

test('pure: the question, then 6 short steps in order, each a line or two, and what a key does', () => {
  expect(TOUR_STEPS.map(s => s.target)).toEqual(['question', 'score', 'bars', 'evidence', 'add', 'toggle', 'rules'])
  expect(isQuestion(0)).toBe(true)
  expect(TOUR_STEPS.map((_, i) => isQuestion(i)).filter(Boolean)).toEqual([true])
  expect(TOUR_STEPS.length).toBeGreaterThanOrEqual(5)
  expect(TOUR_STEPS.length).toBeLessThanOrEqual(7)

  for (const step of TOUR_STEPS) {
    expect(step.lines.length).toBeGreaterThanOrEqual(1)
    expect(step.lines.length).toBeLessThanOrEqual(2)

    for (const line of step.lines) {
      expect(line.length).toBeLessThanOrEqual(58)
    }
  }

  expect(stepLabel(0)).toBe('step 1 of 7')
  expect(stepLabel(6)).toBe('step 7 of 7')
  expect(nextStep(0)).toBe(1)
  expect(nextStep(6)).toBeNull()

  // Enter with an empty box moves on and is taken; with a draft in the box it is the draft's.
  expect(afterKey(0, 'return', true)).toEqual({ step: 1, isTaken: true })
  expect(afterKey(6, 'return', true)).toEqual({ step: null, isTaken: true })
  expect(afterKey(2, 'return', false)).toEqual({ step: 2, isTaken: false })
  // Escape ends it, whatever is in the box, and is left to the prompt: it may be stopping Claude.
  expect(afterKey(2, 'escape', true)).toEqual({ step: null, isTaken: false })
  expect(afterKey(2, 'escape', false)).toEqual({ step: null, isTaken: false })
  // No other key is the tour's.
  expect(afterKey(2, 'tab', true)).toEqual({ step: 2, isTaken: false })
  // A digit 1 to 4 picks a level on the question, with an empty box, and nowhere else.
  expect(afterKey(0, '1', true)).toEqual({ step: 1, isTaken: true, level: 1 })
  expect(afterKey(0, '4', true)).toEqual({ step: 1, isTaken: true, level: 4 })
  expect(afterKey(0, '4', false)).toEqual({ step: 0, isTaken: false })
  expect(afterKey(0, '5', true)).toEqual({ step: 0, isTaken: false })
  expect(afterKey(0, '0', true)).toEqual({ step: 0, isTaken: false })
  expect(afterKey(1, '1', true)).toEqual({ step: 1, isTaken: false })

  // The question is one fixed sentence, word for word, and its four levels are short.
  expect(QUESTION.join(' ')).toBe('Really quickly, how long have you used A.I. and at what level is your proficiency?')
  expect(LEVELS.map(l => l.level)).toEqual([1, 2, 3, 4])
  expect(LEVELS.map(l => `${l.name}: ${l.detail}`)).toEqual([
    'Just starting: under 3 months, beginner',
    'Getting there: a few months, some practice',
    'Comfortable: about a year, confident',
    'Expert: years, advanced',
  ])

  // Words are broken between words, never inside one that fits.
  expect(wrapWords('how long have you used A.I.', 12)).toEqual(['how long', 'have you', 'used A.I.'])
  expect(wrapWords('short', 12)).toEqual(['short'])
  expect(wrapWords('abcdefghij', 4)).toEqual(['abcd', 'efgh', 'ij'])
  expect(wrapWords('', 4)).toEqual([])

  // What the steps say, in plain words.
  const said = TOUR_STEPS.map(s => s.lines.join(' '))
  expect(said[1]).toMatch(/7 points/)
  expect(said[2]).toMatch(/5 bars/)
  expect(said[3]).toMatch(/words Headroom found/)
  expect(said[4]).toMatch(/missing points/)
  expect(said[5]).toMatch(/More/)
  expect(said[5]).toMatch(/Less/)
  expect(said[6]).toMatch(/held once/)
  expect(said[6]).toMatch(/tip/)
  expect(said[6]).toMatch(/quiet/)
  expect(said[6]).toMatch(/never rewrites/)

  // The demo panel: 4.3, three points met with the words found, four not.
  expect(TOUR_DEMO.score).toBe('4.3')
  expect(TOUR_DEMO.rows.map(r => r.label)).toEqual(['Goal', 'Where', 'Context', 'Finished product', 'Example', 'Constraints', 'Plan'])
  expect(TOUR_DEMO.rows.map(r => r.isMet)).toEqual([true, true, true, false, false, false, false])
  expect(TOUR_DEMO.rows.slice(0, 3).map(r => r.text)).toEqual(['found "should be"', 'found "like"', 'found "must"'])
})

test('first use: the tour shows on every surface: the question, then the demo panel and a callout that floats', async ($, on) => {
  const { files, commands, start } = engine(on)

  expect(await stepShown($)).toBeUndefined()
  await start($)
  expect(files.get(SEEN)).toBeDefined()
  expect(commands).toEqual(['headroom-tour'])

  // First the question, on its own: no demo panel yet, nothing floating.
  for (const surface of SURFACES) {
    const tree = await drawn($, surface)

    expect(textOf(tree)).toContain(surface === 'terminal' ? QUESTION.join('') : QUESTION.join(' '))
    expect(textOf(tree)).toMatch(/step 1 of 7/)
    expect(textOf(tree)).not.toMatch(/4\.3|WHAT TO ADD/)
    expect(callout(tree)).toBeUndefined()
  }

  await press($, 'terminal', 'tour-next')

  for (const surface of SURFACES) {
    const tree = await drawn($, surface)
    const all = lines(tree).join('\n')

    expect(all).toMatch(/4\.3/)
    expect(all).toMatch(/Goal +\S+ +found "should be"/)
    expect(all).toMatch(/Where +\S+ +found "like"/)
    expect(all).toMatch(/Context +\S+ +found "must"/)
    expect(all).toMatch(/Finished product +\S+ +\w/)
    expect(all).toMatch(/Plan +\S+ +\w/)
    expect(all).toMatch(/WHAT TO ADD/)
    expect(textOf(tree)).toMatch(surface === 'terminal' ? /\[less ▾\]/ : /\[Less\]/)
    expect(textOf(tree)).toMatch(/\[⏎ Next\]/)
    expect(textOf(tree)).toMatch(/\[Skip\]/)

    // One callout, out of the flow, pointing at the score.
    const said = callout(tree)
    expect(said).toMatch(/[▲▼◀▶]/)
    expect(said).toMatch(/7 points/)
    expect(said).toMatch(/step 2 of 7/)
  }

  // Nothing was picked: nothing was saved.
  expect([...files.keys()]).toEqual([SEEN])
})

test('the Next button walks the steps in order on every surface, each with its own callout, then the tour is gone', async ($, on) => {
  engine(on, true)

  for (const surface of SURFACES) {
    await $.command.run(RUN_TOUR)

    for (let i = 0; i < TOUR_STEPS.length; i++) {
      const tree = await drawn($, surface)
      // The question is a card of its own; every other step is a callout on the demo panel.
      const said = isQuestion(i) ? textOf(tree) : callout(tree)

      expect(said).toContain(TOUR_STEPS[i]?.lines[0] ?? 'no such step')
      expect(said).toContain(stepLabel(i))
      // The last step's button says so.
      expect(textOf(tree)).toContain(i === TOUR_STEPS.length - 1 ? '[⏎ Done]' : '[⏎ Next]')
      await press($, surface, 'tour-next')
    }

    expect(await stepShown($, surface)).toBeUndefined()
    // After the tour, the idle line, with its Score button.
    expect(textOf(await drawn($, surface))).toBe(surface === 'terminal' ? '[Headroom][score ▸]' : '[Headroom][Score]')
  }
})

test('Skip ends the tour at once, on any step after the question', async ($, on) => {
  const { start } = engine(on)
  await start($)

  for (const surface of SURFACES) {
    await $.command.run(RUN_TOUR)
    await press($, surface, 'tour-next')
    expect(await stepShown($, surface)).toBe(2)
    await press($, surface, 'tour-skip')
    expect(await stepShown($, surface)).toBeUndefined()
  }
})

test('in the terminal Enter at an empty prompt moves on and is taken; Escape ends it and still reaches the prompt', async () => {
  const { tour, press } = atPrompt()

  expect(await press('return')).toBe(true)
  expect(tour.step).toBe(1)
  expect(await press('return')).toBe(true)
  expect(tour.step).toBe(2)
  // Any other key is the prompt's.
  expect(await press('tab')).toBe(false)
  expect(await press('a')).toBe(false)
  expect(tour.step).toBe(2)

  expect(await press('escape')).toBe(false)
  expect(tour.step).toBeNull()

  // With no tour the keys are the prompt's again.
  expect(await press('return')).toBe(false)
  expect(await press('escape')).toBe(false)
  expect(tour.step).toBeNull()
})

test('Enter walks every step in order to the end', async () => {
  const { tour, press } = atPrompt()
  const seen: (number | null)[] = []

  for (let i = 0; i < TOUR_STEPS.length; i++) {
    seen.push(tour.step)
    expect(await press('return')).toBe(true)
  }

  expect(seen).toEqual([0, 1, 2, 3, 4, 5, 6])
  expect(tour.step).toBeNull()
})

test('a prompt always wins: Enter on a draft is the draft\'s, and sending a prompt ends the tour', async ($, on) => {
  const { tour, press } = atPrompt()

  tour.box = 'fix the typo in README.md'
  expect(await press('return')).toBe(false)
  expect(tour.step).toBe(0)
  // A box that cannot be read counts as a draft: Enter is never taken from a prompt.
  tour.box = ''
  tour.isBoxBroken = true
  expect(await press('return')).toBe(false)
  expect(tour.step).toBe(0)
  // Escape ends the tour all the same.
  expect(await press('escape')).toBe(false)
  expect(tour.step).toBeNull()

  // On screen: a prompt sent while the tour shows goes through, and the tour is gone.
  const { clock, start } = engine(on)
  await start($)
  expect(await stepShown($)).toBe(1)

  const sent = await $.prompt.submit({ text: 'thanks, that looks right', ...TYPED })
  await clock.settle()
  expect(sent.drop).toBeUndefined()
  expect(await stepShown($)).toBeUndefined()
})

test('a held prompt shows its panel, not the tour', async ($, on) => {
  const { clock, start } = engine(on)
  await start($)
  expect(await stepShown($)).toBe(1)

  const held = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  await clock.settle()
  expect(held.drop).toMatch(/Headroom held this prompt/)

  const tree = await drawn($, 'terminal')
  expect(textOf(tree)).toMatch(/prompt held/)
  expect(callout(tree)).toBeUndefined()
})

test('it shows once: not in the next chat, and not when the seen file is already there', async ($, on) => {
  const { files, start } = engine(on)

  await start($)
  expect(await stepShown($)).toBe(1)
  // Skip passes the question, then ends the tour.
  await press($, 'terminal', 'tour-skip')
  expect(await stepShown($)).toBe(2)
  await press($, 'terminal', 'tour-skip')
  expect(await stepShown($)).toBeUndefined()

  // The next chat (a /clear, a restart): the file says it was seen.
  await start($)
  expect(await stepShown($)).toBeUndefined()
  expect([...files.keys()]).toEqual([SEEN])
})

test('someone who has seen it gets no tour', async ($, on) => {
  const { files, start } = engine(on, true)
  const before = files.get(SEEN)

  await start($)
  expect(await stepShown($)).toBeUndefined()
  expect(files.get(SEEN)).toBe(before)
})

test('/headroom-tour shows it again from step 1 and leaves the seen file alone', async ($, on) => {
  const { files, start } = engine(on, true)
  const before = files.get(SEEN)

  await start($)
  expect(await stepShown($)).toBeUndefined()

  const ran = await $.command.run(RUN_TOUR)
  expect(ran.text).toMatch(/tour/i)
  // What it says holds on every surface: the buttons, not keys only the terminal has.
  expect(ran.text).toMatch(/Next/)
  expect(ran.text).not.toMatch(/Enter|Escape/)
  expect(await stepShown($)).toBe(1)
  await press($, 'terminal', 'tour-next')
  expect(await stepShown($)).toBe(2)

  // Run again mid-tour: back to the first step.
  await $.command.run(RUN_TOUR)
  expect(await stepShown($)).toBe(1)
  expect(files.get(SEEN)).toBe(before)
})

test('no tour with no surface to draw it on, or when the seen file cannot be checked or written', async ($, on) => {
  const { files, disk, start } = engine(on)

  // A script (claude -p): no surface to show it on, and it is not counted as seen.
  await start($, null)
  expect(await stepShown($)).toBeUndefined()
  expect(files.has(SEEN)).toBe(false)

  // The disk fails: no tour, rather than one that would show every time.
  disk.isBroken = true
  await start($)
  expect(await stepShown($)).toBeUndefined()

  // Two chats start at once and the other one's write lands first: its tour, not this one's.
  disk.isBroken = false
  disk.isTaken = true
  await start($)
  expect(await stepShown($)).toBeUndefined()

  disk.isTaken = false
  await start($)
  expect(await stepShown($)).toBe(1)
  expect(files.get(SEEN)).toBe('seen\n')
})

test('the desktop app attaching after the chat started gets the tour then, and only then is it counted as seen', async ($, on) => {
  const { files, clock, start } = engine(on)

  // The chat starts with no surface yet (the app runs it and attaches later): nothing is claimed.
  await start($, null)
  expect(files.has(SEEN)).toBe(false)
  expect(await stepShown($, 'desktop')).toBeUndefined()

  await $.session.attach({ surface: 'desktop', clientId: 'desktop:default' })
  await clock.settle()
  expect(files.get(SEEN)).toBe('seen\n')
  expect(await stepShown($, 'desktop')).toBe(1)

  // A second client joining (a phone, VS Code) starts nothing over.
  await press($, 'desktop', 'tour-next')
  await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  await clock.settle()
  expect(await stepShown($, 'vscode')).toBe(2)

  await press($, 'desktop', 'tour-skip')
  await $.session.attach({ surface: 'desktop', clientId: 'desktop:2' })
  await clock.settle()
  expect(await stepShown($, 'desktop')).toBeUndefined()
})

test('only a plain Enter that sends is the tour\'s: not shift+Enter, ctrl or meta, nor an Enter bound to something else', async () => {
  const { tour, press } = atPrompt()

  expect(await press('return', { shift: true })).toBe(false)
  expect(await press('return', { meta: true })).toBe(false)
  expect(await press('return', { ctrl: true })).toBe(false)
  // Someone bound Enter to a new line, or to nothing.
  expect(await press('return', { action: 'chat:newline' })).toBe(false)
  expect(await press('return', { action: undefined })).toBe(false)
  // A modified Escape is not the tour's either.
  expect(await press('escape', { shift: true })).toBe(false)
  expect(tour.step).toBe(0)

  expect(await press('return')).toBe(true)
  expect(tour.step).toBe(1)
})

const parentOf = (tree: unknown, child: unknown): { type: string; props?: Record<string, unknown>; children?: unknown[] } | undefined =>
  walk(tree).find(n => (n.children ?? []).includes(child))

test('desktop: a callout about the rows or WHAT TO ADD hangs on a full-width anchor, never inside a narrow cell', async ($, on) => {
  const { start } = engine(on)
  await start($)

  for (const surface of ['desktop', 'vscode'] as const) {
    await $.command.run(RUN_TOUR)

    for (const step of TOUR_STEPS) {
      const tree = await drawn($, surface)
      const float = walk(tree).find(n => n.props?.position === 'absolute')
      const parent = parentOf(tree, float)

      // The question has no callout: its card is all there is.
      if (step.target === 'question') {
        expect(float).toBeUndefined()
        await press($, surface, 'tour-next')
        continue
      }

      expect(float).toBeDefined()
      // Its parent is never a narrow cell (a 5-cell bar holder would wrap the words to one
      // per line): it is the card, or an empty anchor as wide as the card.
      if (step.target === 'bars' || step.target === 'evidence' || step.target === 'add') {
        expect(parent?.props).toMatchObject({ height: 0, width: '100%' })
        expect(float?.props?.bottom).toBe(0)
        // The anchor sits in a column of full-width rows, not beside anything.
        expect(String(parentOf(tree, parent)?.props?.flexDirection)).toBe('column')
      } else {
        expect(parent).toBe(walk(tree)[0])
      }

      await press($, surface, 'tour-next')
    }
  }
})

test('terminal: every callout stays inside the panel at any width', () => {
  for (const columns of [200, 120, 80, 73, 72, 60, 50, 40, 34]) {
    for (const target of POINTING) {
      const box = calloutBox(target, columns)

      // The panel's inside is columns - 2 wide (its border); the callout never passes it.
      expect(box.width).toBeGreaterThanOrEqual(16)
      expect((box.left ?? 0) + (box.right ?? 0) + box.width).toBeLessThanOrEqual(columns - 2)
      expect(box.left ?? 0).toBeGreaterThanOrEqual(0)
      expect(box.top).toBeGreaterThanOrEqual(1)
    }
  }

  // Wide enough, a callout is as wide as its longest line needs and where its part is.
  expect(calloutBox('bars', 100)).toEqual({ top: 4, left: 17, width: 62 })
  expect(calloutBox('evidence', 100)).toEqual({ top: 4, left: 25, width: 62 })
  expect(calloutBox('score', 100)).toEqual({ top: 1, right: 7, width: 62 })
  // At 80 columns the bars callout has moved one column left to fit.
  expect(calloutBox('bars', 80)).toEqual({ top: 4, left: 16, width: 62 })
  // Narrow, it shrinks and moves left.
  expect(calloutBox('evidence', 60)).toEqual({ top: 4, left: 2, width: 56 })
  expect(calloutBox('score', 60)).toEqual({ top: 1, right: 7, width: 49 })
})

test('terminal: the drawn callout uses that box at the width the band has', async ($, on) => {
  const { start } = engine(on)
  await start($)

  for (const bodyColumns of [80, 50]) {
    await toDemo($)

    for (const target of POINTING) {
      const float = walk(await drawn($, 'terminal', { bodyColumns })).find(n => n.props?.position === 'absolute')

      expect(float?.props).toMatchObject(calloutBox(target, bodyColumns))
      await press($, 'terminal', 'tour-next')
    }

    expect(await stepShown($)).toBeUndefined()
  }
})

test('terminal: with too few rows for the demo panel the tour is compact, and still walks every step', async ($, on) => {
  const { start } = engine(on)
  await start($)

  // Room enough: the whole panel.
  await press($, 'terminal', 'tour-next')
  expect(lines(await drawn($, 'terminal', { maxRows: FULL_ROWS })).length).toBeGreaterThan(COMPACT_ROWS)
  expect(callout(await drawn($, 'terminal', { maxRows: FULL_ROWS }))).toBeDefined()

  // The question's own box is smaller than the demo panel: 10 rows at this width.
  const boxRows = questionRows(QUESTION, BAND.props.bodyColumns)
  expect(boxRows).toBe(10)
  expect(boxRows).toBeLessThan(FULL_ROWS)

  for (const maxRows of [FULL_ROWS - 1, boxRows, boxRows - 1, 8, COMPACT_ROWS]) {
    await $.command.run(RUN_TOUR)

    for (let i = 0; i < TOUR_STEPS.length; i++) {
      const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, maxRows }, surface: 'terminal' })
      const tree = await ui.drawn()
      const shown = lines(tree)
      const all = textOf(tree)

      // The question's box, where there are rows for all of it: exactly as tall as counted.
      if (isQuestion(i) && maxRows >= boxRows) {
        expect(shown.length).toBe(boxRows)
        expect(all).toContain(QUESTION.join(''))
        expect(all).toContain(stepLabel(i))
        await ui.press({ key: 'tour-next' })
        await ui.unmount()
        continue
      }

      // Nothing floats, nothing wraps or scrolls, and it fits the rows there are.
      expect(shown.length).toBeLessThanOrEqual(COMPACT_ROWS)
      expect(shown.length).toBeLessThanOrEqual(maxRows)
      expect(walk(tree)[0]?.props?.height).toBe(shown.length)
      expect(walk(tree)[0]?.props?.overflow).toBe('hidden')

      for (const node of walk(tree)) {
        expect(node.props?.position).toBeUndefined()
        expect(node.props?.borderStyle).toBeUndefined()
        expect(node.props?.wrap === 'wrap').toBe(false)
      }

      // One line of the demo (or, for the question, its first line), the step's words,
      // which step, and the buttons.
      expect(shown[0]).toMatch(isQuestion(i) ? /Headroom +· Really quickly/ : /Headroom +tour · a made-up prompt: 4\.3\/10/)
      expect(all).toContain(TOUR_STEPS[i]?.lines.join('') ?? 'no such step')
      expect(all).toContain(stepLabel(i))
      expect(all).toContain(i === TOUR_STEPS.length - 1 ? '[⏎ Done]' : '[⏎ Next]')
      expect(all).toContain('[Skip]')
      await ui.press({ key: 'tour-next' })
      await ui.unmount()
    }

    expect(textOf(await drawn($, 'terminal', { maxRows }))).toBe('[Headroom][score ▸]')  // the idle line
  }
})

type Editor = {
  edit: (e: PromptEditInput) => Promise<PromptEditResult>
  change: (e: { text: string; cursor: number; origin: { kind: string } }) => Promise<unknown>
}

test('a draft\'s live score is drawn instead of the tour, so the demo is never read as the draft\'s score', async ($, on) => {
  const { clock, start } = engine(on)
  await start($)
  expect(await stepShown($)).toBe(1)

  // A complex task is typed: its own live score takes the band (shown while typing).
  const draft = "Let's make a web page for the bakery"
  await ($.prompt as unknown as Editor).edit({ origin: { kind: 'composer' }, text: '', cursor: 0, start: 0, end: 0, inputText: draft })
  await clock.settle()

  for (const surface of SURFACES) {
    const tree = await drawn($, surface)

    expect(textOf(tree)).toMatch(/1\.2\/10 · add: /)
    expect(textOf(tree)).not.toMatch(/4\.3/)
    expect(callout(tree)).toBeUndefined()
    expect(textOf(tree)).not.toMatch(/made-up prompt|Tour/)
  }

  // Sent: the tour is over, though it was not on screen when Enter was pressed.
  await $.prompt.submit({ text: 'thanks, that looks right', ...TYPED })
  await clock.settle()
  expect(await stepShown($)).toBeUndefined()
  expect(textOf(await drawn($, 'terminal'))).not.toMatch(/made-up prompt/)
})

test('the tour comes back when the draft is cleared without being sent', async ($, on) => {
  const { clock, start } = engine(on)
  await start($)
  await press($, 'terminal', 'tour-next')

  const draft = "Let's make a web page for the bakery"
  await ($.prompt as unknown as Editor).edit({ origin: { kind: 'composer' }, text: '', cursor: 0, start: 0, end: 0, inputText: draft })
  await clock.settle()
  expect(await stepShown($)).toBeUndefined()

  await ($.prompt as unknown as Editor).change({ text: '', cursor: 0, origin: { kind: 'clear' } })
  await clock.settle()
  expect(await stepShown($)).toBe(2)
})

test('a survey in the band is left alone: no tour is drawn over it', async ($, on) => {
  const { start } = engine(on)
  await start($)

  expect(callout(await drawn($, 'terminal', { hasSurvey: true }))).toBeUndefined()
  expect(textOf(await drawn($, 'terminal', { hasSurvey: true }))).toBe('')
  expect(await stepShown($)).toBe(1)
})

// The question.

const show = (tree: unknown): string => lines(tree).join('\n')

test('the question in the terminal, at 80 and at 50 columns: the exact words, a button per level, Next and Skip', async ($, on) => {
  const { start } = engine(on)
  await start($)

  for (const bodyColumns of [80, 50]) {
    const tree = await drawn($, 'terminal', { bodyColumns })
    const shown = lines(tree)
    const all = textOf(tree)

    // A box of its own, as wide as the band, and never taller than counted: nothing in it
    // wraps (each line is broken here or cut), so it cannot grow and scroll.
    expect(walk(tree)[0]?.props).toMatchObject({ width: bodyColumns, borderStyle: 'round' })
    expect(shown.length).toBe(questionRows(QUESTION, bodyColumns))
    expect(shown.length).toBeLessThanOrEqual(BAND.props.maxRows)

    for (const node of walk(tree)) {
      expect(node.props?.wrap === 'wrap').toBe(false)
      expect(node.props?.position).toBeUndefined()
    }

    expect(show(tree)).toMatch(/Headroom +tour · one quick question +· +step 1 of 7/)
    expect(all).toContain('Really quickly, how long have you used A.I.')
    expect(all).toContain('and at what level is your proficiency?')
    expect(shown.filter(l => /^│ \[\d  /.test(l))).toEqual([
      '│ [1  Just starting: under 3 months, beginner]',
      '│ [2  Getting there: a few months, some practice]',
      '│ [3  Comfortable: about a year, confident]',
      '│ [4  Expert: years, advanced]',
    ])
    expect(all).toContain('[⏎ Next]')
    expect(all).toContain('[Skip]')
    expect(all).toMatch(/1-4 pick · Enter next · Esc ends the tour/)
    // No demo panel behind it.
    expect(all).not.toMatch(/4\.3|made-up|WHAT TO ADD/)
  }

  // Narrower than the question's lines: they are broken between words, and the box is
  // counted taller by exactly those lines.
  const narrow = await drawn($, 'terminal', { bodyColumns: 34 })
  expect(questionRows(QUESTION, 34)).toBe(12)
  expect(lines(narrow).length).toBe(12)
  expect(lines(narrow).slice(2, 6).map(l => l.trimEnd())).toEqual(['│ Really quickly, how long have', '│ you used A.I.', '│ and at what level is your', '│ proficiency?'])
})

test('the question in a short terminal is compact: 4 rows, the levels as four small buttons, at 80 and at 50 columns', async ($, on) => {
  const { files, start } = engine(on)
  await start($)

  for (const bodyColumns of [80, 50]) {
    const tree = await drawn($, 'terminal', { bodyColumns, maxRows: 9 })
    const shown = lines(tree)

    expect(walk(tree)[0]?.props).toMatchObject({ width: bodyColumns, height: COMPACT_ROWS, overflow: 'hidden' })
    expect(shown).toEqual([
      'Headroom  · Really quickly, how long have you used A.I.',
      'and at what level is your proficiency?',
      '[1] [2] [3] [4] 1 just starting · 2 getting there · 3 comfortable · 4 expert',
      '[⏎ Next] [Skip] step 1 of 7 · 1-4 pick · Esc ends the tour',
    ])

    for (const node of walk(tree)) {
      expect(node.props?.wrap === 'wrap').toBe(false)
      expect(node.props?.borderStyle).toBeUndefined()
    }
  }

  // Its small buttons pick too.
  const ui = await $.ui.mount({ ...BAND, props: { ...BAND.props, maxRows: 9 }, surface: 'terminal' })
  await ui.press({ key: 'tour-level-2' })
  await ui.unmount()
  expect(parseLevel(files.get(PROFILE) ?? '')).toBe(2)
  expect(await stepShown($)).toBe(2)
})

test('the question in the desktop app and VS Code: a card with the question and a button per level', async ($, on) => {
  const { start } = engine(on)
  await start($)

  for (const surface of ['desktop', 'vscode'] as const) {
    const tree = await drawn($, surface)

    expect(lines(tree)).toEqual([
      '╭──',
      '│ Headroom  Tour ',
      '│ One quick question first. It stays on this computer.',
      '│ Really quickly, how long have you used A.I. and at what level is your proficiency?',
      '│ [Just starting: under 3 months, beginner]',
      '│ [Getting there: a few months, some practice]',
      '│ [Comfortable: about a year, confident]',
      '│ [Expert: years, advanced]',
      '│ [⏎ Next] [Skip] step 1 of 7 · /headroom-tour shows this again',
      '╰──',
    ])
    expect(callout(tree)).toBeUndefined()
  }
})

test('a level\'s button saves the level and moves on, on every surface; a new pick replaces the old', async ($, on) => {
  // 9 Dec 2026, 23:30 UTC.
  const { files, start } = engine(on, false, Date.UTC(2026, 11, 9, 23, 30))
  await start($)

  await press($, 'terminal', 'tour-level-1')
  expect(files.get(PROFILE)).toBe('{"level":1,"set":"2026-12-09"}\n')
  expect(await stepShown($)).toBe(2)
  // On the demo steps there is no level to press.
  expect(textOf(await drawn($, 'terminal'))).not.toMatch(/Just starting/)

  // /headroom-tour asks again, and the new pick is the one kept.
  let picked = 1

  for (const surface of ['desktop', 'vscode', 'terminal'] as const) {
    picked++
    await $.command.run(RUN_TOUR)
    expect(await stepShown($, surface)).toBe(1)
    await press($, surface, `tour-level-${picked}`)
    expect(files.get(PROFILE)).toBe(`{"level":${picked},"set":"2026-12-09"}\n`)
    expect(parseLevel(files.get(PROFILE) ?? '')).toBe(picked)
    expect(await stepShown($, surface)).toBe(2)
  }

  expect([...files.keys()].sort()).toEqual([PROFILE, SEEN])
})

test('Next, Skip and Enter on the question move on and save nothing', async ($, on) => {
  const { files, clock, start } = engine(on)
  await start($)

  for (const surface of SURFACES) {
    for (const key of ['tour-next', 'tour-skip']) {
      await $.command.run(RUN_TOUR)
      expect(await stepShown($, surface)).toBe(1)
      await press($, surface, key)
      // On to the first demo step: Skip here passes the question, it does not end the tour.
      expect(await stepShown($, surface)).toBe(2)
    }
  }

  // Enter with nothing typed, where a surface raises that as a submit.
  await $.command.run(RUN_TOUR)
  await drawn($, 'terminal')
  await $.prompt.submit({ text: '', ...TYPED })
  await clock.settle()
  expect(await stepShown($)).toBe(2)

  // Enter at the terminal's prompt: on to the next step, with no level.
  const { tour, press: key } = atPrompt()
  expect(await key('return')).toBe(true)
  expect(tour.step).toBe(1)
  expect(tour.level).toBeUndefined()
  // Escape ends the tour as on any step, saves nothing and still reaches the prompt.
  const again = atPrompt()
  expect(await again.press('escape')).toBe(false)
  expect(again.tour.step).toBeNull()
  expect(again.tour.level).toBeUndefined()

  expect([...files.keys()]).toEqual([SEEN])
})

test('in the terminal the digits 1 to 4 pick a level, only on the question and only with an empty prompt box', async () => {
  for (const level of [1, 2, 3, 4] as const) {
    const { tour, press } = atPrompt()

    expect(await press(String(level))).toBe(true)
    expect(tour.level).toBe(level)
    expect(tour.step).toBe(1)
  }

  // Any other key on the question is the prompt's, a digit out of range too.
  const { tour, press } = atPrompt()

  for (const key of ['0', '5', '9', 'a', 'tab', 'space', 'backspace']) {
    expect(await press(key)).toBe(false)
  }

  // A digit with a modifier is not a pick.
  expect(await press('2', { ctrl: true })).toBe(false)
  expect(await press('2', { meta: true })).toBe(false)
  expect(await press('2', { shift: true })).toBe(false)
  // With a draft in the box a digit is typed into it; a box that cannot be read counts as a draft.
  tour.box = 'add 2 tests'
  expect(await press('2')).toBe(false)
  tour.box = ''
  tour.isBoxBroken = true
  expect(await press('2')).toBe(false)
  expect(tour.step).toBe(0)
  expect(tour.level).toBeUndefined()

  // Blank space in the box is still an empty box.
  tour.isBoxBroken = false
  tour.box = '  '
  expect(await press('3')).toBe(true)
  expect(tour.level).toBe(3)
  expect(tour.step).toBe(1)

  // On every later step, and with no tour, a digit goes to the prompt, and the box is not even read.
  for (const step of [1, 2, 3, 4, 5, 6, null]) {
    const later = atPrompt(step)
    later.tour.isBoxBroken = true

    for (const key of ['1', '2', '3', '4']) {
      expect(await later.press(key)).toBe(false)
    }

    expect(later.tour.step).toBe(step)
    expect(later.tour.level).toBeUndefined()
  }
})

test('a level that cannot be saved is not saved, and the tour moves on all the same', async ($, on) => {
  const { files, disk, start } = engine(on)
  await start($)

  disk.isBroken = true
  await press($, 'terminal', 'tour-level-3')
  disk.isBroken = false
  expect(files.has(PROFILE)).toBe(false)
  expect(await stepShown($)).toBe(2)
})

// What profile.ts asks of the engine, over files kept in memory: a home folder, the clock,
// and a disk whose read of a missing file rejects, as the engine's does.
const profileEngine = (now: number) => {
  const files = new Map<string, string>()
  const world = { isBroken: false, home: '/home/sam' as string | undefined }
  const check = () => {
    if (world.isBroken) {
      throw new Error('disk gone')
    }
  }
  const $ = {
    env: { get: async (name: string) => (name === 'HOME' ? world.home : undefined) },
    session: { info: async () => ({ platform: 'macos' }) },
    clock: { now: async () => now },
    fs: {
      read: async (path: string) => {
        check()
        const text = files.get(path)

        if (text === undefined) {
          throw new Error('ENOENT')
        }

        return text
      },
      write: async (path: string, text: string) => {
        check()
        files.set(path, text)
      },
    },
  } as unknown as EngineInterface

  return { $, files, world }
}

test('the profile file: a level written is the level read; a missing, unreadable or invalid file reads as none', async () => {
  const { $, files, world } = profileEngine(Date.UTC(2026, 11, 9, 8))

  // Missing.
  expect(await readLevel($)).toBeNull()

  for (const level of [1, 2, 3, 4] as const) {
    await writeLevel($, level)
    expect(files.get(PROFILE)).toBe(`{"level":${level},"set":"2026-12-09"}\n`)
    expect(await readLevel($)).toBe(level)
  }

  // Invalid: not JSON, not an object, no level, a level out of range or not a whole number.
  for (const text of ['', 'seen\n', '{', 'null', '3', '[3]', '{}', '{"level":0}', '{"level":5}', '{"level":2.5}', '{"level":"2"}', '{"level":null}', '{"set":"2026-12-09"}']) {
    files.set(PROFILE, text)
    expect(await readLevel($)).toBeNull()
    expect(parseLevel(text)).toBeNull()
  }

  // Keys a later version adds are ignored; the date is not needed to read the level.
  files.set(PROFILE, '{"level":4,"set":"2026-12-09","note":"from the dashboard"}')
  expect(await readLevel($)).toBe(4)
  files.set(PROFILE, '{"level":2}')
  expect(await readLevel($)).toBe(2)

  // Unreadable: the disk fails, or there is no home folder to look in. A level that cannot
  // be saved rejects, and what was saved stays.
  world.isBroken = true
  expect(await readLevel($)).toBeNull()
  expect(await writeLevel($, 1).then(() => 'saved', () => 'not saved')).toBe('not saved')
  world.isBroken = false
  world.home = undefined
  expect(await readLevel($)).toBeNull()
  expect(await writeLevel($, 1).then(() => 'saved', () => 'not saved')).toBe('not saved')
  expect(files.get(PROFILE)).toBe('{"level":2}')
})
