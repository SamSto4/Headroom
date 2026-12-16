// Where Headroom keeps its files: the same folder Python's `headroom` uses (ingest/reader.py
// `data_dir()`), so the mod reads the snapshot and nudge catalog Python writes, and Python reads
// the hold log the mod writes.
//
// Python's rule: `HEADROOM_DATA` when set (with ~ expanded), else `Path.home()/.headroom`.
// `Path.home()` is USERPROFILE on Windows and HOME elsewhere, so on Windows a HOME set by Git
// Bash or MSYS (/c/Users/<you>) is not the folder Python uses.

import type { EngineInterface } from 'claude-code'

export const DATA_FOLDER = '.headroom'

const trim = (path: string): string => path.replace(/[\\/]+$/, '')

async function isWindows($: EngineInterface): Promise<boolean> {
  try {
    return (await $.session.info()).platform === 'windows'
  } catch {
    return false
  }
}

/** Headroom's data folder, without a trailing slash; undefined when there is no home folder. */
export async function dataFolder($: EngineInterface): Promise<string | undefined> {
  const home = await homeFolder($)
  const moved = await $.env.get('HEADROOM_DATA')

  if (moved !== undefined && moved !== '') {
    const isTilde = moved === '~' || moved.startsWith('~/') || moved.startsWith('~\\')

    if (!isTilde) {
      return trim(moved)
    }

    return home === undefined ? undefined : trim(`${trim(home)}${moved.slice(1)}`)
  }

  return home === undefined ? undefined : `${trim(home)}/${DATA_FOLDER}`
}

async function homeFolder($: EngineInterface): Promise<string | undefined> {
  const [home, profile] = [await $.env.get('HOME'), await $.env.get('USERPROFILE')]
  const found = (await isWindows($)) ? (profile ?? home) : (home ?? profile)

  return found === undefined || found === '' ? undefined : found
}
