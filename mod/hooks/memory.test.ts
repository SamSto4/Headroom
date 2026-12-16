// The coach's memory beyond the prompt: you, this project, this chat and
// where you are; the live score above the prompt and the held panel, clicked open.

import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { decide, liveLine, tipLine } from './gate'
import {
  branchOf,
  candidatePaths,
  CARRIED,
  findProject,
  gitDirOf,
  knownFrom,
  projectKey,
  projectName,
  projectPath,
  recall,
  RECALL_WEIGHT,
  remember,
  rememberBars,
  shownScore,
  usualFor,
} from './memory'
import { score } from './rubric'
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

const HOME = '/home/sam'
const SNAPSHOT = `${HOME}/.headroom/snapshot.json`
const REPO = '/Users/sam/recipe-app'
const WORKTREE = `${REPO}/.claude/worktrees/fix-1`
// A complex task giving where, context and constraints, then a follow-up giving none.
const FIRST =
  'Build a menu page in src/menu/page.tsx for the bakery, because customers keep phoning to ask; keep the current colours and add no new packages'
const FOLLOW_UP = "Let's make a web page for the bakery"

// ---------- pure ----------

test('pure: a sent task carries its place, background and limits; a goal, finished product, example and plan never carry', () => {
  expect(CARRIED).toEqual(['where', 'context', 'constraints'])
  const first = score(FIRST)
  const memory = remember({}, first)
  expect(Object.keys(memory).sort()).toEqual(CARRIED.filter(p => first.points[p].met).sort())
  expect(memory.where).toBe(first.points.where.evidence)

  const next = score(FOLLOW_UP)
  const recalled = recall(memory, next)
  expect(recalled.length).toBeGreaterThan(0)
  expect(recalled.every(p => CARRIED.includes(p) && !next.points[p].met)).toBe(true)
  // A point the new prompt meets itself is not recalled; no memory recalls nothing.
  expect(recall(memory, first)).toEqual([])
  expect(recall(undefined, next)).toEqual([])
})

test('pure: what the chat gave earlier fills bars and counts in the score shown (scoring v5), never in the verdict', () => {
  const next = score(FOLLOW_UP)
  const known = knownFrom(rememberBars({}, score(FIRST)))
  expect(RECALL_WEIGHT).toBe(0)
  expect(shownScore(next)).toBe(next.score10)
  expect(shownScore(next, {})).toBe(next.score10)
  expect(shownScore(next, { where: known.where })).toBeGreaterThan(next.score10)
  expect(shownScore(next, known)).toBeGreaterThan(shownScore(next, { where: known.where }))
  // The verdict is the prompt's own, whatever was given earlier.
  expect(decide(FOLLOW_UP).verdict).toBe('hold')
})

test('pure: the live line and tip do not ask again for what this chat already gave', () => {
  const d = decide(FOLLOW_UP)
  expect(liveLine(d)).toBe('1.2/10 · add: where, finished product')
  expect(liveLine(d, undefined, ['where'])).toBe('1.2/10 · add: finished product, context')
  // What memory knows fills the score and is not asked for either.
  expect(liveLine(d, undefined, [], { where: 2 })).toBe(`${shownScore(score(FOLLOW_UP), { where: 2 })}/10 · add: finished product, context`)
  const tip = score('Add a dark mode toggle to the settings page so users can switch themes, keep the current colours')
  expect(tipLine(tip, undefined, ['context'])).not.toMatch(/context/)
  expect(tipLine(tip)).toBe(tipLine(tip, undefined, []))
})

