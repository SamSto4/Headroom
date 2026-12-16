// The Token Optimizer's decision: which one-line nudge, if any,
// to show for this prompt. Pure: no files, no clock, no Claude Code, so every rule is
// unit-tested. The catalog is data (skills/nudges.json); the metrics are a closed list.
// Claude never reads the catalog or sees a percentage: it sees only the one-line message.

export const METRICS = ['window_use_ratio', 'context_fill', 'topic_changed', 'complex_prompt_missing_plan'] as const
export type Metric = (typeof METRICS)[number]
const OPS = ['>=', '>', '<=', '<', '=='] as const
type Op = (typeof OPS)[number]

export type Nudge = {
  id: string
  skill: string
  when: { metric: Metric; op: Op; value: number | boolean }
  /** Prompts that must pass after this nudge was last decided before it can fire again. */
  cooldown_prompts: number
  max_per_session: number
  /** Share (0 to 1) of firings held back to measure whether nudges help. */
  holdout: number
  message: string
}

export type Catalog = { version: number; nudges: Nudge[] }

/** What the code knows right now. A metric that is missing counts as "not known": its rules stay quiet. */
export type Metrics = Partial<Record<Metric, number | boolean>>

/** One chat's nudge memory. In memory only, like the held-prompt list. */
export type NudgeState = {
  prompts: number
  fired: Record<string, { count: number; lastPrompt: number }>
}

export type Decision = {
  nudge: Nudge
  /** false: held back for measurement. The message is not shown, but the firing counts. */
  shown: boolean
}

export const newState = (): NudgeState => ({ prompts: 0, fired: {} })

const isOp = (v: unknown): v is Op => (OPS as readonly unknown[]).includes(v)

const isNudge = (n: any): n is Nudge =>
  typeof n?.id === 'string' &&
  typeof n.skill === 'string' &&
  typeof n.message === 'string' &&
  (METRICS as readonly unknown[]).includes(n.when?.metric) &&
  isOp(n.when?.op) &&
  (typeof n.when?.value === 'number' || typeof n.when?.value === 'boolean') &&
  Number.isInteger(n.cooldown_prompts) && n.cooldown_prompts >= 1 &&
  Number.isInteger(n.max_per_session) && n.max_per_session >= 1 &&
  typeof n.holdout === 'number' && n.holdout >= 0 && n.holdout <= 1

/** Reads the catalog file. Anything unusable gives undefined (fail open: no nudges), never an error. */
export const parseCatalog = (text: string): Catalog | undefined => {
  try {
    const data = JSON.parse(text)

    if (!Array.isArray(data?.nudges)) {
      return undefined
    }

    // One bad rule drops only itself.
    return { version: Number(data.version) || 0, nudges: data.nudges.filter(isNudge) }
  } catch {
    return undefined
  }
}

const holds = (when: Nudge['when'], metrics: Metrics): boolean => {
  const actual = metrics[when.metric]

  if (actual === undefined || typeof actual !== typeof when.value) {
    return false
  }

  if (typeof actual === 'boolean') {
    return when.op === '==' && actual === when.value
  }

  const a = actual as number
  const v = when.value as number

  switch (when.op) {
    case '>=': return a >= v
    case '>': return a > v
    case '<=': return a <= v
    case '<': return a < v
    default: return a === v
  }
}

/** A repeatable number in [0, 1) for one firing, so the holdout is the same on every run and testable. */
export const holdoutDraw = (chatId: string, nudgeId: string, prompt: number): number => {
  let h = 0x811c9dc5

  for (const ch of `${chatId}|${nudgeId}|${prompt}`) {
    h = Math.imul(h ^ ch.charCodeAt(0), 0x01000193) >>> 0
  }

  return h / 0x100000000
}

/**
 * The nudge for the prompt being sent, at most one (anti-nag rule). Call once per typed task
 * prompt. `installed` is the skills Claude Code lists; a rule stays silent when its skill is
 * not installed, and when the list is unknown (undefined) nothing is suggested.
 */
export const decide = (
  catalog: Catalog | undefined,
  metrics: Metrics,
  installed: ReadonlySet<string> | undefined,
  state: NudgeState,
  chatId: string,
): Decision | undefined => {
  state.prompts += 1

  if (catalog === undefined || installed === undefined) {
    return undefined
  }

  for (const nudge of catalog.nudges) {
    const past = state.fired[nudge.id]

    if (
      !installed.has(nudge.skill) ||
      !holds(nudge.when, metrics) ||
      (past !== undefined && (past.count >= nudge.max_per_session || state.prompts - past.lastPrompt < nudge.cooldown_prompts))
    ) {
      continue
    }

    state.fired[nudge.id] = { count: (past?.count ?? 0) + 1, lastPrompt: state.prompts }

    return { nudge, shown: holdoutDraw(chatId, nudge.id, state.prompts) >= nudge.holdout }
  }

  return undefined
}

/**
 * Did the user do what the nudge suggested? Accepted means the suggested slash command was typed
 * within the next two prompts; for a handoff, /clear counts too (the point of a handoff).
 */
export const isAccepted = (skill: string, nextPrompts: readonly string[]): boolean =>
  nextPrompts.slice(0, 2).some(text => {
    const command = /^\/([\w:-]+)/.exec(text.trim())?.[1]

    return command === skill || (skill === 'handoff' && command === 'clear')
  })
