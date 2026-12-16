// The Token Optimizer's side of the mod: reads the nudge catalog and the facts the
// decision needs, and follows each nudge to see whether the user did what it suggested.
// The decision itself is nudges.ts (pure). Everything here fails open: any error means no nudge.

import type { EngineInterface } from 'claude-code'

import { dataFolder } from './datadir'
import { isAccepted, parseCatalog } from './nudges'
import type { Catalog, Decision, Metrics, NudgeState } from './nudges'

/** Where Python's ingest puts the catalog in the data folder (datadir.ts), next to the snapshot. */
export const CATALOG_FILE = 'nudges.json'
export const MAX_CATALOG_BYTES = 65_536

export const catalogPath = (data: string): string => `${data.replace(/[\\/]+$/, '')}/${CATALOG_FILE}`

/** What is loaded for the whole process; undefined until read, and when unusable. */
export const loaded = { catalog: undefined as Catalog | undefined, installed: undefined as Set<string> | undefined, isLoading: false }

/** Reads the catalog and the installed commands once, in the background. Never awaited at Enter. */
export function loadInputs($: EngineInterface) {
  if (loaded.isLoading) {
    return
  }

  loaded.isLoading = true

  void (async () => {
    try {
      const data = await dataFolder($)

      if (data !== undefined) {
        const text = await $.fs.read(catalogPath(data), { length: MAX_CATALOG_BYTES + 1 })

        loaded.catalog = typeof text === 'string' && text.length <= MAX_CATALOG_BYTES ? parseCatalog(text) : undefined
      }

      const commands = await $.command.list()

      loaded.installed = new Set(commands.map(c => c.name))
    } catch {
      // Fail open: no catalog or no list means no nudges.
    } finally {
      loaded.isLoading = false
    }
  })()
}

/** The live numbers, as the status line has them. A figure that is not there stays out. */
export async function readMetrics($: EngineInterface, extra: { topicChanged: boolean; missingPlan: boolean }): Promise<Metrics> {
  const metrics: Metrics = { topic_changed: extra.topicChanged, complex_prompt_missing_plan: extra.missingPlan }

  try {
    const usage = await $.session.usage()
    const fiveHour = usage.rateLimits.find(r => r.kind === 'five_hour')

    if (typeof fiveHour?.percentUsed === 'number') {
      metrics.window_use_ratio = fiveHour.percentUsed / 100
    }

    if (typeof usage.context.percent === 'number') {
      metrics.context_fill = usage.context.percent / 100
    }
  } catch {
    // Fail open: the usage rules stay quiet.
  }

  return metrics
}

/** A nudge that was decided, waiting to see what the user does in the next two prompts. */
export type Pending = { id: string; skill: string; isShown: boolean; seen: string[] }

export const pendingFrom = (d: Decision): Pending => ({ id: d.nudge.id, skill: d.nudge.skill, isShown: d.shown, seen: [] })

/**
 * Adds the prompt just typed to a pending nudge. Returns the outcome once it is known:
 * accepted as soon as the suggested command is typed, ignored after two prompts without it.
 */
export function follow(pending: Pending, text: string): 'accepted' | 'ignored' | undefined {
  pending.seen.push(text)

  if (isAccepted(pending.skill, pending.seen)) {
    return 'accepted'
  }

  return pending.seen.length >= 2 ? 'ignored' : undefined
}

export type { NudgeState }