test('pure: the project folder, its name and hash match Headroom\'s Python side', async () => {
  expect(projectPath(REPO)).toBe(REPO)
  expect(projectPath(`${REPO}/`)).toBe(REPO)
  expect(projectPath(WORKTREE)).toBe(REPO)
  expect(projectPath(`${WORKTREE}/web`)).toBe(`${REPO}/web`)
  expect(projectPath('C:\\Users\\yoshi\\app\\.claude\\worktrees\\x')).toBe('C:\\Users\\yoshi\\app')
  expect(projectPath('C:/Users/yoshi/app')).toBe('C:\\Users\\yoshi\\app')
  expect(projectName(WORKTREE)).toBe('recipe-app')
  expect(projectName('C:\\Users\\yoshi\\app')).toBe('app')
  expect(candidatePaths(`${REPO}/web`)).toEqual([`${REPO}/web`, REPO, '/Users/sam', '/Users'])
  expect(candidatePaths('C:\\a\\b')).toEqual(['C:\\a\\b', 'C:\\a'])
  // store.project_key("/Users/x/recipe-app") in Python.
  expect(await projectKey('/Users/x/recipe-app')).toBe('4a46f5ee5bf3')
})

test('pure: a chat in a subfolder or worktree finds its project; the project\'s usual points win once it has enough tasks', async () => {
  const key = await projectKey(REPO)
  const entry = { key, tasks: 12, enoughData: true, weakest: ['constraints' as const] }
  expect(await findProject(`${WORKTREE}/src`, [entry])).toEqual(entry)
  expect(await findProject('/elsewhere', [entry])).toBeUndefined()
  expect(await findProject(REPO, [])).toBeUndefined()

  expect(usualFor({ project: entry }, ['where'])).toEqual(['constraints'])
  expect(usualFor({ project: { ...entry, enoughData: false } }, ['where'])).toEqual(['where'])
  expect(usualFor(undefined, undefined)).toBeUndefined()
})

test('pure: the branch from a git HEAD file, and a worktree\'s git folder', () => {
  expect(branchOf('ref: refs/heads/feat/coach-memory\n')).toBe('feat/coach-memory')
  expect(branchOf('0123456789abcdef0123456789abcdef01234567')).toBe('0123456')
  expect(branchOf('nonsense')).toBeUndefined()
  expect(gitDirOf('gitdir: /Users/sam/recipe-app/.git/worktrees/fix-1\n')).toBe('/Users/sam/recipe-app/.git/worktrees/fix-1')
  expect(gitDirOf('not a pointer')).toBeUndefined()
})

// ---------- in the mod ----------

type Engine = Parameters<TestBody>[0]

