// The snapshot the mod reads: a small file Headroom's Python side rewrites after
// every `headroom ingest` (src/headroom/memory/snapshot.py), never the database.
// It names the points this user usually misses, most missed first, so the panel,
// the tip and the live score can name those first. Pure: the reading is in
// register.tsx. Anything missing, partial, unparsable or of another version means
// built-in defaults: today's order.

import type { ProjectEntry } from './memory'
import { POINTS } from './rubric'
import type { Point } from './rubric'

export const SNAPSHOT_FILE = 'snapshot.json'
export const SNAPSHOT_VERSION = 1
/** A real snapshot is a few hundred bytes; anything far bigger is not one. */
export const MAX_SNAPSHOT_BYTES = 64 * 1024
/** A look (a stat, then maybe a read) that takes longer is given up. */
export const MAX_LOOK_MS = 5_000

export type Snapshot = {
  /** Points this user usually misses, most missed first: known names, each once. */
  weakest: Point[]
  /** Each project's own (by its folder's hash), newest first; empty when the file has none. */
  projects: ProjectEntry[]
}

/** Snapshots list at most 40 projects; anything past this many is not read. */
const MAX_PROJECTS = 100

const isKey = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f]{12}$/.test(value)

/** The usable project entries: a hash, a task count and known point names; others are left out. */
const projectsOf = (value: unknown): ProjectEntry[] =>
  Array.isArray(value)
    ? value.slice(0, MAX_PROJECTS).flatMap(item => {
        if (typeof item !== 'object' || item === null) {
          return []
        }

        const entry = item as Record<string, unknown>

        if (!isKey(entry.key) || typeof entry.tasks !== 'number' || !Array.isArray(entry.weakest)) {
          return []
        }

        return [
          {
            key: entry.key,
            tasks: entry.tasks,
            enoughData: entry.enough_data === true,
            weakest: [...new Set(entry.weakest.filter(isPoint))],
          },
        ]
      })
    : []

/** Where the snapshot is in the data folder (datadir.ts), the folder Python writes it to. */
export const snapshotPath = (data: string): string => `${data.replace(/[\\/]+$/, '')}/${SNAPSHOT_FILE}`

const isPoint = (value: unknown): value is Point => typeof value === 'string' && (POINTS as readonly string[]).includes(value)

/**
 * The usable part of a snapshot file, or null for built-in defaults: not JSON (or
 * cut short mid-write), not an object, another version, too few tasks to go on
 * (`enough_data` not true), or no known weak point. Never throws.
 */
export const parseSnapshot = (text: string): Snapshot | null => {
  let data: unknown

  try {
    data = JSON.parse(text)
  } catch {
    return null
  }

  return fromData(data)
}

const fromData = (data: unknown): Snapshot | null => {
  if (typeof data !== 'object' || data === null || Array.isArray(data)) {
    return null
  }

  const fields = data as Record<string, unknown>

  if (fields.snapshot_version !== SNAPSHOT_VERSION || fields.enough_data !== true || !Array.isArray(fields.weakest)) {
    return null
  }

  const weakest = [...new Set(fields.weakest.filter(isPoint))]

  return weakest.length === 0 ? null : { weakest, projects: projectsOf(fields.projects) }
}
