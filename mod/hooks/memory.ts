// What the coach remembers beyond the prompt being typed, each kept
// where it is cheapest to have at Enter:
// - you: the points you usually miss, from every past prompt (Python's profile, in the
//   snapshot file);
// - this project: the same, counting only this project's chats (the snapshot's
//   `projects`, found by hashing the folder this chat runs in);
// - this chat: the place, background and limits given in earlier prompts of this chat
//   (kept in the mod's memory only, never written anywhere);
// - where you are: the project's name and git branch (read once per chat, in the
//   background).
// Pure, apart from the hash: the reading is in register.tsx.

import type { Level } from './profile'
import { levelScore, MAX_BARS, POINTS, score10Of } from './rubric'
import type { Point, Score } from './rubric'

/**
 * Points that stay true for later prompts in the same chat: the place, the background
 * and the limits. A goal, a finished product, an example and a plan belong to one task,
 * so they are never carried over.
 */
export const CARRIED: readonly Point[] = ['where', 'context', 'constraints']

/**
 * Kept for older callers: a point given earlier in this chat no longer counts as a weight on
 * the point. Since scoring v5 it fills the point's bars instead (`KnownBars`),
 * and those bars count in the score shown. Hold, tip and quiet stay the prompt's own.
 */
export const RECALL_WEIGHT = 0

/** Bars per point that memory or project info gives, beyond the prompt (scoring v5). */
export type KnownBars = Partial<Record<Point, number>>

/** The bars this chat's earlier prompts gave its carried points (the most each gave). */
export type ChatBars = KnownBars

/** Evidence longer than this is cut, so a chat's memory stays small. */
const MAX_EVIDENCE = 60

/** Points given in this chat's earlier prompts, each with the words that met it. */
export type ChatMemory = Partial<Record<Point, string>>

/** A project's entry in the snapshot. */
export type ProjectEntry = { key: string; tasks: number; enoughData: boolean; weakest: Point[] }

/** Where this chat runs, as far as it is known yet. */
export type Place = { name?: string; branch?: string; project?: ProjectEntry }

const short = (text: string): string => (text.length > MAX_EVIDENCE ? `${text.slice(0, MAX_EVIDENCE - 1)}…` : text)

/** The memory after a task prompt was sent: the carried points it met, with their words. */
export const remember = (memory: ChatMemory, result: Score): ChatMemory => {
  const next = { ...memory }

  for (const p of CARRIED) {
    if (result.points[p].met) {
      next[p] = short(result.points[p].evidence)
    }
  }

  return next
}

/** Carried points this prompt misses that an earlier prompt in this chat gave. */
export const recall = (memory: ChatMemory | undefined, result: Score): Point[] =>
  memory === undefined ? [] : CARRIED.filter(p => !result.points[p].met && memory[p] !== undefined)

/** The chat's bars after a task prompt was sent: for each carried point it covers, the most
 *  bars any prompt of this chat gave it. Memory only, like `remember`. */
export const rememberBars = (bars: ChatBars, result: Score): ChatBars => {
  const next = { ...bars }

  for (const p of CARRIED) {
    if (result.points[p].bars > 0) {
      next[p] = Math.max(next[p] ?? 0, result.points[p].bars)
    }
  }

  return next
}

/** What memory and project info know, merged: the most bars any source gives each point.
 *  Today only this chat's earlier prompts are gathered; a project fact (a design system for
 *  Finished product) or a long-term note (years of web projects for Context) plugs in here. */
export const knownFrom = (...sources: (KnownBars | undefined)[]): KnownBars => {
  const out: KnownBars = {}

  for (const source of sources) {
    for (const p of POINTS) {
      const bars = source?.[p]

      if (bars !== undefined && bars > 0) {
        out[p] = Math.max(out[p] ?? 0, bars)
      }
    }
  }

  return out
}

/** What memory adds to each point (Python's `known_bars`): the bars it knows past the prompt's
 *  own, so prompt and memory together never pass MAX_BARS. Memory below what the prompt already
 *  gives adds nothing. */
export const knownBarsFor = (result: Score, known: Partial<Record<string, number>> = {}): Record<Point, number> =>
  Object.fromEntries(
    POINTS.map(p => [p, Math.max(0, Math.min(Math.max(Math.trunc(known[p] ?? 0), 0), MAX_BARS) - result.points[p].bars)]),
  ) as Record<Point, number>

/** Points the prompt misses that memory fills: not asked for again (scoring v5). */
export const filledBy = (result: Score, known: KnownBars = {}): Point[] => {
  const extra = knownBarsFor(result, known)

  return POINTS.filter(p => !result.points[p].met && extra[p] > 0)
}

