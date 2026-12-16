// The person's level: a small weight on the number, beginners held less and shown
// GOOD examples, experts given shorter tips; no level (null) is exactly as before. The same cases
// as Python's tests/test_rubric_levels.py, and golden-cases.ts LEVELED holds the Python engine's
// own answers, so both engines agree.

import { expect, test } from 'claude-code/testing'
import type { EngineInterface } from 'claude-code'

import { toLiveView, toView } from '../components/view'
import { addLine, decide, liveLine, tipLine } from './gate'
import { LEVELED } from './golden-cases'
import { facts } from './log'
import { shownScore } from './memory'
import { currentLevel, forgetLevel, isLevelLoaded, loadLevel, rememberLevel, writeLevel } from './profile'
import type { Level } from './profile'
import { levelFactor, levelRule, levelScore } from './rubric'
import { RULES } from './rules.generated'

// 3 points met, 3.7/10 (the graded website prompts): a tip at every level.
const PORTFOLIO = 'I want to build a website for my coding portfolio in which I have 3 projects and deploy it to Vercel'
// 2 points met, 2.5/10: held with no level, a tip for levels 1 and 2.
const TOGGLE = 'add a toggle to generate images in src/gallery.tsx'
// A bare request: Goal met for the verdict, but no bar, so 0/10.
const BARE = 'I want to build a Website'

const LEVELS = [null, 1, 2, 3, 4] as const

test('pure: the Python engine and the mod agree at every level (golden-cases LEVELED)', () => {
  expect(LEVELED.length).toBeGreaterThan(50)

  for (const c of LEVELED) {
    const d = decide(c.prompt, undefined, c.level)
    const tag = `${c.id} at ${c.level}`
    expect(`${tag}: ${d.verdict}`).toBe(`${tag}: ${c.verdict}`)
    expect(`${tag}: ${levelRule(c.level).examples}`).toBe(`${tag}: ${c.examples}`)

    if (d.score === undefined) {
      expect(`${tag}: ${c.shown}`).toBe(`${tag}: null`)
      continue
    }

    expect(`${tag}: ${shownScore(d.score, {}, c.level)}`).toBe(`${tag}: ${c.shown}`)
    expect(`${tag}: ${addLine(d.score, undefined, [], c.level)}`).toBe(`${tag}: ${c.add}`)

    if (c.tip !== null) {
      expect(`${tag}: ${tipLine(d.score, undefined, [], {}, c.level)}`).toBe(`${tag}: ${c.tip}`)
    }
  }

  // The cases hold a hold that turns into a tip, a half that rounds up, a cap and a zero.
  const at = (id: string, level: Level | null) => LEVELED.find(c => c.id === id && c.level === level)
  expect(at('graded-not-toggle-generate', null)?.verdict).toBe('hold')
  expect(at('graded-not-toggle-generate', 1)?.verdict).toBe('nudge')
  expect(at('graded-not-toggle-generate', 1)?.shown).toBe(2.8)
  expect(at('good-api-endpoint', 1)?.shown).toBe(10)
  expect(LEVELED.some(c => c.level === 1 && c.shown === 0)).toBe(true)
})

test("pure: the rule file's levels, and null as before levels", () => {
  expect([1, 2, 3, 4].map(n => RULES.levels[`${n}` as '1'])).toEqual([
    { score_factor: 1.1, hold_below: 2, examples: true, short_tip: false },
    { score_factor: 1.05, hold_below: 2, examples: true, short_tip: false },
    { score_factor: 1, hold_below: 3, examples: true, short_tip: false },
    { score_factor: 0.95, hold_below: 3, examples: false, short_tip: true },
  ])
  expect(levelRule(null)).toEqual({ score_factor: 1, hold_below: RULES.limits.hold_below, examples: true, short_tip: false })
  expect(levelRule(undefined)).toEqual(levelRule(null))
  expect(LEVELS.map(levelFactor)).toEqual([1, 1.1, 1.05, 1, 0.95])
})

