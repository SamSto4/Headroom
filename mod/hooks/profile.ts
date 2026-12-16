// What the person said about themselves: how long they have used A.I. and how
// good they are at it, one of four levels, picked in the first-run tour's question.
//
// The file is `profile.json` in Headroom's data folder (the folder `tour-seen` and the
// mod's log are in: `~/.headroom`, or `HEADROOM_DATA`). One JSON object on one line:
//
//   {"level": 2, "set": "2026-12-09"}
//
//   level  1 just starting (under 3 months, beginner)
//          2 getting there (a few months, some practice)
//          3 comfortable (about a year, confident)
//          4 expert (years, advanced)
//   set    the day it was picked, YYYY-MM-DD (UTC)
//
// A new pick writes the whole file again. Only this local file: nothing is sent anywhere.
// Anything else may write it in the same format (a place to change it in the dashboard is
// to come). A reader ignores keys it does not know.

import type { EngineInterface } from 'claude-code'

import { dataFolder } from './datadir'

export type Level = 1 | 2 | 3 | 4

export const PROFILE_FILE = 'profile.json'

/** The profile file, in Headroom's data folder. */
export const profilePath = (data: string): string => `${data.replace(/[\\/]+$/, '')}/${PROFILE_FILE}`

// The file is a few dozen bytes; a longer one is cut here and so is not JSON: no level.
const MAX_PROFILE_BYTES = 4096

export const isLevel = (value: unknown): value is Level => value === 1 || value === 2 || value === 3 || value === 4

/** The level in a profile file's text; null when it is not a profile with a level of 1 to 4. */
export const parseLevel = (text: string): Level | null => {
  try {
    const parsed: unknown = JSON.parse(text)
    const level = typeof parsed === 'object' && parsed !== null ? (parsed as { level?: unknown }).level : undefined

    return isLevel(level) ? level : null
  } catch {
    return null
  }
}

/** The saved level; null when the file is missing, cannot be read or is not valid (fail open). */
export async function readLevel($: EngineInterface): Promise<Level | null> {
  try {
    const data = await dataFolder($)

    if (data === undefined) {
      return null
    }

    const text = await $.fs.read(profilePath(data), { length: MAX_PROFILE_BYTES })

    return typeof text === 'string' ? parseLevel(text) : null
  } catch {
    return null
  }
}

// The level the gate uses, kept in memory: read once when a chat starts
// (`loadLevel`, in the background) and set at once when the tour saves a pick (`writeLevel`),
// so the next prompt uses it. Enter never waits for the file: until a read lands, or when it
// fails, the level is null, which is exactly as before levels.
let cached: Level | null = null
// Counts the picks; a read that began before the newest pick is dropped, so a slow read at the
// start of a chat never puts back the level the person has just changed.
let picks = 0
let hasLoaded = false

/** The level to score with now: the last one read or picked; null when none is known. */
export const currentLevel = (): Level | null => cached

/** Whether a read of the file has been started in this process (a chat start, or the first Enter
 *  of a mod loaded mid-chat). */
export const isLevelLoaded = (): boolean => hasLoaded

/** Reads the saved level into memory, in the background (never waited for at Enter). A pick made
 *  while it reads wins. Never rejects. */
export async function loadLevel($: EngineInterface): Promise<void> {
  hasLoaded = true
  const at = picks
  const level = await readLevel($)

  if (at === picks) {
    cached = level
  }
}

/** Sets the level in memory at once, as a pick does (also when the file cannot be written: the
 *  person said so). */
export const rememberLevel = (level: Level | null): void => {
  cached = level
  picks++
}

/** Back to nothing known, for tests. */
export const forgetLevel = (): void => {
  cached = null
  picks++
  hasLoaded = false
}

/** Saves the level, in place of any saved before, and uses it from the next prompt on (in
 *  memory even when the file cannot be written). Rejects when it could not be saved (no data
 *  folder, or the write failed): the caller decides what that means. */
export async function writeLevel($: EngineInterface, level: Level): Promise<void> {
  rememberLevel(level)
  const data = await dataFolder($)

  if (data === undefined) {
    throw new Error('Headroom has no data folder to save the level in')
  }

  const set = new Date(await $.clock.now()).toISOString().slice(0, 10)

  await $.fs.write(profilePath(data), `${JSON.stringify({ level, set })}\n`)
}