/** The score shown (Python's `shown_score`): the prompt's own bars plus what memory knows,
 *  scored alike (memory counts in the number), weighted for the person's level
 *  (null: unweighted). Hold, tip and quiet never use it. */
export const shownScore = (result: Score, known: Partial<Record<string, number>> = {}, level: Level | null = null): number => {
  const extra = knownBarsFor(result, known)

  return levelScore(score10Of(Object.fromEntries(POINTS.map(p => [p, result.points[p].bars + extra[p]]))), level)
}

/** The points to ask for: missing from the prompt and not given earlier in this chat. */
export const stillMissing = (result: Score, recalled: readonly Point[]): Point[] =>
  result.missing.filter(p => !recalled.includes(p))

/** The usual points to name first: this project's when it has enough tasks, else yours. */
export const usualFor = (place: Place | undefined, yours: readonly Point[] | undefined): Point[] | undefined =>
  place?.project?.enoughData === true && place.project.weakest.length > 0 ? place.project.weakest : yours?.slice()

const isWindows = (path: string): boolean => path.includes('\\') || (path.length > 1 && path[1] === ':')

/**
 * The project folder as Headroom's Python side writes it (`store.project_path`), so
 * its hash matches the snapshot's: a Claude Code worktree (`<repo>/.claude/worktrees/
 * <name>`) counts as its repository, and the path is written the way Python's
 * PurePosixPath or PureWindowsPath prints it.
 */
export const projectPath = (cwd: string): string => {
  const windows = isWindows(cwd)
  const parts = cwd.split(windows ? /[\\/]+/ : /\/+/)
  const head = parts[0]
  const rest = parts.slice(1).filter(Boolean)

  for (let i = rest.length - 2; i >= 0; i--) {
    if (rest[i] === '.claude' && rest[i + 1] === 'worktrees' && i + 2 < rest.length) {
      rest.splice(i, 3)
      break
    }
  }

  if (windows) {
    return `${head}\\${rest.join('\\')}`
  }

  return head === '' ? `/${rest.join('/')}` : [head, ...rest].join('/')
}

/** The project's name: its folder's name. */
export const projectName = (cwd: string): string => {
  const path = projectPath(cwd)
  const parts = path.split(isWindows(path) ? '\\' : '/').filter(Boolean)

  return parts.at(-1) ?? path
}

/** The folder and the folders above it, nearest first (at most 12), for a chat started in a subfolder. */
export const candidatePaths = (cwd: string): string[] => {
  const path = projectPath(cwd)
  const sep = isWindows(path) ? '\\' : '/'
  const out: string[] = []
  let current = path

  while (out.length < 12) {
    out.push(current)
    const cut = current.lastIndexOf(sep)

    if (cut <= 0 || (sep === '\\' && current.slice(0, cut).endsWith(':'))) {
      break
    }

    current = current.slice(0, cut)
  }

  return out
}

/** `store.project_key`: the first 12 hex digits of the SHA-1 of the project folder. */
export const projectKey = async (path: string): Promise<string> => {
  const bytes = await crypto.subtle.digest('SHA-1', new TextEncoder().encode(path))

  return [...new Uint8Array(bytes)]
    .map(b => b.toString(16).padStart(2, '0'))
    .join('')
    .slice(0, 12)
}

/** This folder's project in the snapshot: the nearest folder that has an entry. */
export const findProject = async (cwd: string, projects: readonly ProjectEntry[]): Promise<ProjectEntry | undefined> => {
  if (projects.length === 0) {
    return undefined
  }

  for (const path of candidatePaths(cwd)) {
    const key = await projectKey(path)
    const found = projects.find(p => p.key === key)

    if (found !== undefined) {
      return found
    }
  }

  return undefined
}

/** The branch named by a git HEAD file's text: "ref: refs/heads/x" gives x; a bare commit its first 7 digits. */
export const branchOf = (head: string): string | undefined => {
  const text = head.trim()
  const ref = /^ref:\s*refs\/heads\/(.+)$/.exec(text)

  if (ref !== null) {
    return ref[1]
  }

  return /^[0-9a-f]{40}$/.test(text) ? text.slice(0, 7) : undefined
}

/** The git folder a worktree's ".git" file points to ("gitdir: <path>"). */
export const gitDirOf = (dotGit: string): string | undefined => /^gitdir:\s*(.+)$/m.exec(dotGit.trim())?.[1]?.trim()