test('pure: the number shown is min(10, score x factor), one decimal, half up; 0 stays 0', () => {
  const cases: [number, Level | null, number][] = [
    [3.7, 1, 4.1],
    [3.7, 2, 3.9],
    [3.7, 3, 3.7],
    [3.7, 4, 3.5],
    [3.7, null, 3.7],
    [2.5, 1, 2.8],
    [4.5, 1, 5],
    [3, 2, 3.2],
    [1, 4, 1],
    [9, 1, 9.9],
    [9.5, 1, 10],
    [10, 2, 10],
    [10, 4, 9.5],
    [0, 1, 0],
    [0, 4, 0],
  ]

  for (const [value, level, shown] of cases) {
    expect(`${value} at ${level}: ${levelScore(value, level)}`).toBe(`${value} at ${level}: ${shown}`)
  }

  for (let tenths = 0; tenths <= 100; tenths++) {
    for (const level of LEVELS) {
      const got = levelScore(tenths / 10, level)
      expect(got >= 0 && got <= 10 && Math.round(got * 10) / 10 === got).toBe(true)

      if (level === null || level === 3) {
        expect(got).toBe(tenths / 10)
      }
    }
  }
})

test('pure: the hold follows the level; the verdict and score are otherwise the same', () => {
  expect(LEVELS.map(level => decide(TOGGLE, undefined, level).verdict)).toEqual(['hold', 'nudge', 'nudge', 'hold', 'hold'])
  expect(LEVELS.map(level => decide(PORTFOLIO, undefined, level).verdict)).toEqual(['nudge', 'nudge', 'nudge', 'nudge', 'nudge'])
  expect(LEVELS.map(level => decide(BARE, undefined, level).verdict)).toEqual(['hold', 'hold', 'hold', 'hold', 'hold'])
  expect(LEVELS.map(level => decide('no, not like that', 'Here it is. Does it look right?', level).role)).toEqual(
    Array(5).fill('vague_rejection'),
  )

  for (const level of LEVELS) {
    expect(decide(PORTFOLIO, undefined, level).score?.score10).toBe(3.7)
  }

  // A small task passes at every level and carries it; an unscored reply carries none.
  expect(decide('rename getUser to fetchUser in src/api/user.ts', undefined, 2)).toEqual({
    ...decide('rename getUser to fetchUser in src/api/user.ts'),
    level: 2,
  })
  expect('level' in decide('yes', undefined, 4)).toBe(false)

  // No level: the decision is as before, with no level in it.
  expect(decide(PORTFOLIO)).toEqual(decide(PORTFOLIO, undefined, null))
  expect('level' in decide(PORTFOLIO)).toBe(false)
  expect(decide(PORTFOLIO, undefined, 4).level).toBe(4)
})

test("pure: an expert's tip and add line name the points without the hints", () => {
  const result = decide(PORTFOLIO).score!
  expect(tipLine(result, undefined, [], {}, 4)).toBe('3.5/10. Tip: add finished product and constraints.')
  expect(addLine(result, undefined, [], 4)).toBe('finished product and constraints')

  const full = 'add finished product (what does done look like for the website) and constraints (what must not change around it).'
  expect(tipLine(result)).toBe(`3.7/10. Tip: ${full}`)
  expect(tipLine(result, undefined, [], {}, 3)).toBe(`3.7/10. Tip: ${full}`)
  expect(tipLine(result, undefined, [], {}, 1)).toBe(`4.1/10. Tip: ${full}`)
  expect(addLine(result, undefined, [], 1)).toBe(addLine(result))
})