const engine = (on: On, cwd = WORKTREE) => {
  const clock = mock.clock(on, { now: Date.UTC(2026, 11, 5, 9, 0, 0) })
  const files = new Map<string, string>()
  const dirs = new Set<string>()
  const lives: (string | undefined)[] = []
  const helds: ({ score?: string; fullPrompt?: string; rows?: { label: string; isMet: boolean }[] } | null)[] = []
  const tips: string[] = []
  const place = { cwd, cwdReads: 0, delayMs: 0 }

  on('session.id', () => ({ value: 'chat-a' }))
  on('session.cwd', async () => {
    place.cwdReads += 1

    if (place.delayMs > 0) {
      await clock.sleep(place.delayMs)
    }

    return { value: place.cwd }
  })
  on('session.messages', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? HOME : undefined }))
  on('fs.stat', (_, e) => {
    if (dirs.has(posix(e.path))) {
      return { value: { kind: 'dir', size: 0, mtimeMs: 1, isLink: false, version: 1 } }
    }

    const text = files.get(posix(e.path))

    if (text === undefined) {
      throw new Error(`stat ${posix(e.path)} failed: ENOENT`)
    }

    return { value: { kind: 'file', size: text.length, mtimeMs: 1, isLink: false, version: 1 } }
  })
  on('fs.read', (_, e) => {
    const text = files.get(posix(e.path))

    if (text === undefined) {
      throw new Error(`read ${posix(e.path)} failed: ENOENT`)
    }

    return { value: e.length === undefined ? text : text.slice(0, e.length) }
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

    if (e.key === 'held') {
      helds.push(e.value as (typeof helds)[number])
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

  return { clock, files, dirs, lives, helds, tips, place, last: () => lives.at(-1), lastHeld: () => helds.at(-1) }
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

/** The user types `added` at the end of `box`, as when editing a held prompt Claude Code put back. */
const edited = async ($: Engine, clock: { settle: () => Promise<void> }, box: string, added: string) => {
  await ($.prompt as unknown as { edit: (e: unknown) => Promise<unknown> }).edit({
    origin: { kind: 'composer' },
    text: box,
    cursor: box.length,
    start: box.length,
    end: box.length,
    inputText: added,
  })
  await clock.settle()
}

const texts = async ($: Engine, surface: 'terminal' | 'desktop') => {
  const ui = await $.ui.mount({ ...BAND, surface })
  const all = (await ui.findAll({ type: 'Text' })).map(t => t.text ?? '')
  await ui.unmount()

  return all
}

const press = async ($: Engine, surface: 'terminal' | 'desktop', key: string) => {
  const ui = await $.ui.mount({ ...BAND, surface })
  await ui.press({ key })
  await ui.unmount()
}

const snapshotWith = async (weakest: string[], project?: { path: string; weakest: string[]; tasks?: number }) =>
  JSON.stringify({
    snapshot_version: 1,
    enough_data: true,
    tasks: 30,
    weakest,
    projects:
      project === undefined
        ? []
        : [{ key: await projectKey(project.path), tasks: project.tasks ?? 12, enough_data: (project.tasks ?? 12) >= 10, weakest: project.weakest }],
  })

test('a follow-up in the same chat is not asked again for the place it already gave, and that place counts in the score', async ($, on) => {
  const { clock, last } = engine(on)

  await $.prompt.submit({ text: FIRST, ...TYPED })
  await $.turn.complete({ answer: 'Built it.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  await typed($, clock, FOLLOW_UP)

  const line = last()
  expect(line).toBeDefined()
  expect(line).not.toMatch(/where/)
  // Scoring v5: the bars the chat gave count in the number shown...
  expect(line?.split(' ')[0]).toBe(`${shownScore(score(FOLLOW_UP), knownFrom(rememberBars({}, score(FIRST))))}/10`)

  // ...but Enter still holds it: holds are decided by the prompt alone.
  expect((await $.prompt.submit({ text: FOLLOW_UP, ...TYPED })).drop).toMatch(/held/)
})

test('a small task is a one-off: nothing from it is carried', async ($, on) => {
  const { clock, last } = engine(on)

  await $.prompt.submit({ text: 'rename getUser to fetchUser in src/api/user.ts', ...TYPED })
  await $.turn.complete({ answer: 'Renamed.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  await typed($, clock, FOLLOW_UP)
  expect(last()).toBe('1.2/10 · add: where, finished product')
})

test('the live score is a strip above the prompt that opens on click, with everything Headroom knows', async ($, on) => {
  const { clock, files, dirs } = engine(on)
  files.set(SNAPSHOT, await snapshotWith(['done', 'example'], { path: REPO, weakest: ['constraints'] }))
  // The worktree's ".git" file points at its git folder, which names the branch.
  files.set(`${WORKTREE}/.git`, `gitdir: ${REPO}/.git/worktrees/fix-1\n`)
  files.set(`${REPO}/.git/worktrees/fix-1/HEAD`, 'ref: refs/heads/feat/menu\n')
  dirs.add(`${REPO}/.git`)

  await $.session.start({ cwd: WORKTREE, surface: 'terminal', isInteractive: true })
  await clock.settle()
  await $.prompt.submit({ text: FIRST, ...TYPED })
  await $.turn.complete({ answer: 'Built it.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  await typed($, clock, FOLLOW_UP)

  for (const surface of ['terminal', 'desktop'] as const) {
    const folded = await texts($, surface)
    // The title is its own button (it opens the platform), so it and the score are two texts.
    expect(folded.join(' ')).toMatch(/Headroom[\s\S]*\/10/)
    expect(folded.some(t => /usually miss/.test(t))).toBe(false)

    await press($, surface, 'live-toggle')
    const open = (await texts($, surface)).join('\n')
    expect(open).toMatch(/you usually miss finished product and example/)
    expect(open).toMatch(/in recipe-app you usually miss constraints/)
    expect(open).toMatch(/This chat/)
    expect(open).toMatch(/from earlier in this chat/)
    expect(open).toMatch(/recipe-app, branch feat\/menu/)
    // Scoring v5: what the chat gave fills lighter bars and counts in the score.
    expect(open).toMatch(/from what Headroom knows \(lighter bars\)/)

    // Clicked again, it folds.
    await press($, surface, 'live-toggle')
    expect((await texts($, surface)).join('\n')).not.toMatch(/usually miss/)
  }
})

test('the held panel opens on click to show the whole prompt; sending folds it', async ($, on) => {
  const { clock } = engine(on, REPO)
  const long = `${FOLLOW_UP} ${'with lots of words about the look and the feel '.repeat(4)}and the end of it`

  expect((await $.prompt.submit({ text: long, ...TYPED })).drop).toMatch(/held/)
  await clock.settle()

  for (const surface of ['terminal', 'desktop'] as const) {
    expect((await texts($, surface)).join('\n')).not.toMatch(/and the end of it/)
    await press($, surface, 'held-toggle')
    const open = (await texts($, surface)).join('\n')
    expect(open).toMatch(/and the end of it/)
    expect(open).toMatch(/This chat/)
    await press($, surface, 'held-toggle')
  }

  await press($, 'terminal', 'held-toggle')
  // Enter again sends it: the panel and its open state go.
  await $.prompt.submit({ text: long, ...TYPED })
  await typed($, clock, FOLLOW_UP)
  expect((await texts($, 'terminal')).join('\n')).not.toMatch(/This chat/)
})

test('where the chat runs is looked up once, never at Enter, and a lookup that fails changes nothing', async ($, on) => {
  const { clock, place } = engine(on, REPO)

  expect((await $.prompt.submit({ text: FOLLOW_UP, ...TYPED })).drop).toMatch(/held/)
  await clock.settle()
  expect(place.cwdReads).toBe(1)

  // No .git anywhere and no snapshot: the name alone is known, nothing breaks.
  await press($, 'terminal', 'held-toggle')
  const open = (await texts($, 'terminal')).join('\n')
  expect(open).toMatch(/recipe-app: no past prompts here yet/)
  expect(open).toMatch(/too few past prompts yet/)

  // Later prompts in the chat never look again.
  await $.prompt.submit({ text: FOLLOW_UP, ...TYPED })
  await $.prompt.submit({ text: 'Build a menu page for the bakery app with three sections and photos', ...TYPED })
  await clock.settle()
  expect(place.cwdReads).toBe(1)
})

test('the hold log names recalled points, never their words', async ($, on) => {
  const { files } = engine(on)
  const tipPrompt = 'Add a dark mode toggle to the settings page so users can switch themes, keep the current colours'

  await $.prompt.submit({ text: FIRST, ...TYPED })
  await $.prompt.submit({ text: tipPrompt, ...TYPED })
  const log = files.get(`${HOME}/.headroom/mod-log/chat-a.jsonl`) ?? ''
  const tip = log
    .split('\n')
    .filter(Boolean)
    .map(l => JSON.parse(l) as { event: string; recalled?: string[] })
    .find(e => e.event === 'tip')
  expect(tip).toBeDefined()
  expect(log).not.toMatch(/src\/menu|bakery|colours/)
})

test('a chat\'s very first draft already knows the project and branch', async ($, on) => {
  const { clock, files, dirs } = engine(on, REPO)
  files.set(SNAPSHOT, await snapshotWith(['done'], { path: REPO, weakest: ['constraints'] }))
  dirs.add(`${REPO}/.git`)
  files.set(`${REPO}/.git/HEAD`, 'ref: refs/heads/main\n')

  // Claude Code starts the chat; no prompt has been sent yet.
  await $.session.start({ cwd: REPO, surface: 'terminal', isInteractive: true })
  await clock.settle()
  await typed($, clock, FOLLOW_UP)
  await press($, 'desktop', 'live-toggle')
  const open = (await texts($, 'desktop')).join('\n')
  expect(open).toMatch(/in recipe-app you usually miss constraints/)
  expect(open).toMatch(/recipe-app, branch main/)
})

test('a first hold drawn before the folder is known is drawn again when it lands', async ($, on) => {
  const { clock, place, dirs, files } = engine(on, REPO)
  dirs.add(`${REPO}/.git`)
  files.set(`${REPO}/.git/HEAD`, 'ref: refs/heads/main\n')
  place.delayMs = 2000

  // Enter never waits for the lookup.
  expect((await $.prompt.submit({ text: FOLLOW_UP, ...TYPED })).drop).toMatch(/held/)
  await press($, 'desktop', 'held-toggle')
  expect((await texts($, 'desktop')).join('\n')).not.toMatch(/branch main/)

  await clock.advance(2000)
  await clock.settle()
  expect((await texts($, 'desktop')).join('\n')).toMatch(/recipe-app, branch main/)
})

// Bug: the held panel froze while the user edited a held prompt in a chat that had
// already sent a complex task. The re-score asked "new topic?" without the prompt's text,
// which threw, and the panel kept its old score while saying the score updates on edit.
// One more point (finished product): 2 of 7, still held (a hold is below 3), but the score moves.
// (Not a place: since scoring v5 the place FIRST gave already fills Where's bars.)
const ADDED = ', done when it lists every cake with its price'

test('editing a held prompt in a chat with a topic re-scores the panel as points are added', async ($, on) => {
  const { clock, lastHeld } = engine(on, REPO)
  // The first task is sent (not held), so the chat now has a topic.
  expect(decide(FIRST).verdict).not.toBe('hold')
  await $.prompt.submit({ text: FIRST, ...TYPED })
  await $.turn.complete({ answer: 'Built it.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })

  expect((await $.prompt.submit({ text: FOLLOW_UP, ...TYPED })).drop).toMatch(/held/)
  await clock.settle()
  const before = lastHeld()
  expect(before?.fullPrompt).toBe(FOLLOW_UP)
  // Scoring v5: the place, background and limits FIRST gave fill bars and count in the score.
  const known = knownFrom(rememberBars({}, score(FIRST)))
  expect(before?.score).toBe(String(shownScore(score(FOLLOW_UP), known)))

  // Still weak enough to hold, but it now says what done looks like.
  const better = decide(FOLLOW_UP + ADDED)
  expect(better.verdict).toBe('hold')
  await edited($, clock, FOLLOW_UP, ADDED)

  const after = lastHeld()
  expect(after?.fullPrompt).toBe(FOLLOW_UP + ADDED)
  expect(Number(after?.score)).toBeGreaterThan(Number(before?.score))
  expect(after?.score).toBe(String(shownScore(better.score!, known)))
  expect(after?.rows?.filter(r => r.isMet).length).toBeGreaterThan(before?.rows?.filter(r => r.isMet).length ?? 0)
})

test('a hold drawn again when the folder lands, in a chat with a topic, gets the branch', async ($, on) => {
  const { clock, place, dirs, files } = engine(on, REPO)
  dirs.add(`${REPO}/.git`)
  files.set(`${REPO}/.git/HEAD`, 'ref: refs/heads/main\n')
  place.delayMs = 2000

  // The first task is sent while the folder lookup is still out; then a weak one is held.
  await $.prompt.submit({ text: FIRST, ...TYPED })
  await $.turn.complete({ answer: 'Built it.', durationMs: 10, isAborted: false, turnId: 't1', reason: 'answer' })
  expect((await $.prompt.submit({ text: FOLLOW_UP, ...TYPED })).drop).toMatch(/held/)
  await press($, 'desktop', 'held-toggle')
  expect((await texts($, 'desktop')).join('\n')).not.toMatch(/branch main/)

  await clock.advance(2000)
  await clock.settle()
  expect((await texts($, 'desktop')).join('\n')).toMatch(/recipe-app, branch main/)
})