test('pure: the panel and the live score weight the number; experts get no GOOD examples', () => {
  const held = (level: Level | null) => toView(BARE, decide(BARE, undefined, level))

  for (const level of [null, 1, 2, 3] as const) {
    const view = held(level)!
    expect(view.rows.filter(r => !r.isMet).every(r => typeof r.good === 'string')).toBe(true)
  }

  const expert = held(4)!
  expect(expert.score).toBe('0')
  expect(expert.rows.some(r => !r.isMet)).toBe(true)
  expect(expert.rows.every(r => r.good === undefined)).toBe(true)
  expect(expert.add).not.toContain('(')
  expect(held(null)!.add).toContain('(')

  // A level never turns a tip into a hold, and a beginner's 2-point prompt is not held.
  expect(toView(TOGGLE, decide(TOGGLE, undefined, 1))).toBeNull()
  expect(toView(TOGGLE, decide(TOGGLE, undefined, 4))?.score).toBe('2.4')
  expect(toView(TOGGLE, decide(TOGGLE))?.score).toBe('2.5')

  // The live score: weighted, and the note never counts the level as something Headroom knows.
  const live = (level: Level | null) => toLiveView(decide(PORTFOLIO, undefined, level), undefined, [], undefined, undefined, undefined)!
  expect(live(1).score).toBe('4.1')
  expect(live(1).line.startsWith('4.1/10')).toBe(true)
  expect(live(1).scoreNote).toBe('')
  expect(live(4).score).toBe('3.5')
  expect(live(4).scoreNote).toBe('')
  expect(live(4).rows.every(r => r.good === undefined)).toBe(true)
  expect(live(null)).toEqual(toLiveView(decide(PORTFOLIO), undefined, [], undefined, undefined, undefined)!)
  expect(liveLine(decide(PORTFOLIO, undefined, 4))).toBe('3.5/10 · add: finished product, constraints')

  // With memory, the note is about memory alone, and the number is weighted after it.
  const known = { constraints: 2 }
  const withMemory = toLiveView(decide(PORTFOLIO, undefined, 1), undefined, [], undefined, undefined, undefined, known)!
  const plain = shownScore(decide(PORTFOLIO).score!, known)
  expect(withMemory.score).toBe(String(levelScore(plain, 1)))
  expect(withMemory.scoreNote).toBe(`3.7 from this prompt + ${Math.round((plain - 3.7) * 10) / 10} from what Headroom knows (lighter bars)`)
})

test("pure: the log keeps the prompt's own score, and the level when there is one", () => {
  expect(facts(decide(TOGGLE, undefined, 1))).toEqual({
    kind: 'task',
    score10: 2.5,
    met: 2,
    missing: decide(TOGGLE).score!.missing.slice(0, 3),
    rules_version: RULES.version,
    level: 1,
  })
  expect('level' in facts(decide(TOGGLE))).toBe(false)
  expect(facts(decide(PORTFOLIO, undefined, 4)).score10).toBe(3.7)
})

// What profile.ts asks of the engine, over files kept in memory; `gate` holds a read back.
const engine = () => {
  const files = new Map<string, string>()
  const world = { isBroken: false, gate: undefined as Promise<void> | undefined }
  const $ = {
    env: { get: async (name: string) => (name === 'HOME' ? '/home/sam' : undefined) },
    session: { info: async () => ({ platform: 'macos' }) },
    clock: { now: async () => Date.UTC(2026, 11, 9, 8) },
    fs: {
      read: async (path: string) => {
        await world.gate
        const text = files.get(path)

        if (world.isBroken || text === undefined) {
          throw new Error('ENOENT')
        }

        return text
      },
      write: async (path: string, text: string) => {
        if (world.isBroken) {
          throw new Error('disk gone')
        }

        files.set(path, text)
      },
    },
  } as unknown as EngineInterface

  return { $, files, world }
}

const PROFILE = '/home/sam/.headroom/profile.json'

test('the level in memory: null until read, read once per chat start, a pick used at once', async () => {
  forgetLevel()
  const { $, files, world } = engine()
  expect(currentLevel()).toBeNull()
  expect(isLevelLoaded()).toBe(false)

  // No file: still null.
  await loadLevel($)
  expect(isLevelLoaded()).toBe(true)
  expect(currentLevel()).toBeNull()

  files.set(PROFILE, '{"level": 2, "set": "2026-12-09"}\n')
  await loadLevel($)
  expect(currentLevel()).toBe(2)

  // The tour saves a pick: used from the next prompt on, and on disk for the next chat.
  await writeLevel($, 4)
  expect(currentLevel()).toBe(4)
  expect(files.get(PROFILE)).toContain('"level":4')

  // A pick that cannot be saved is still used in this process.
  world.isBroken = true
  expect(await writeLevel($, 1).then(() => 'saved', () => 'not saved')).toBe('not saved')
  expect(currentLevel()).toBe(1)

  // An unreadable file reads as none.
  await loadLevel($)
  expect(currentLevel()).toBeNull()
  forgetLevel()
})

test('a pick made while the file is read wins over the read', async () => {
  forgetLevel()
  const { $, files, world } = engine()
  files.set(PROFILE, '{"level": 2}\n')
  let release = () => {}
  world.gate = new Promise(resolve => {
    release = resolve
  })

  const reading = loadLevel($)
  rememberLevel(3)
  release()
  await reading
  expect(currentLevel()).toBe(3)
  forgetLevel()
  expect(currentLevel()).toBeNull()
})
